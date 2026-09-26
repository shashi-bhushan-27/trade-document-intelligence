"""Gemini provider for the extraction pipeline.

Mirrors llm.py's shape (see its module docstring: "a different provider...
can be supplied without touching the extraction logic") with two entry
points:

* :class:`GeminiExtractionClient` - an :class:`~extraction.llm.LLMClient`
  for the normal path, reading OCR text like the OpenAI client it replaces.
* :func:`extract_from_image` - for the low-confidence / handwritten fallback
  path. Rather than asking a model to clean up an already-garbled OCR
  transcript, this sends Gemini the source image directly, so it reads the
  document the way a person would instead of inheriting the OCR engine's
  mistakes. Because there is no reliable OCR text to check the answer
  against on this path, it does not go through DocumentExtractor's
  is_supported_by_text grounding - it applies the same deterministic
  format/checksum validation every field already gets, and is otherwise
  trusted at a capped confidence (see _VISION_CONFIDENCE_CAP).

Credentials are read from the environment and never logged.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from extraction import prompts
from extraction.field_rules import specs_for
from extraction.ocr_adapter import coerce_document_type
from extraction.llm import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    LLMClient,
    LLMError,
    LLMNotConfiguredError,
    LLMRequestError,
    LLMResponseError,
    sanitize_error,
)
from extraction.schemas import (
    DocumentType,
    ExtractedField,
    ExtractionResult,
    FieldReason,
    field_names_for,
    model_for,
)
from extraction.validation import ValidatedValue, validate

logger = logging.getLogger(__name__)

# "-latest" aliases track Google's current recommended model without a
# pinned version to go stale - Gemini 2.5 Flash, for comparison, is
# deprecated 2026-10-16. Override via EXTRACTION_LLM_MODEL /
# EXTRACTION_VISION_MODEL for a pinned version instead.
DEFAULT_TEXT_MODEL = "gemini-flash-latest"
DEFAULT_VISION_MODEL = "gemini-flash-latest"

# The vision path has no OCR text to ground its answer against (that is the
# whole reason it is used), so its confidence is capped below what a
# rule-and-model-agreed value on the normal path can reach - it is trusted,
# but a bit less than corroborated evidence.
_VISION_CONFIDENCE_CAP = 0.85

_REASON_BY_STRING = {reason.value: reason for reason in FieldReason}


@dataclass(frozen=True)
class GeminiConfig:
    """Configuration for the Gemini backed client."""

    api_key: str
    model: str = DEFAULT_TEXT_MODEL
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    temperature: float = 0.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "GeminiConfig":
        """Build configuration from environment variables.

        Raises:
            LLMNotConfiguredError: when no API key is available.
        """
        env = os.environ if env is None else env
        api_key = env.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMNotConfiguredError("GEMINI_API_KEY is not set")
        return cls(
            api_key=api_key,
            model=env.get("EXTRACTION_LLM_MODEL", DEFAULT_TEXT_MODEL),
            timeout=_as_float(env.get("EXTRACTION_LLM_TIMEOUT"), DEFAULT_TIMEOUT_SECONDS),
            max_retries=int(_as_float(env.get("EXTRACTION_LLM_MAX_RETRIES"), DEFAULT_MAX_RETRIES)),
            temperature=_as_float(env.get("EXTRACTION_LLM_TEMPERATURE"), 0.0),
        )


def _as_float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        logger.warning("invalid numeric configuration value, using default %s", default)
        return default


def _build_client(api_key: str) -> Any:
    try:
        from google import genai
    except ImportError as error:
        raise LLMNotConfiguredError("the google-genai package is not installed") from error
    return genai.Client(api_key=api_key)


class GeminiExtractionClient:
    """:class:`LLMClient` implementation backed by the Gemini API."""

    def __init__(self, config: GeminiConfig | None = None, client: Any | None = None) -> None:
        self._config = config or GeminiConfig.from_env()
        self._client = client if client is not None else _build_client(self._config.api_key)

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        """Call the provider with JSON schema enforcement and parse the result."""
        system_prompt, user_prompt = _split_messages(messages)
        try:
            response = self._client.models.generate_content(
                model=self._config.model,
                contents=user_prompt,
                config={
                    "system_instruction": system_prompt,
                    "response_mime_type": "application/json",
                    "response_json_schema": schema,
                    "temperature": self._config.temperature,
                },
            )
        except Exception as error:
            raise LLMRequestError(sanitize_error(error)) from error

        return _parse_json_content(_response_text(response))


def _split_messages(messages: list[dict[str, str]]) -> tuple[str, str]:
    """Gemini takes a separate system instruction, not a chat-style system message."""
    system_parts = [m["content"] for m in messages if m.get("role") == "system"]
    user_parts = [m["content"] for m in messages if m.get("role") != "system"]
    return "\n\n".join(system_parts), "\n\n".join(user_parts)


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if not text or not str(text).strip():
        raise LLMResponseError("empty response")
    return str(text)


def _parse_json_content(content: str) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        raise LLMResponseError("malformed JSON response") from error
    if not isinstance(payload, dict):
        raise LLMResponseError("response was not a JSON object")
    return payload


def is_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return whether model assisted extraction is switched on."""
    env = os.environ if env is None else env
    return env.get("EXTRACTION_LLM_ENABLED", "true").strip().lower() not in {"0", "false", "no"}


def build_client_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """Build the default client, or ``None`` when the provider is unavailable.

    A missing provider is an expected state, not an error: the extractor
    falls back to deterministic rules and reports the degradation in its
    warnings.
    """
    if not is_enabled(env):
        logger.info("model assisted extraction disabled by configuration")
        return None
    try:
        return GeminiExtractionClient(GeminiConfig.from_env(env))
    except LLMError as error:
        logger.info("model assisted extraction unavailable: %s", error)
        return None


# --------------------------------------------------------------------------
# Vision fallback: extract directly from the source image.
# --------------------------------------------------------------------------


def extract_from_image(
    image_path: str | Path,
    document_type: DocumentType | str,
    *,
    config: GeminiConfig | None = None,
    client: Any | None = None,
) -> ExtractionResult:
    """Extract a full :class:`ExtractionResult` directly from a document image.

    See the module docstring for why this exists and how its confidence
    differs from the OCR-text path.
    """
    resolved_type = document_type if isinstance(document_type, DocumentType) else coerce_document_type(document_type)
    if resolved_type is None:
        return ExtractionResult.failed(error="unsupported_document_type")
    document_type = resolved_type

    payload = _call_vision_model(image_path, document_type, config=config, client=client)
    kind_by_name = {spec.name: spec.kind for spec in specs_for(document_type)}

    fields: dict[str, ExtractedField] = {}
    for name in field_names_for(document_type):
        fields[name] = _resolve_vision_field(payload.get(name), kind_by_name[name])

    document_model = model_for(document_type)(**fields)
    return ExtractionResult.from_document_model(
        document_model,
        document_type=document_type,
        document_type_confidence=1.0,
        warnings=["vision_fallback_extraction"],
    )


def _call_vision_model(
    image_path: str | Path,
    document_type: DocumentType,
    *,
    config: GeminiConfig | None,
    client: Any | None,
) -> dict[str, Any]:
    cfg = config or GeminiConfig.from_env()
    active_client = client if client is not None else _build_client(cfg.api_key)

    image_bytes = Path(image_path).read_bytes()
    mime_type = mimetypes.guess_type(str(image_path))[0] or "image/jpeg"

    instruction = _vision_instruction(document_type)
    schema = prompts.build_response_schema(document_type)

    try:
        from google.genai import types

        response = active_client.models.generate_content(
            model=os.environ.get("EXTRACTION_VISION_MODEL", DEFAULT_VISION_MODEL),
            contents=[
                instruction,
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            ],
            config={
                "response_mime_type": "application/json",
                "response_json_schema": schema,
                "temperature": cfg.temperature,
            },
        )
    except Exception as error:
        raise LLMRequestError(sanitize_error(error)) from error

    return _parse_json_content(_response_text(response))


def _vision_instruction(document_type: DocumentType) -> str:
    fields = "\n".join(f"- {name}: {guidance}" for name, guidance in prompts.field_guidance(document_type))
    return (
        f"{prompts.SYSTEM_PROMPT}\n\n"
        "Read the attached document image directly - it may be handwritten "
        "or of poor scan quality, so read it the way a careful person would "
        "rather than expecting printed text.\n\n"
        f"Extract these fields:\n{fields}"
    )


def _resolve_vision_field(raw: Any, kind) -> ExtractedField:
    if not isinstance(raw, Mapping):
        return ExtractedField.missing(FieldReason.FIELD_NOT_FOUND)

    value = raw.get("value")
    if value is None or (isinstance(value, str) and not value.strip()):
        reason = _REASON_BY_STRING.get(str(raw.get("reason") or "").strip().lower())
        return ExtractedField.missing(reason or FieldReason.FIELD_NOT_FOUND)

    validated: ValidatedValue = validate(kind, str(value))
    if validated.value is None:
        return ExtractedField.missing(FieldReason.AMBIGUOUS)

    reported = raw.get("confidence")
    model_confidence = float(reported) if isinstance(reported, (int, float)) else 0.6
    confidence = min(model_confidence, _VISION_CONFIDENCE_CAP)
    if validated.format_valid is False:
        confidence = min(confidence, 0.5)

    return ExtractedField(
        value=validated.value,
        confidence=max(0.0, min(1.0, confidence)),
        reason=FieldReason.INVALID_FORMAT if validated.format_valid is False else None,
        source_text=None,
    )
