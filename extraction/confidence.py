"""Field level confidence scoring.

A confidence score is computed from evidence the extractor can check itself:
which sources produced the value, whether the value has a valid format, whether
the document offered competing values and how clean the OCR was.

The model's own confidence is used only as a ceiling. It can lower a score but
never raise one, so a confidently worded but weakly evidenced answer does not
reach the caller as a trusted value.
"""

from __future__ import annotations

from enum import Enum

from extraction.schemas import FieldReason

#: Confidence reported when OCR could not resolve the characters of a value.
UNREADABLE_CONFIDENCE = 0.25

#: Confidence reported when a proposed value is not supported by the OCR text.
UNSUPPORTED_CONFIDENCE = 0.2

#: Values scoring below this are flagged as low confidence for downstream review.
LOW_CONFIDENCE_THRESHOLD = 0.6


class EvidenceSource(str, Enum):
    """Which sources produced a field value."""

    RULE_AND_MODEL = "rule_and_model"
    RULE = "rule"
    MODEL = "model"
    NONE = "none"


_BASE_SCORES = {
    EvidenceSource.RULE_AND_MODEL: 0.95,
    EvidenceSource.RULE: 0.88,
    EvidenceSource.MODEL: 0.78,
    EvidenceSource.NONE: 0.0,
}

# A format that fails its deterministic check is kept but heavily discounted.
# ``None`` means the field has no format to check against.
_FORMAT_FACTORS: dict[bool | None, float] = {True: 1.0, None: 0.92, False: 0.55}

_CONFLICT_FACTOR = 0.65


def ocr_quality_factor(ocr_confidence: float | None) -> float:
    """Scale confidence by how well the page was read.

    An unreported OCR confidence is treated as neutral rather than as a problem.
    """
    if ocr_confidence is None:
        return 1.0
    return min(1.0, 0.6 + 0.4 * ocr_confidence)


def model_confidence_ceiling(model_confidence: float) -> float:
    """Convert a self reported model confidence into an upper bound."""
    return 0.55 + 0.45 * min(max(model_confidence, 0.0), 1.0)


def score_field(
    *,
    source: EvidenceSource,
    format_valid: bool | None,
    conflicting: bool = False,
    model_confidence: float | None = None,
    ocr_confidence: float | None = None,
) -> float:
    """Compute the confidence for a resolved field value."""
    if source is EvidenceSource.NONE:
        return 0.0

    score = _BASE_SCORES[source]
    score *= _FORMAT_FACTORS[format_valid]
    if conflicting:
        score *= _CONFLICT_FACTOR
    score *= ocr_quality_factor(ocr_confidence)

    if model_confidence is not None:
        score = min(score, model_confidence_ceiling(model_confidence))

    return round(min(max(score, 0.0), 1.0), 2)


def resolve_reason(
    *,
    value_present: bool,
    unreadable: bool = False,
    unsupported: bool = False,
    conflicting: bool = False,
    format_valid: bool | None = None,
    confidence: float = 0.0,
) -> FieldReason | None:
    """Explain why a field is empty, or why a present value is not fully trusted."""
    if not value_present:
        if unreadable:
            return FieldReason.UNREADABLE
        if unsupported:
            return FieldReason.AMBIGUOUS
        return FieldReason.FIELD_NOT_FOUND

    if conflicting:
        return FieldReason.CONFLICTING_VALUES
    if format_valid is False:
        return FieldReason.INVALID_FORMAT
    if confidence < LOW_CONFIDENCE_THRESHOLD:
        return FieldReason.LOW_CONFIDENCE
    return None
