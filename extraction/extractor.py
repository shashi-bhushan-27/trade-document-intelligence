"""Document field extraction pipeline.

The extractor combines two independent sources of evidence:

* a language model reading the OCR text, which handles layout variation; and
* deterministic, label anchored rules, which locate values without a model.

Every value is checked against the OCR text before it is returned, so the output
only ever contains data the document actually supports. When the model is
unavailable or fails, extraction continues on the deterministic rules alone and
says so in the result's warnings.

Nothing here logs document content: only identifiers, field names and error
types are recorded.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Mapping

from extraction import prompts
from extraction.confidence import (
    UNREADABLE_CONFIDENCE,
    UNSUPPORTED_CONFIDENCE,
    EvidenceSource,
    resolve_reason,
    score_field,
)
from extraction.field_rules import FieldSpec, RuleCandidate, extract_candidates, is_supported_by_text, specs_for
from extraction.llm import LLMClient, LLMError, build_client_from_env, sanitize_error
from extraction.ocr_adapter import (
    OCRInputError,
    coerce_document_type,
    detect_document_type,
    to_ocr_document,
)
from extraction.schemas import (
    DocumentType,
    ExtractedField,
    ExtractionResult,
    FieldReason,
    OCRDocument,
    field_names_for,
    model_for,
)
from extraction.validation import comparison_key, validate

logger = logging.getLogger(__name__)

#: Warning codes surfaced on the result when extraction ran degraded.
WARNING_MODEL_UNAVAILABLE = "model_extraction_unavailable"
WARNING_MODEL_FAILED = "model_extraction_failed"
WARNING_RULES_ONLY = "rules_only_extraction"

#: Strings a model may return to mean "no value". They are never used as values.
_NULL_TOKENS = frozenset(
    {"", "null", "none", "n/a", "na", "nil", "not found", "not available", "unknown", "-", "--"}
)


@dataclass(frozen=True)
class ModelGuess:
    """One field as proposed by the model, before verification."""

    value: str | None
    confidence: float | None = None
    reason: str | None = None


class DocumentExtractor:
    """Extracts structured fields from OCR output.

    Args:
        llm_client: Provider client to use. When omitted, one is built from the
            environment; if none can be built, extraction runs on rules only.
        use_llm: Set to ``False`` to run deterministic extraction exclusively.
    """

    def __init__(self, llm_client: LLMClient | None = None, *, use_llm: bool = True) -> None:
        if llm_client is not None:
            self._llm_client: LLMClient | None = llm_client
        else:
            self._llm_client = build_client_from_env() if use_llm else None

    def extract(
        self, ocr_payload: Any, document_type: DocumentType | str | None = None
    ) -> ExtractionResult:
        """Extract the fields for one document.

        Args:
            ocr_payload: OCR JSON, an :class:`~extraction.schemas.OCRDocument`,
                or plain document text.
            document_type: Overrides the type carried by the payload.

        Returns:
            A result whose fields are always present for the document type, each
            with a value or an explicit reason for its absence.
        """
        try:
            ocr = to_ocr_document(ocr_payload)
        except OCRInputError as error:
            logger.warning("rejected OCR payload: %s", error)
            return ExtractionResult.failed(error="invalid_ocr_payload")

        resolved_type, type_confidence, type_error = self._resolve_document_type(
            ocr, document_type
        )
        if type_error is not None:
            logger.warning("rejected document type for %s: %s", ocr.document_id, type_error)
            return ExtractionResult.failed(error=type_error, document_id=ocr.document_id)

        if not ocr.has_text:
            logger.warning("empty OCR text for document %s", ocr.document_id)
            return ExtractionResult.failed(
                error="empty_ocr_text",
                document_id=ocr.document_id,
                document_type=resolved_type,
                document_type_confidence=type_confidence,
            )

        if resolved_type is None:
            logger.warning("could not determine document type for %s", ocr.document_id)
            return ExtractionResult.failed(
                error="document_type_undetermined", document_id=ocr.document_id
            )

        warnings: list[str] = []
        model_fields = self._model_extract(resolved_type, ocr, warnings)
        fields = {
            spec.name: self._resolve_field(spec, ocr, model_fields.get(spec.name))
            for spec in specs_for(resolved_type)
        }

        # Validating through the per-document-type schema guarantees the caller
        # receives exactly the fields that document type promises.
        document_model = model_for(resolved_type)(**fields)
        return ExtractionResult.from_document_model(
            document_model,
            document_type=resolved_type,
            document_id=ocr.document_id,
            document_type_confidence=type_confidence,
            warnings=warnings,
        )

    def _resolve_document_type(
        self, ocr: OCRDocument, override: DocumentType | str | None
    ) -> tuple[DocumentType | None, float, str | None]:
        """Prefer an explicit type, then the OCR payload, then text detection.

        Returns the type, its confidence and an error code when the caller asked
        for a type this extractor does not support.
        """
        if override is not None:
            coerced = coerce_document_type(override)
            if coerced is None:
                return None, 0.0, "unsupported_document_type"
            return coerced, 1.0, None
        if ocr.document_type is not None:
            return ocr.document_type, 1.0, None
        detected, confidence = detect_document_type(ocr.text)
        return detected, confidence, None

    def _model_extract(
        self, document_type: DocumentType, ocr: OCRDocument, warnings: list[str]
    ) -> dict[str, ModelGuess]:
        """Run model extraction, degrading to rules only on any failure."""
        if self._llm_client is None:
            warnings.extend([WARNING_MODEL_UNAVAILABLE, WARNING_RULES_ONLY])
            return {}

        try:
            payload = self._llm_client.complete_json(
                prompts.build_messages(document_type, ocr.text),
                prompts.build_response_schema(document_type),
                prompts.schema_name_for(document_type),
            )
        except LLMError as error:
            logger.warning("model extraction failed for %s: %s", ocr.document_id, error)
            warnings.extend([WARNING_MODEL_FAILED, WARNING_RULES_ONLY])
            return {}
        except Exception as error:  # a third party client must not break extraction
            logger.warning(
                "model extraction raised an unexpected error for %s: %s",
                ocr.document_id,
                sanitize_error(error),
            )
            warnings.extend([WARNING_MODEL_FAILED, WARNING_RULES_ONLY])
            return {}

        return _coerce_model_fields(payload, field_names_for(document_type))

    def _resolve_field(
        self, spec: FieldSpec, ocr: OCRDocument, guess: ModelGuess | None
    ) -> ExtractedField:
        """Reconcile rule and model evidence for one field into a final answer."""
        candidates = extract_candidates(spec, ocr.text)
        readable = [candidate for candidate in candidates if not candidate.unreadable]

        model_value = guess.value if guess else None
        model_supported = bool(model_value) and is_supported_by_text(
            spec.kind, str(model_value), ocr.text
        )
        if model_value and not model_supported:
            # The document does not back this value up, so it is dropped here.
            logger.info("discarded unsupported model value for field %s", spec.name)

        selection = _select_value(readable, model_value if model_supported else None)
        if selection is None:
            return _empty_field(
                unreadable=bool(candidates) and not readable,
                unsupported=bool(model_value) and not model_supported,
                model_reason=guess.reason if guess else None,
                source_text=candidates[0].source_text if candidates and not readable else None,
            )

        raw_value, source_text, source, conflicting = selection
        validated = validate(spec.kind, raw_value)
        if validated.value is None:
            return ExtractedField.missing(FieldReason.AMBIGUOUS)

        model_confidence = (
            guess.confidence
            if guess and source in (EvidenceSource.MODEL, EvidenceSource.RULE_AND_MODEL)
            else None
        )
        confidence = score_field(
            source=source,
            format_valid=validated.format_valid,
            conflicting=conflicting,
            model_confidence=model_confidence,
            ocr_confidence=ocr.confidence,
        )
        return ExtractedField(
            value=validated.value,
            confidence=confidence,
            reason=resolve_reason(
                value_present=True,
                conflicting=conflicting,
                format_valid=validated.format_valid,
                confidence=confidence,
            ),
            source_text=source_text,
        )


def _select_value(
    readable: list[RuleCandidate], model_value: str | None
) -> tuple[str, str | None, EvidenceSource, bool] | None:
    """Choose the value to report and record where the evidence came from."""
    conflicting = len(readable) > 1

    if readable and model_value:
        matched = _matching_candidate(readable, model_value)
        if matched is not None:
            # Both sources point at the same printed value.
            return matched.value, matched.source_text, EvidenceSource.RULE_AND_MODEL, conflicting
        # The label anchored value wins, but the disagreement is recorded.
        return readable[0].value, readable[0].source_text, EvidenceSource.RULE, True

    if readable:
        return readable[0].value, readable[0].source_text, EvidenceSource.RULE, conflicting

    if model_value:
        return model_value, None, EvidenceSource.MODEL, False

    return None


def _matching_candidate(
    candidates: list[RuleCandidate], model_value: str
) -> RuleCandidate | None:
    """Return the rule candidate the model agrees with, if any."""
    key = comparison_key(model_value)
    for candidate in candidates:
        if comparison_key(candidate.value) == key:
            return candidate
    return None


def _empty_field(
    *,
    unreadable: bool,
    unsupported: bool,
    model_reason: str | None,
    source_text: str | None,
) -> ExtractedField:
    """Build an empty field, explaining why no value is reported."""
    model_flagged_unreadable = model_reason == FieldReason.UNREADABLE.value
    if unreadable or model_flagged_unreadable:
        return ExtractedField(
            value=None,
            confidence=UNREADABLE_CONFIDENCE,
            reason=FieldReason.UNREADABLE,
            source_text=source_text,
        )
    if unsupported:
        return ExtractedField(
            value=None, confidence=UNSUPPORTED_CONFIDENCE, reason=FieldReason.AMBIGUOUS
        )
    return ExtractedField.missing(FieldReason.FIELD_NOT_FOUND)


def _coerce_model_fields(
    payload: Mapping[str, Any], field_names: tuple[str, ...]
) -> dict[str, ModelGuess]:
    """Read the model response defensively, ignoring anything unexpected."""
    guesses: dict[str, ModelGuess] = {}
    for name in field_names:
        raw = payload.get(name)
        if raw is None:
            continue
        if isinstance(raw, Mapping):
            value, confidence, reason = raw.get("value"), raw.get("confidence"), raw.get("reason")
        else:
            value, confidence, reason = raw, None, None
        guesses[name] = ModelGuess(
            value=_clean_model_value(value),
            confidence=_clean_model_confidence(confidence),
            reason=str(reason).strip().lower() if isinstance(reason, str) and reason else None,
        )
    return guesses


def _clean_model_value(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    text = str(value).strip()
    return None if text.lower() in _NULL_TOKENS else text


def _clean_model_confidence(confidence: Any) -> float | None:
    try:
        return min(max(float(confidence), 0.0), 1.0)
    except (TypeError, ValueError):
        return None


def extract_document(
    ocr_payload: Any,
    document_type: DocumentType | str | None = None,
    llm_client: LLMClient | None = None,
) -> ExtractionResult:
    """Extract fields from a single OCR payload.

    Convenience wrapper around :class:`DocumentExtractor`. Long running services
    should hold on to an extractor instance instead, to reuse the provider client.
    """
    return DocumentExtractor(llm_client=llm_client).extract(ocr_payload, document_type)
