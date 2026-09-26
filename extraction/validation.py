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
    GSTIN = "gstin"


@dataclass(frozen=True)
class ValidatedValue:
    """Outcome of validating a raw candidate.

    ``format_valid`` is ``None`` when the field has no deterministic format to
    check against, so the confidence engine can distinguish "checked and valid"
    from "nothing to check".
    """

    value: FieldValue
    format_valid: bool | None


UNREADABLE_MARKERS = re.compile(r"[?*□░�]")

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

_VEHICLE_PATTERNS = (
    re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$"),
    re.compile(r"^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$"),
)

_GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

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


def normalize_gstin(value: str) -> str:
    """Strip separators and upper-case a GSTIN."""
    return re.sub(r"[\s\-]", "", str(value)).upper()


def looks_like_gstin(value: str) -> bool:
    """Format-only check (no check digit) - is this shaped like a GSTIN?"""
    return bool(_GSTIN_PATTERN.match(normalize_gstin(value)))


def _gstin_check_digit(body: str) -> str:
    """Compute the 15th (check) character for the first 14 GSTIN characters.

    Each character contributes its position in ``_GSTIN_CHARSET`` (0-35),
    multiplied by a factor alternating 1, 2, 1, 2... from the left, folded
    back into the 0-35 range (quotient + remainder of a division by 36).
    The check character is the one that brings the total to a multiple of
    36. Verified against a real, published GSTIN (33AAACC1206D1ZN).
    """
    total = 0
    factor = 1
    for char in body:
        code_point = _GSTIN_CHARSET.index(char)
        product = code_point * factor
        total += (product // 36) + (product % 36)
        factor = 2 if factor == 1 else 1
    return _GSTIN_CHARSET[(36 - (total % 36)) % 36]


def is_valid_gstin(value: str) -> bool:
    """Return ``True`` for a GSTIN with a correct format and check digit.

    Format alone (as OCR'd) is a weak signal - transposed digits still look
    like a GSTIN. The check digit catches those, the same way a card
    issuer's Luhn check catches a mistyped card number.
    """
    candidate = normalize_gstin(value)
    if not _GSTIN_PATTERN.match(candidate):
        return False
    try:
        return _gstin_check_digit(candidate[:14]) == candidate[14]
    except ValueError:
        # A character outside _GSTIN_CHARSET (already excluded by the
        # format pattern in practice, kept here as a defensive fallback).
        return False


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

    if kind is ValueKind.GSTIN:
        normalized = normalize_gstin(candidate)
        return ValidatedValue(value=normalized, format_valid=is_valid_gstin(normalized))

    if kind is ValueKind.IDENTIFIER:
        return ValidatedValue(value=candidate, format_valid=is_valid_identifier(candidate))

    has_words = len(candidate) >= 2 and bool(re.search(r"[A-Za-z]", candidate))
    return ValidatedValue(value=candidate, format_valid=True if has_words else False)
