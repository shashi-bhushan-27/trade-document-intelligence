"""OCR confidence at document, field and character level.

Character confidences come from the OCR engine, aligned 1:1 with the OCR
text (None for layout whitespace; see ocr/engine/layout.py). This module
summarizes them for a whole document and, for each extracted field, finds
where its value was read in the OCR text so the reviewer can see how well
that exact span was recognized - including which characters were doubtful.
"""

from __future__ import annotations

import re
from datetime import date
from statistics import mean
from typing import Any

# A character recognized below this probability is shown as doubtful.
LOW_CHAR_CONFIDENCE = 0.85

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _visible_confidences(text: str, char_confidences: list[float | None]) -> list[float]:
    """Confidences of visible characters only. The recognizer also scores
    the spaces between words, but a doubtful word gap is invisible to a
    reviewer and rarely changes a value, so it isn't counted."""
    return [
        value
        for char, value in zip(text, char_confidences)
        if value is not None and not char.isspace()
    ]


def document_summary(text: str, char_confidences: list[float | None]) -> dict[str, Any]:
    """Character-weighted confidence for the whole document."""
    read = _visible_confidences(text, char_confidences)
    if not read:
        return {"char_confidence": None, "low_confidence_char_ratio": None, "characters_read": 0}
    return {
        "char_confidence": round(mean(read), 4),
        "low_confidence_char_ratio": round(sum(value < LOW_CHAR_CONFIDENCE for value in read) / len(read), 4),
        "characters_read": len(read),
    }


def _bounded(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![0-9A-Za-z]){pattern}(?![0-9A-Za-z])", re.IGNORECASE)


def _printed_forms(value: Any) -> list[re.Pattern[str]]:
    """Patterns for the ways a normalized value may have been printed."""
    text = str(value).strip()
    if not text:
        return []

    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        day = date(int(iso[1]), int(iso[2]), int(iso[3]))
        d, m, y = day.day, day.month, day.year
        forms = {
            f"{d}-{_MONTHS[m - 1]}-{y % 100:02d}", f"{d:02d}-{_MONTHS[m - 1]}-{y % 100:02d}",
            f"{d}-{_MONTHS[m - 1]}-{y}", f"{d:02d}-{_MONTHS[m - 1]}-{y}",
            f"{d} {_MONTHS[m - 1]} {y}", f"{d:02d} {_MONTHS[m - 1]} {y}",
        }
        for separator in "/-.":
            forms |= {
                f"{d:02d}{separator}{m:02d}{separator}{y}", f"{d}{separator}{m}{separator}{y}",
                f"{d:02d}{separator}{m:02d}{separator}{y % 100:02d}",
            }
        forms.add(text)
        return [_bounded(re.escape(form)) for form in forms]

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        digits = str(int(value))
        # Indian or international digit grouping, optional decimals.
        return [_bounded(",?".join(digits) + r"(?:\.\d+)?")]

    tokens = text.split()
    forms = [_bounded(r"\s+".join(re.escape(token) for token in tokens))]
    if len(tokens) == 1 and len(text) >= 6:
        # Printed with spacing inside it: "09AAK  CB238  4F1ZK" for a GSTIN,
        # "TS03T 4192" for a vehicle number.
        forms.append(_bounded(r"\s*".join(re.escape(char) for char in text)))
    return forms


def _region(text: str, source_text: str | None) -> tuple[int, int] | None:
    """Where the rule evidence for a field sits (whitespace-insensitive)."""
    if not source_text or not source_text.strip():
        return None
    match = re.search(
        r"\s+".join(re.escape(token) for token in source_text.split()), text, re.IGNORECASE
    )
    return (match.start(), match.end()) if match else None


def locate_field(text: str, value: Any, source_text: str | None = None) -> tuple[int, int] | None:
    """Span of the OCR text the value was read from, if it can be found.

    Searches the rule's evidence region first, then the whole document.
    """
    if value is None:
        return None
    region = _region(text, source_text)
    if region is None and len(re.sub(r"[^0-9A-Za-z]", "", str(value))) < 3:
        # "1" or "64" occurs all over a document; without the rule's
        # evidence to narrow the search, any match would be a guess.
        return None
    for pattern in _printed_forms(value):
        if region:
            match = pattern.search(text, region[0], region[1])
            if match:
                return match.start(), match.end()
    for pattern in _printed_forms(value):
        match = pattern.search(text)
        if match:
            return match.start(), match.end()
    return None


def field_ocr(
    text: str,
    char_confidences: list[float | None],
    value: Any,
    source_text: str | None = None,
) -> dict[str, Any] | None:
    """OCR confidence for one extracted value, or None when the value
    doesn't appear in the OCR text (e.g. it was read from the image)."""
    if len(char_confidences) != len(text):
        return None
    span = locate_field(text, value, source_text)
    if span is None:
        return None
    read = _visible_confidences(text[span[0]:span[1]], char_confidences[span[0]:span[1]])
    if not read:
        return None
    return {
        "confidence": round(mean(read), 4),
        "min_char_confidence": round(min(read), 4),
        "span": [span[0], span[1]],
    }
