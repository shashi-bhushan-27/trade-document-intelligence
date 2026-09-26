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


def is_grounded(value: str, text: str) -> bool:
    """Whether the OCR text supports a value, however it was formatted:
    as words, as a number ("5,10,000.00" for "510000"), as a date, or as
    an identifier printed with spacing ("4915 5541 3522")."""
    if is_supported_by_text(ValueKind.TEXT, value, text):
        return True
    if parse_number(value) is not None and is_supported_by_text(ValueKind.AMOUNT, value, text):
        return True
    if parse_date(value) is not None and is_supported_by_text(ValueKind.DATE, value, text):
        return True
    key = comparison_key(value)
    return len(key) >= 4 and key in comparison_key(text)


def resolve_printed_fields(raw: Any, text: str | None, cap: float) -> list[PrintedField]:
    """Printed fields in document order; text=None skips grounding."""
    fields: list[PrintedField] = []
    dropped = 0
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        label = _clean(entry.get("label"))
        value = _clean(entry.get("value"))
        if not label:
            continue
        if text is not None:
            # A blank field is only kept if its label is really printed.
            evidence = value if value is not None else label
            if not is_grounded(evidence, text):
                dropped += 1
                continue
        fields.append(
            PrintedField(
                section=_clean(entry.get("section")),
                label=label,
                value=value,
                confidence=_confidence(entry.get("confidence"), cap) if value is not None else 0.0,
            )
        )
    if dropped:
        logger.info("dropped %d printed field(s) not supported by the OCR text", dropped)
    return fields


def resolve_line_items(raw: Any, text: str | None, cap: float) -> list[LineItem]:
    """Item rows in document order; each cell is grounded separately, and a
    row is kept if any cell survives. text=None skips grounding."""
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
            cells[column] = value
        if cells["hsn_code"] is not None:
            cells["hsn_code"] = "".join(cells["hsn_code"].split())
        if all(value is None for value in cells.values()):
            continue
        items.append(LineItem(**cells, confidence=_confidence(entry.get("confidence"), cap)))
    return items
