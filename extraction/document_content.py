"""Every printed field and line item, from the model's answer.

The key fields are a fixed schema per document type. These are the rest of
the document, in its own layout: every label/value under its own section
heading, and every row of the items table. Both come back from the same
model call as the key fields (see prompts.build_response_schema).

Anti-hallucination works as for key fields: on the OCR-text path a value is
kept only if the OCR text supports it. On the vision path there is no
reliable OCR text to check against, so values are kept at a capped
confidence, as its key fields are.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping

from extraction.field_rules import is_supported_by_text
from extraction.prompts import LINE_ITEM_COLUMNS
from extraction.schemas import LineItem, PrintedField
from extraction.validation import ValueKind, comparison_key, parse_date, parse_number

logger = logging.getLogger(__name__)

# A value only the model found (no rule corroborates it) - the same ceiling
# the key-field confidence engine gives model-only evidence.
TEXT_PATH_CONFIDENCE_CAP = 0.78

_NULL_TOKENS = frozenset({"", "null", "none", "n/a", "na", "nil", "not found", "not available", "unknown"})

# Printed text the model lists as a field without a value although it isn't
# one: item-table column headings, document titles, signature captions. A
# blank field is kept only when it's a real field left empty ("Buyer's
# Order No.").
_NOT_FIELDS = frozenset(
    {
        # item table headings
        "si", "sl", "sl no", "si no", "s no", "sr no", "no", "description", "description of goods",
        "particulars", "item", "items", "goods", "hsn", "sac", "hsn sac", "hsn code", "hsn sac code",
        "quantity", "qty", "rate", "per", "unit", "uom", "amount", "value", "taxable value",
        "disc", "discount", "gst rate",
        # titles
        "tax invoice", "invoice", "e invoice", "e way bill", "delivery challan", "goods received note",
        "original for recipient", "duplicate for transporter", "triplicate for supplier",
        # signatures
        "authorised signatory", "authorized signatory", "signature", "partner auth signatory",
        "receiver s signature", "for company", "e o e",
    }
)


def _label_key(label: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", label.lower()).split())


def _clean(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    text = str(value).strip()
    return None if text.lower() in _NULL_TOKENS else text


def _confidence(reported: Any, cap: float) -> float:
    try:
        value = float(reported)
    except (TypeError, ValueError):
        return cap
    return max(0.0, min(value, cap))


def _single_grounded(value: str, text: str) -> bool:
    # A number is checked as a number: the word-overlap test would accept
    # "12,999,654" wherever "999" and "654" happen to be printed.
    numeric = re.fullmatch(r"[\d\s,.₹%/-]+", value) is not None
    if not numeric and is_supported_by_text(ValueKind.TEXT, value, text):
        return True
    if parse_number(value) is not None and is_supported_by_text(ValueKind.AMOUNT, value, text):
        return True
    if parse_date(value) is not None and is_supported_by_text(ValueKind.DATE, value, text):
        return True
    key = comparison_key(value)
    return len(key) >= 4 and key in comparison_key(text)


def is_grounded(value: str, text: str) -> bool:
    """Whether the OCR text supports a value, however it was formatted:
    as words, as a number ("5,10,000.00" for "510000"), as a date, or as
    an identifier printed with spacing ("4915 5541 3522").

    A multi-line value, such as an address, is supported when each of its
    lines is: in a two-column layout the OCR text interleaves those lines
    with the other column's text.
    """
    if _single_grounded(value, text):
        return True
    # ", " and newlines separate lines; a bare comma is digit grouping ("1,58,685.00").
    parts = [part for part in re.split(r"\n|,\s+", value) if len(comparison_key(part)) >= 3]
    return len(parts) > 1 and all(_single_grounded(part.strip(), text) for part in parts)


def _collapse_spaces(value: str | None) -> str | None:
    """Layout spacing copied from the OCR text ("5  %    1,58,685.00")."""
    return " ".join(value.split()) if value is not None else None


def resolve_printed_fields(raw: Any, text: str | None, cap: float) -> list[PrintedField]:
    """Printed fields in document order; text=None skips grounding."""
    fields: list[PrintedField] = []
    dropped = 0
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        label = _clean(entry.get("label"))
        value = _clean(entry.get("value"))
        if not label or (value is None and _label_key(label) in _NOT_FIELDS):
            continue
        if text is not None:
            # A blank field is only kept if its label is really printed.
            evidence = value if value is not None else label
            if not is_grounded(evidence, text):
                dropped += 1
                continue
        fields.append(
            PrintedField(
                section=_collapse_spaces(_clean(entry.get("section"))),
                label=_collapse_spaces(label),
                value=_collapse_spaces(value),
                confidence=_confidence(entry.get("confidence"), cap) if value is not None else 0.0,
            )
        )
    if dropped:
        logger.info("dropped %d printed field(s) not supported by the OCR text", dropped)
    return fields


_IDENTIFYING_COLUMNS = ("description", "hsn_code", "amount")


def resolve_line_items(raw: Any, text: str | None, cap: float) -> list[LineItem]:
    """Item rows in document order; each cell is grounded separately, and a
    row is kept if its description, HSN code or amount survives. text=None
    skips grounding."""
    items: list[LineItem] = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        cells: dict[str, str | None] = {}
        for column in LINE_ITEM_COLUMNS:
            value = _clean(entry.get(column))
            if value is not None and text is not None and not is_grounded(value, text):
                logger.info("dropped ungrounded line-item %s", column)
                value = None
            # Layout spacing copied from a digital PDF ("INDIAN    DRY   GRAPES").
            cells[column] = _collapse_spaces(value)
        if cells["hsn_code"] is not None:
            cells["hsn_code"] = "".join(cells["hsn_code"].split())
        # A row must be identified by what it is or what it costs; a lone
        # quantity or rate ("7") turns up somewhere on almost any page.
        if all(cells[column] is None for column in _IDENTIFYING_COLUMNS):
            continue
        items.append(LineItem(**cells, confidence=_confidence(entry.get("confidence"), cap)))
    return items
