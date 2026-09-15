"""Deterministic validation and normalisation of extracted values.

These checks are the part of the pipeline that does not depend on a language
model. They answer a narrow question for each candidate value: does it look
like the kind of value the field is supposed to hold? The answer feeds the
confidence score and, for unreadable values, suppresses the value entirely.

The rules are intentionally permissive. Rejecting a legitimate trade document
is far more expensive than accepting an unusual one with a lower confidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from extraction.schemas import FieldValue


class ValueKind(str, Enum):
    """The kind of value a field holds, which drives validation."""

    IDENTIFIER = "identifier"
    DATE = "date"
    QUANTITY = "quantity"
    AMOUNT = "amount"
    TEXT = "text"
    VEHICLE = "vehicle"
    EWAY_NUMBER = "eway_number"


@dataclass(frozen=True)
class ValidatedValue:
    """Outcome of validating a raw candidate.

    ``format_valid`` is ``None`` when the field has no deterministic format to
    check against, so the confidence engine can distinguish "checked and valid"
    from "nothing to check".
    """

    value: FieldValue
    format_valid: bool | None


# Characters an OCR engine emits when it cannot resolve a glyph, plus the
# question mark commonly used by upstream pipelines for the same purpose.
UNREADABLE_MARKERS = re.compile(r"[?*□░�]")

# Label words that must never be accepted as an identifier value. They show up
# when a label is present but its value is missing from the OCR text.
_IDENTIFIER_STOPWORDS = frozenset(
    {
        "NO",
        "NUMBER",
        "DATE",
        "NA",
        "N/A",
        "NIL",
        "NONE",
        "TO",
        "FROM",
        "INVOICE",
        "BILL",
        "PO",
        "GRN",
        "TOTAL",
        "QTY",
        "NOT",
        "AVAILABLE",
    }
)

_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/\-_.]{1,31}$")

# Most Indian registrations: two state letters, an RTO number, an optional
# series and a four digit number. Bharat series plates use a different order.
_VEHICLE_PATTERNS = (
    re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$"),
    re.compile(r"^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$"),
)

_CURRENCY_NOISE = re.compile(r"(?:INR|RS\.?|USD|EUR|₹|\$|€)", re.IGNORECASE)
_TRAILING_UNIT = re.compile(
    r"\s*(?:pcs|pc|nos|no|units?|kgs?|kg|mt|tons?|ltrs?|ltr|boxes|box|cartons?|bags?)\.?$",
    re.IGNORECASE,
)
_NUMBER_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%m-%y",
    "%d/%m/%y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%d-%b-%y",
    "%b %d %Y",
    "%B %d %Y",
)


def collapse_whitespace(text: str) -> str:
    """Collapse runs of whitespace into single spaces."""
    return re.sub(r"\s+", " ", text).strip()


def looks_unreadable(text: str) -> bool:
    """Return ``True`` when OCR could not resolve part of the value."""
    return bool(UNREADABLE_MARKERS.search(text))


def comparison_key(value: object) -> str:
    """Build a normalised key used to compare values from different sources."""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def is_identifier_stopword(value: str) -> bool:
    """Return ``True`` for label fragments that are not real identifiers."""
    return value.strip().upper() in _IDENTIFIER_STOPWORDS


def parse_date(value: str) -> str | None:
    """Parse a document date and normalise it to ``YYYY-MM-DD``.

    Day-first ordering is assumed for ambiguous numeric dates, which matches the
    convention used on Indian trade documents.
    """
    candidate = collapse_whitespace(value).replace(",", "")
    if not candidate:
        return None
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, date_format).date().isoformat()
        except ValueError:
            continue
    return None


def parse_number(value: str) -> FieldValue:
    """Parse a quantity or monetary value into a number.

    Returns ``None`` when the text is not a recognisable number, so the caller
    can flag an invalid format instead of guessing.
    """
    candidate = _CURRENCY_NOISE.sub("", str(value))
    candidate = _TRAILING_UNIT.sub("", candidate.strip())
    candidate = candidate.replace(",", "").replace(" ", "").strip()
    if not _NUMBER_PATTERN.match(candidate):
        return None
    number = float(candidate)
    return int(number) if number.is_integer() else number


def normalize_vehicle_number(value: str) -> str:
    """Strip separators and upper-case a vehicle registration number."""
    return re.sub(r"[\s\-.]", "", str(value)).upper()


def is_valid_vehicle_number(value: str) -> bool:
    """Return ``True`` for recognisable Indian vehicle registration numbers."""
    normalized = normalize_vehicle_number(value)
    return any(pattern.match(normalized) for pattern in _VEHICLE_PATTERNS)


def normalize_eway_number(value: str) -> str:
    """Strip the separators commonly printed inside e-way bill numbers."""
    return re.sub(r"[\s\-]", "", str(value))


def is_valid_eway_number(value: str) -> bool:
    """E-way bill numbers issued by the GST portal are twelve digits."""
    return bool(re.fullmatch(r"\d{12}", normalize_eway_number(value)))


def is_valid_identifier(value: str) -> bool:
    """Return ``True`` for plausible document identifiers."""
    candidate = value.strip()
    if not candidate or is_identifier_stopword(candidate):
        return False
    return bool(_IDENTIFIER_PATTERN.match(candidate))


def validate(kind: ValueKind, raw_value: str) -> ValidatedValue:
    """Validate and normalise a raw candidate for the given value kind.

    The raw value is preserved whenever normalisation is not possible, so an
    unexpected format lowers confidence instead of silently dropping data.
    """
    candidate = collapse_whitespace(str(raw_value))
    if not candidate:
        return ValidatedValue(value=None, format_valid=False)

    if kind is ValueKind.DATE:
        parsed = parse_date(candidate)
        return ValidatedValue(value=parsed or candidate, format_valid=parsed is not None)

    if kind in (ValueKind.QUANTITY, ValueKind.AMOUNT):
        number = parse_number(candidate)
        return ValidatedValue(value=number if number is not None else candidate,
                              format_valid=number is not None)

    if kind is ValueKind.VEHICLE:
        normalized = normalize_vehicle_number(candidate)
        return ValidatedValue(value=normalized, format_valid=is_valid_vehicle_number(normalized))

    if kind is ValueKind.EWAY_NUMBER:
        normalized = normalize_eway_number(candidate)
        return ValidatedValue(value=normalized, format_valid=is_valid_eway_number(normalized))

    if kind is ValueKind.IDENTIFIER:
        return ValidatedValue(value=candidate, format_valid=is_valid_identifier(candidate))

    # Free text: the only deterministic check is that it carries actual words.
    has_words = len(candidate) >= 2 and bool(re.search(r"[A-Za-z]", candidate))
    return ValidatedValue(value=candidate, format_valid=True if has_words else False)
