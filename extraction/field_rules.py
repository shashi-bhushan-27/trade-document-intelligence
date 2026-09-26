"""Label anchored rules for locating field values inside OCR text.

The rules serve two purposes:

* they extract candidate values without a language model, so the pipeline still
  works (with lower confidence) when the model is unavailable;
* they ground model output against the document. A value the model returns that
  cannot be traced back to the OCR text is discarded rather than reported.

Every pattern is anchored on a printed label. Unanchored guessing is what
produces hallucinated values, so it is deliberately absent here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from extraction.schemas import DocumentType
from extraction.validation import (
    ValueKind,
    collapse_whitespace,
    comparison_key,
    is_identifier_stopword,
    looks_unreadable,
    parse_date,
    parse_number,
)

_IDENT = r"[A-Za-z0-9][A-Za-z0-9/\-_.?*]{1,31}"
_TEXT = r"[^\n]{2,90}"
_QTY = r"[0-9?*][0-9,?*]*(?:\.[0-9?*]+)?"
_AMOUNT = r"(?:INR|Rs\.?|₹)?[ \t]*[0-9?*][0-9,?*]*(?:\.[0-9?*]{1,2})?"
_DATE = (
    r"(?:[0-9?*]{1,2}[-/.][0-9?*]{1,2}[-/.][0-9?*]{2,4}"
    r"|[0-9]{4}[-/.][0-9]{1,2}[-/.][0-9]{1,2}"
    r"|[0-9?*]{1,2}[- ][A-Za-z]{3,9}[- ][0-9]{2,4}"
    r"|[A-Za-z]{3,9} [0-9]{1,2},? [0-9]{4})"
)
_VEHICLE = (
    r"(?:[A-Za-z]{2}[ \t-]?[0-9?*]{1,2}[ \t-]?[A-Za-z?*]{0,3}[ \t-]?[0-9?*]{4}"
    r"|[0-9]{2}[ \t-]?BH[ \t-]?[0-9?*]{4}[ \t-]?[A-Za-z]{1,2})"
)
_EWAY = r"[0-9?*]{2,4}(?:[ \t-]?[0-9?*]{2,4}){1,3}"
_GSTIN = r"[0-9?*]{2}[A-Za-z?*]{5}[0-9?*]{4}[A-Za-z?*][1-9A-Za-z?*][Zz?*][0-9A-Za-z?*]"

_INLINE_LABEL = re.compile(r"\s+(?=[A-Za-z][A-Za-z /.]{1,24}\s*:)")
_LOOKS_LIKE_LABEL = re.compile(r"^[A-Za-z][A-Za-z /.]{1,24}\s*:")
_NUMBER_IN_TEXT = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")
_DATE_IN_TEXT = re.compile(_DATE)
_WORD = re.compile(r"[A-Za-z0-9]+")

_PLACEHOLDER_KEYS = frozenset(
    {"NA", "NIL", "NONE", "NOTAVAILABLE", "NOTPROVIDED", "NOTAPPLICABLE", "XXX", "TBD"}
)


def _labelled(label: str, value: str) -> re.Pattern[str]:
    """Compile a pattern matching ``label`` followed by ``value``.

    The value may sit on the same line as the label, or on the line below it in
    a stacked layout. A stacked value is only accepted when the label line ends
    with a separator, so a document heading cannot absorb the line beneath it.
    """
    return re.compile(
        rf"(?<![A-Za-z0-9])(?:{label})(?![A-Za-z0-9])"
        rf"(?:[ \t]*[:.\-#–]*[ \t]*|[ \t]*[:\-#–]+[ \t]*\r?\n[ \t]*)"
        rf"({value})",
        re.IGNORECASE,
    )


@dataclass(frozen=True)
class FieldSpec:
    """How to find and validate one field of one document type."""

    name: str
    kind: ValueKind
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class RuleCandidate:
    """A value located in the OCR text by a label anchored rule."""

    value: str
    source_text: str
    unreadable: bool


_INVOICE_NO_LABEL = r"(?:tax\s*)?invoice\s*(?:number|no\.?|#|num)|inv\.?\s*(?:number|no\.?|#)|document\s*(?:number|no\.?)"
_PO_LABEL = r"p\.?\s*o\.?\s*(?:number|no\.?|#)?|purchase\s*order\s*(?:number|no\.?|#)?|order\s*(?:number|no\.?)"
_ITEM_LABEL = (
    r"item\s*(?:description|name)?|description\s*of\s*goods|goods\s*description"
    r"|material\s*(?:description|name)?|product\s*(?:description|name)?|particulars"
)
_VEHICLE_LABEL = (
    r"vehicle\s*(?:number|no\.?|reg\.?\s*(?:number|no\.?))?|vehicle\s*regn\.?"
    r"|truck\s*(?:number|no\.?)|lorry\s*(?:number|no\.?)"
)
_GSTIN_LABEL = (
    r"gstin|gst\s*(?:no\.?|number|reg(?:istration)?\s*(?:no\.?|number)?)?"
)
_SUPPLIER_PARTY_WORD = r"supplier|seller|vendor|consignor|sold\s*by"

# Same-line compound label, e.g. "Supplier GSTIN: 27ABCDE1234F1Z5".
_SUPPLIER_GSTIN_COMPOUND = _labelled(
    rf"(?:{_SUPPLIER_PARTY_WORD})\s*(?:{_GSTIN_LABEL})", _GSTIN
)

# Stacked layout, e.g. "Supplier: Acme Ltd\nGSTIN: 27ABCDE1234F1Z5" - the party
# name and its GSTIN sit on consecutive lines, each under its own bare label.
# Bounding the gap to one line (no blank line in between) keeps this from
# reaching past the supplier's own block into the buyer's.
_SUPPLIER_GSTIN_STACKED = re.compile(
    rf"(?:{_SUPPLIER_PARTY_WORD})\b[^\n]{{0,80}}\n"
    rf"[ \t]*(?:{_GSTIN_LABEL})\s*[:\-]?\s*({_GSTIN})",
    re.IGNORECASE,
)

_INVOICE_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("invoice_number", ValueKind.IDENTIFIER, (_labelled(_INVOICE_NO_LABEL, _IDENT),)),
    FieldSpec(
        "invoice_date",
        ValueKind.DATE,
        (
            _labelled(r"invoice\s*date|date\s*of\s*invoice|bill\s*date|dated", _DATE),
            _labelled(r"date", _DATE),
        ),
    ),
    FieldSpec("po_number", ValueKind.IDENTIFIER, (_labelled(_PO_LABEL, _IDENT),)),
    FieldSpec(
        "supplier_name",
        ValueKind.TEXT,
        (
            _labelled(
                r"supplier\s*(?:name)?|seller\s*(?:name)?|sold\s*by|vendor\s*(?:name)?|consignor",
                _TEXT,
            ),
            _labelled(r"from", _TEXT),
        ),
    ),
    FieldSpec(
        "supplier_gstin",
        ValueKind.GSTIN,
        (_SUPPLIER_GSTIN_COMPOUND, _SUPPLIER_GSTIN_STACKED, _labelled(_GSTIN_LABEL, _GSTIN)),
    ),
    FieldSpec(
        "buyer_name",
        ValueKind.TEXT,
        (
            _labelled(
                r"buyer\s*(?:name)?|bill(?:ed)?\s*to|sold\s*to|customer\s*(?:name)?|consignee",
                _TEXT,
            ),
            _labelled(r"ship\s*to", _TEXT),
        ),
    ),
    FieldSpec("item", ValueKind.TEXT, (_labelled(_ITEM_LABEL, _TEXT),)),
    FieldSpec(
        "quantity",
        ValueKind.QUANTITY,
        (_labelled(r"(?:total\s*)?(?:qty|quantity)(?:\s*\([^)]{1,12}\))?", _QTY),),
    ),
    FieldSpec(
        "invoice_amount",
        ValueKind.AMOUNT,
        (
            _labelled(
                r"invoice\s*(?:amount|value)|total\s*invoice\s*(?:amount|value)|grand\s*total"
                r"|total\s*amount|amount\s*payable|net\s*amount|total\s*value",
                _AMOUNT,
            ),
            _labelled(r"total", _AMOUNT),
        ),
    ),
)

_EWAY_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "eway_bill_number",
        ValueKind.EWAY_NUMBER,
        (
            _labelled(
                r"e[\s-]?way\s*bill\s*(?:number|no\.?|#)?|ewb\s*(?:number|no\.?|#)?", _EWAY
            ),
            _labelled(
                r"e[\s-]?way\s*bill\s*(?:number|no\.?|#)?|ewb\s*(?:number|no\.?|#)?", _IDENT
            ),
        ),
    ),
    FieldSpec("invoice_number", ValueKind.IDENTIFIER, (_labelled(_INVOICE_NO_LABEL, _IDENT),)),
    FieldSpec(
        "vehicle_number",
        ValueKind.VEHICLE,
        (_labelled(_VEHICLE_LABEL, _VEHICLE), _labelled(_VEHICLE_LABEL, _IDENT)),
    ),
    FieldSpec(
        "supplier",
        ValueKind.TEXT,
        (
            _labelled(r"supplier\s*(?:name)?|consignor|generated\s*by|seller\s*(?:name)?", _TEXT),
            _labelled(r"from", _TEXT),
        ),
    ),
    FieldSpec(
        "supplier_gstin",
        ValueKind.GSTIN,
        (_SUPPLIER_GSTIN_COMPOUND, _SUPPLIER_GSTIN_STACKED, _labelled(_GSTIN_LABEL, _GSTIN)),
    ),
    FieldSpec(
        "recipient",
        ValueKind.TEXT,
        (
            _labelled(r"recipient\s*(?:name)?|consignee|deliver\s*to|buyer\s*(?:name)?", _TEXT),
            _labelled(r"to", _TEXT),
        ),
    ),
    FieldSpec("goods_description", ValueKind.TEXT, (_labelled(_ITEM_LABEL + r"|goods", _TEXT),)),
)

_GRN_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "grn_number",
        ValueKind.IDENTIFIER,
        (
            _labelled(
                r"g\.?\s*r\.?\s*n\.?\s*(?:number|no\.?|#)?"
                r"|goods\s*receipt\s*note\s*(?:number|no\.?|#)?"
                r"|receipt\s*(?:number|no\.?)",
                _IDENT,
            ),
        ),
    ),
    FieldSpec("po_number", ValueKind.IDENTIFIER, (_labelled(_PO_LABEL, _IDENT),)),
    FieldSpec("item", ValueKind.TEXT, (_labelled(_ITEM_LABEL, _TEXT),)),
    FieldSpec(
        "received_quantity",
        ValueKind.QUANTITY,
        (
            _labelled(
                r"(?:received|accepted)\s*(?:qty|quantity)"
                r"|(?:qty|quantity)\s*received"
                r"|qty\s*accepted",
                _QTY,
            ),
            _labelled(r"(?:qty|quantity)(?:\s*\([^)]{1,12}\))?", _QTY),
        ),
    ),
    FieldSpec(
        "vehicle_number",
        ValueKind.VEHICLE,
        (_labelled(_VEHICLE_LABEL, _VEHICLE), _labelled(_VEHICLE_LABEL, _IDENT)),
    ),
)

FIELD_SPECS: dict[DocumentType, tuple[FieldSpec, ...]] = {
    DocumentType.INVOICE: _INVOICE_SPECS,
    DocumentType.EWAY_BILL: _EWAY_SPECS,
    DocumentType.GRN: _GRN_SPECS,
}


def specs_for(document_type: DocumentType) -> tuple[FieldSpec, ...]:
    """Return the field rules for a document type."""
    return FIELD_SPECS[document_type]


def _clean_capture(kind: ValueKind, raw: str) -> str:
    """Tidy a raw capture without changing the value it carries."""
    value = collapse_whitespace(raw)
    if kind is ValueKind.TEXT:
        value = _INLINE_LABEL.split(value)[0]
        value = re.split(r"\s{2,}", value)[0]
    return value.strip(" \t.,;:-–")


def _is_placeholder(value: str) -> bool:
    """Return ``True`` for values that mark a field as deliberately blank."""
    key = comparison_key(value)
    return not key or key in _PLACEHOLDER_KEYS


def _is_acceptable(kind: ValueKind, value: str) -> bool:
    """Reject captures that are label fragments rather than values."""
    if len(value) < 2 or _is_placeholder(value):
        return False
    if kind is ValueKind.TEXT:
        return not _LOOKS_LIKE_LABEL.match(value)
    return not is_identifier_stopword(value)


def extract_candidates(spec: FieldSpec, text: str) -> list[RuleCandidate]:
    """Find candidate values for a field, most specific pattern first.

    Patterns are tried in order and the first one that matches wins, so a
    precise label is never diluted by a broader fallback label.
    """
    for pattern in spec.patterns:
        candidates: list[RuleCandidate] = []
        seen: set[str] = set()
        for match in pattern.finditer(text):
            value = _clean_capture(spec.kind, match.group(1))
            if not _is_acceptable(spec.kind, value):
                continue
            key = comparison_key(value)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                RuleCandidate(
                    value=value,
                    source_text=collapse_whitespace(match.group(0)),
                    unreadable=looks_unreadable(value),
                )
            )
        if candidates:
            return candidates
    return []


def _numbers_in(text: str) -> set[float]:
    numbers = set()
    for match in _NUMBER_IN_TEXT.finditer(text):
        parsed = parse_number(match.group(0))
        if parsed is not None:
            numbers.add(float(parsed))
    return numbers


def _dates_in(text: str) -> set[str]:
    dates = set()
    for match in _DATE_IN_TEXT.finditer(text):
        parsed = parse_date(match.group(0))
        if parsed is not None:
            dates.add(parsed)
    return dates


def is_supported_by_text(kind: ValueKind, value: str, text: str) -> bool:
    """Return ``True`` when the OCR text actually supports ``value``.

    This is the guard against fabricated values: a model answer that cannot be
    traced back to the document does not reach the caller. Comparison is format
    aware, so a normalised date or a de-punctuated vehicle number still matches
    the way it was printed.
    """
    candidate = collapse_whitespace(value)
    if not candidate or not text:
        return False
    if candidate.lower() in text.lower():
        return True

    if kind is ValueKind.DATE:
        parsed = parse_date(candidate)
        return parsed is not None and parsed in _dates_in(text)

    if kind in (ValueKind.QUANTITY, ValueKind.AMOUNT):
        parsed = parse_number(candidate)
        return parsed is not None and float(parsed) in _numbers_in(text)

    if kind is ValueKind.TEXT:
        tokens = [word for word in _WORD.findall(candidate.upper()) if len(word) >= 3]
        if not tokens:
            return False
        haystack = text.upper()
        matched = sum(1 for token in tokens if token in haystack)
        return matched / len(tokens) >= 0.6

    return comparison_key(candidate) in comparison_key(text)
