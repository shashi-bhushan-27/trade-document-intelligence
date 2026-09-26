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
    looks_like_gstin,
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
    # True when the label and value are joined by an explicit separator
    # ("Invoice No: X", "Vehicle No. : X") - a statement that X is the
    # value. False when they are merely adjacent: on a table layout the
    # text after a column header is often the next column's header
    # ("Invoice No.   e-Way Bill No."), not a value.
    explicit: bool = True


_EXPLICIT_SEPARATOR = re.compile(r"[:#\-–]\s*$")


class _Found:
    """Match-like result for the non-regex patterns below: group(1) is the
    value, group(0) the evidence text, and explicit is decided by the
    pattern itself rather than by the separator check."""

    def __init__(self, text: str, start: int, value_start: int, end: int, value: str, explicit: bool):
        self._text, self._start, self._value_start, self._end = text, start, value_start, end
        self._value = value
        self.explicit = explicit

    def group(self, index: int) -> str:
        return self._value if index == 1 else self._text[self._start:self._end]

    def start(self, index: int) -> int:
        return self._start if index == 0 else self._value_start


class _BelowHeading:
    """A value in the table cell directly beneath its column heading.

    Tally-style invoices print a grid of headings ("Invoice No.", "Dated",
    "Buyer's Order No.") with each value on the next row, in the same
    column. Requires the layout-preserving OCR text (ocr/engine/layout.py).
    Strict on purpose: the aligned cell must be exactly one value token, so
    the next heading in the grid ("Dispatch Doc No.") is never taken as a
    value - it simply ends the search.
    """

    _CELL = re.compile(r"(?:(?<=\s\s)|^)\S+(?: \S+)*")

    def __init__(self, label: str, value: str, max_rows_below: int = 2, tolerance: int = 2):
        self._label = re.compile(rf"(?<![A-Za-z0-9])(?:{label})(?![A-Za-z0-9])", re.IGNORECASE)
        self._value = re.compile(value, re.IGNORECASE)
        self._max_rows_below = max_rows_below
        self._tolerance = tolerance

    def finditer(self, text: str):
        lines = text.split("\n")
        offsets = [0]
        for line in lines:
            offsets.append(offsets[-1] + len(line) + 1)

        for row_index, line in enumerate(lines):
            for heading in self._label.finditer(line):
                column = heading.start()
                for below in range(row_index + 1, min(row_index + 1 + self._max_rows_below, len(lines))):
                    aligned = next(
                        (
                            cell
                            for cell in self._CELL.finditer(lines[below])
                            if abs(cell.start() - column) <= self._tolerance
                        ),
                        None,
                    )
                    if aligned is None:
                        continue
                    if self._value.fullmatch(aligned.group(0)):
                        yield _Found(
                            text,
                            start=offsets[row_index] + heading.start(),
                            value_start=offsets[below] + aligned.start(),
                            end=offsets[below] + aligned.end(),
                            value=aligned.group(0),
                            explicit=True,
                        )
                    break


_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALE_WORDS = {
    "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
    "million": 1_000_000, "crore": 10_000_000, "crores": 10_000_000,
}
_CONNECTOR_WORDS = {"and", "rupees", "rupee"}
_WORD_RUN = "|".join([*_NUMBER_WORDS, *_SCALE_WORDS, *_CONNECTOR_WORDS, "hundred", "paise"])


def _parse_number_words(tokens: list[str]) -> int | None:
    total = current = 0
    found = False
    for token in tokens:
        if token in _CONNECTOR_WORDS:
            continue
        if token in _NUMBER_WORDS:
            current += _NUMBER_WORDS[token]
        elif token == "hundred":
            current = (current or 1) * 100
        elif token in _SCALE_WORDS:
            total += (current or 1) * _SCALE_WORDS[token]
            current = 0
        else:
            return None
        found = True
    return total + current if found else None


def words_to_number(words: str) -> int | float | None:
    """Parse an Indian-style amount in words, e.g. "Thirty Three Lakh
    Thirty Two Thousand ... Five" or "... Rupees and Fifty Paise"."""
    tokens = re.findall(r"[a-z]+", words.lower())
    paise = 0
    if "paise" in tokens:
        before = tokens[: tokens.index("paise")]
        if "and" in before:
            cut = len(before) - 1 - before[::-1].index("and")
            tokens, paise_tokens = before[:cut], before[cut + 1:]
        else:
            tokens, paise_tokens = [], before
        paise = _parse_number_words(paise_tokens) or 0
    rupees = _parse_number_words(tokens) if tokens else 0
    if rupees is None or (not tokens and not paise):
        return None
    return rupees + paise / 100 if paise else rupees


class _AmountInWords:
    """The grand total as written in words, e.g. "Amount Chargeable (in
    words) INR Thirty Three Lakh ... Only". An independent statement of the
    total that can't be confused with a subtotal, a quantity total or the
    tax line ("Tax Amount (in words)" is excluded)."""

    _LABEL = re.compile(
        r"(?<![A-Za-z])(?<!tax )(?:amount\s*chargeable|total\s*amount|amount|rupees)\s*\(?\s*in\s*words\s*\)?",
        re.IGNORECASE,
    )
    _WORDS = re.compile(rf"((?:\b(?:{_WORD_RUN})\b[\s,\-]*)+?)\s*only\b", re.IGNORECASE)

    def finditer(self, text: str):
        for label in self._LABEL.finditer(text):
            window_start = label.end()
            words = self._WORDS.search(text, window_start, window_start + 300)
            if words is None:
                continue
            value = words_to_number(words.group(1))
            if value is None:
                continue
            yield _Found(
                text,
                start=label.start(),
                value_start=words.start(1),
                end=words.end(),
                value=str(value),
                explicit=True,
            )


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
    r"gstin(?:\s*/\s*uin)?|gst\s*(?:no\.?|number|reg(?:istration)?\s*(?:no\.?|number)?)?"
)
_SUPPLIER_PARTY_WORD = r"supplier|seller|vendor|consignor|sold\s*by"

# Same-line compound label, e.g. "Supplier GSTIN: 27ABCDE1234F1Z5".
_SUPPLIER_GSTIN_COMPOUND = _labelled(
    rf"(?:{_SUPPLIER_PARTY_WORD})\s*(?:{_GSTIN_LABEL})", _GSTIN
)

# E-way bills print the invoice they cover as a document reference with its
# type prefixed: "Doc No. : Tax Invoice - STS/25-26/8". Capture the number.
_DOC_REFERENCE_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])doc(?:ument)?\.?\s*(?:number|no\.?)"
    r"[ \t]*[:\-#–]+[ \t]*"
    r"(?:(?:tax\s*)?invoice|bill\s*of\s*supply|delivery\s*challan|challan)[ \t]*[-–:]?[ \t]*"
    rf"({_IDENT})",
    re.IGNORECASE,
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
    FieldSpec(
        "invoice_number",
        ValueKind.IDENTIFIER,
        (
            _BelowHeading(r"invoice\s*(?:no\.?|number)", _IDENT),
            _labelled(_INVOICE_NO_LABEL, _IDENT),
        ),
    ),
    FieldSpec(
        "invoice_date",
        ValueKind.DATE,
        (
            _labelled(r"invoice\s*date|date\s*of\s*invoice|bill\s*date|dated", _DATE),
            _labelled(r"date", _DATE),
        ),
    ),
    FieldSpec(
        "po_number",
        ValueKind.IDENTIFIER,
        (
            _BelowHeading(r"buyer'?s\s*order\s*(?:no\.?|number)|p\.?\s*o\.?\s*(?:no\.?|number)", _IDENT),
            _labelled(_PO_LABEL, _IDENT),
        ),
    ),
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
            _AmountInWords(),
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
    FieldSpec(
        "invoice_number",
        ValueKind.IDENTIFIER,
        (_DOC_REFERENCE_NUMBER, _labelled(_INVOICE_NO_LABEL, _IDENT)),
    ),
    FieldSpec(
        "vehicle_number",
        ValueKind.VEHICLE,
        (_labelled(_VEHICLE_LABEL, _VEHICLE), _labelled(_VEHICLE_LABEL, _IDENT)),
    ),
    FieldSpec(
        "supplier",
        ValueKind.TEXT,
        (
            # Not "Generated By": on e-way bills that line holds a GSTIN.
            _labelled(r"supplier\s*(?:name)?|consignor|seller\s*(?:name)?", _TEXT),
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
        "received_weight",
        ValueKind.QUANTITY,
        (
            _labelled(
                r"(?:actual\s*)?weight\s*(?:received|recd\.?)|received\s*weight|net\s*(?:wt\.?|weight)",
                _QTY,
            ),
        ),
    ),
    FieldSpec(
        "vehicle_number",
        ValueKind.VEHICLE,
        (_labelled(_VEHICLE_LABEL, _VEHICLE), _labelled(_VEHICLE_LABEL, _IDENT)),
    ),
)

_WEIGHBRIDGE_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "slip_number",
        ValueKind.IDENTIFIER,
        (
            _labelled(
                r"rst\s*(?:no\.?|number)|(?:weighment\s*)?slip\s*(?:no\.?|number)"
                r"|ticket\s*(?:no\.?|number)|weighment\s*(?:no\.?|number)|serial\s*(?:no\.?|number)",
                _IDENT,
            ),
        ),
    ),
    FieldSpec(
        "vehicle_number",
        ValueKind.VEHICLE,
        (_labelled(_VEHICLE_LABEL, _VEHICLE), _labelled(_VEHICLE_LABEL, _IDENT)),
    ),
    FieldSpec("material", ValueKind.TEXT, (_labelled(r"material|commodity|product", _TEXT),)),
    FieldSpec("gross_weight", ValueKind.QUANTITY, (_labelled(r"gross\s*(?:wt\.?|weight)", _QTY),)),
    FieldSpec("tare_weight", ValueKind.QUANTITY, (_labelled(r"tare\s*(?:wt\.?|weight)", _QTY),)),
    FieldSpec("net_weight", ValueKind.QUANTITY, (_labelled(r"net\s*(?:wt\.?|weight)", _QTY),)),
    FieldSpec(
        "weighment_date",
        ValueKind.DATE,
        (_labelled(r"(?:weighment\s*)?date|dated", _DATE),),
    ),
)

FIELD_SPECS: dict[DocumentType, tuple[FieldSpec, ...]] = {
    DocumentType.INVOICE: _INVOICE_SPECS,
    DocumentType.EWAY_BILL: _EWAY_SPECS,
    DocumentType.GRN: _GRN_SPECS,
    DocumentType.WEIGHBRIDGE: _WEIGHBRIDGE_SPECS,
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
        # A GSTIN under a name label is the party's registration, not its name.
        return not _LOOKS_LIKE_LABEL.match(value) and not looks_like_gstin(value)
    return not is_identifier_stopword(value)


def extract_candidates(spec: FieldSpec, text: str) -> list[RuleCandidate]:
    """Find candidate values for a field, most specific pattern first.

    Patterns are tried in order and the first one that matches wins, so a
    precise label is never diluted by a broader fallback label. Among the
    label patterns, only the primary (most specific) one can make a match
    explicit: a generic fallback like "From : X" is as likely a place as a
    party name. Structural patterns (_BelowHeading, _AmountInWords) decide
    explicitness themselves and don't demote the label patterns after them.
    """
    label_pattern_index = 0
    for pattern in spec.patterns:
        structural = not isinstance(pattern, re.Pattern)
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
            if structural:
                explicit = match.explicit
            else:
                label_and_separator = text[match.start(0):match.start(1)]
                explicit = label_pattern_index == 0 and bool(
                    _EXPLICIT_SEPARATOR.search(label_and_separator)
                )
            candidates.append(
                RuleCandidate(
                    value=value,
                    source_text=collapse_whitespace(match.group(0)),
                    unreadable=looks_unreadable(value),
                    explicit=explicit,
                )
            )
        if candidates:
            return candidates
        if not structural:
            label_pattern_index += 1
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
