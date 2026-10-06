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
from extraction.document_content import (
    TEXT_PATH_CONFIDENCE_CAP,
    resolve_line_items,
    resolve_printed_fields,
)
from extraction.confidence import (
    UNREADABLE_CONFIDENCE,
    UNSUPPORTED_CONFIDENCE,
    EvidenceSource,
    resolve_reason,
    score_field,
)
from extraction.field_rules import FieldSpec, RuleCandidate, extract_candidates, is_supported_by_text, specs_for
from extraction.llm import (
    LLMClient,
    LLMError,
    build_client_from_env,
    build_printed_fields_client_from_env,
    sanitize_error,
)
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
from extraction.validation import ValueKind, comparison_key, validate

logger = logging.getLogger(__name__)

WARNING_MODEL_UNAVAILABLE = "model_extraction_unavailable"
WARNING_MODEL_FAILED = "model_extraction_failed"
WARNING_RULES_ONLY = "rules_only_extraction"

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
        printed_fields_client: A second client asked only for the printed
            fields (see llm.build_printed_fields_client_from_env). Built from
            the environment when llm_client is also omitted; when it's absent
            or its answer is unusable, the main call's list is kept.
    """

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        *,
        use_llm: bool = True,
        printed_fields_client: LLMClient | None = None,
    ) -> None:
        if llm_client is not None:
            self._llm_client: LLMClient | None = llm_client
            self._printed_fields_client = printed_fields_client
        else:
            self._llm_client = build_client_from_env() if use_llm else None
            self._printed_fields_client = printed_fields_client or (
                build_printed_fields_client_from_env() if use_llm else None
            )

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
        payload = self._model_extract(resolved_type, ocr, warnings)
        model_fields = _coerce_model_fields(payload, field_names_for(resolved_type))
        fields = {
            spec.name: self._resolve_field(spec, ocr, model_fields.get(spec.name))
            for spec in specs_for(resolved_type)
        }

        llm_model = getattr(self._llm_client, "last_model", None) if payload else None
        listed_printed, listed_items = self._document_listing(resolved_type, ocr, llm_model)
        printed_fields = listed_printed or resolve_printed_fields(
            payload.get(prompts.PRINTED_FIELDS_KEY), ocr.text, TEXT_PATH_CONFIDENCE_CAP
        )
        # The main model's rows stand; the listing's fill in when it returned
        # none although the document has an item table.
        line_items = resolve_line_items(
            payload.get(prompts.LINE_ITEMS_KEY), ocr.text, TEXT_PATH_CONFIDENCE_CAP
        ) or listed_items

        document_model = model_for(resolved_type)(**fields)
        return ExtractionResult.from_document_model(
            document_model,
            document_type=resolved_type,
            document_id=ocr.document_id,
            document_type_confidence=type_confidence,
            warnings=warnings,
            llm_model=llm_model,
            printed_fields=printed_fields,
            line_items=line_items,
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
    ) -> Mapping[str, Any]:
        """Run model extraction and return its raw answer (empty on any
        failure, which degrades extraction to rules only)."""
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
        except Exception as error:
            logger.warning(
                "model extraction raised an unexpected error for %s: %s",
                ocr.document_id,
                sanitize_error(error),
            )
            warnings.extend([WARNING_MODEL_FAILED, WARNING_RULES_ONLY])
            return {}

        return payload

    def _document_listing(
        self, document_type: DocumentType, ocr: OCRDocument, main_model: str | None
    ) -> tuple[list, list]:
        """(printed fields, item rows) from the separate listing call - or
        empty lists to keep the main call's (no second client, the main
        answer already came from the same provider, or the listing failed)."""
        client = self._printed_fields_client
        if client is None:
            return [], []
        if main_model and main_model.startswith("gemini"):
            return [], []  # the main chain fell back to Gemini: same answer again
        try:
            answer = client.complete_json(
                prompts.build_printed_fields_messages(document_type, ocr.text),
                prompts.build_printed_fields_schema(),
                "printed_fields",
            )
        except Exception as error:
            logger.warning(
                "document listing failed for %s (%s); keeping the main lists",
                ocr.document_id,
                sanitize_error(error),
            )
            return [], []
        return (
            resolve_printed_fields(answer.get(prompts.PRINTED_FIELDS_KEY), ocr.text, TEXT_PATH_CONFIDENCE_CAP),
            resolve_line_items(answer.get(prompts.LINE_ITEMS_KEY), ocr.text, TEXT_PATH_CONFIDENCE_CAP),
        )

    def _resolve_field(
        self, spec: FieldSpec, ocr: OCRDocument, guess: ModelGuess | None
    ) -> ExtractedField:
        """Reconcile rule and model evidence for one field into a final answer."""
        candidates = extract_candidates(spec, ocr.text)
        readable = [candidate for candidate in candidates if not candidate.unreadable]
        only_unreadable = bool(candidates) and not readable
        if guess is not None and guess.value is None:
            # The model read the document and found no value; only an
            # explicit "Label: value" match is strong enough to overrule it.
            readable = [candidate for candidate in readable if candidate.explicit]

        model_value = guess.value if guess else None
        model_supported = bool(model_value) and is_supported_by_text(
            spec.kind, str(model_value), ocr.text
        )
        if model_value and not model_supported:
            logger.info("discarded unsupported model value for field %s", spec.name)

        selection = _select_value(readable, model_value if model_supported else None, spec.kind)
        if selection is None:
            return _empty_field(
                unreadable=only_unreadable,
                unsupported=bool(model_value) and not model_supported,
                model_reason=guess.reason if guess else None,
                source_text=candidates[0].source_text if only_unreadable else None,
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
    readable: list[RuleCandidate], model_value: str | None, kind: ValueKind
) -> tuple[str, str | None, EvidenceSource, bool] | None:
    """Choose the value to report and record where the evidence came from.

    When the rules and the model disagree, an explicit "Label: value" rule
    match wins - the document states the value, so the model has likely
    confused two similar fields (ordered vs received quantity). A rule
    value that was merely adjacent to its label is weaker than the model's
    grounded reading: on table layouts that adjacency usually picks up the
    next column's header ("Invoice No.   e-Way Bill No."), which is noise
    rather than evidence, so it neither wins nor counts as a conflict.
    """
    conflicting = len(readable) > 1

    if readable and model_value:
        matched = _matching_candidate(readable, model_value, kind)
        if matched is not None:
            return matched.value, matched.source_text, EvidenceSource.RULE_AND_MODEL, conflicting
        explicit = [candidate for candidate in readable if candidate.explicit]
        if explicit:
            return explicit[0].value, explicit[0].source_text, EvidenceSource.RULE, True
        return model_value, None, EvidenceSource.MODEL, False

    if readable:
        return readable[0].value, readable[0].source_text, EvidenceSource.RULE, conflicting

    if model_value:
        return model_value, None, EvidenceSource.MODEL, False

    return None


_NORMALIZED_KINDS = frozenset(
    {
        ValueKind.DATE,
        ValueKind.QUANTITY,
        ValueKind.AMOUNT,
        ValueKind.VEHICLE,
        ValueKind.EWAY_NUMBER,
        ValueKind.GSTIN,
    }
)


def _same_value(kind: ValueKind, first: str, second: str) -> bool:
    """Whether two readings are the same value: "5,10,000.00" and "510000",
    or "10/09/2026" and "2026-09-10", agree once normalized."""
    if kind in _NORMALIZED_KINDS:
        a, b = validate(kind, first), validate(kind, second)
        if a.format_valid and b.format_valid:
            return a.value == b.value
    return comparison_key(first) == comparison_key(second)


def _matching_candidate(
    candidates: list[RuleCandidate], model_value: str, kind: ValueKind
) -> RuleCandidate | None:
    """Return the rule candidate the model agrees with, if any."""
    for candidate in candidates:
        if _same_value(kind, candidate.value, model_value):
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
