"""OpenAI-compatible provider for text extraction - Groq by default.

Reads OCR text with an open-weight model (gpt-oss on Groq, which supports
strict JSON-schema decoding, so the output always matches the schema). Any
server speaking the OpenAI chat-completions API works by
changing TEXT_LLM_BASE_URL/TEXT_LLM_MODEL - including a self-hosted model
(Ollama, vLLM), which is the path to running your own extraction model.

Credentials are read from the environment and never logged.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Mapping

from extraction.llm import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    LLMNotConfiguredError,
    LLMRequestError,
    LLMResponseError,
    sanitize_error,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
# Measured on a real Tally invoice + e-way bill, 3 runs each: gpt-oss-120b
# got 48/48 fields, gpt-oss-20b 46/48, at about the same latency on Groq.
DEFAULT_MODEL = "openai/gpt-oss-120b"
# Groq rate-limits per model, so a 429 on one model usually still leaves
# headroom on the other.
DEFAULT_FALLBACK_MODEL = "openai/gpt-oss-20b"


def _as_float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        logger.warning("invalid numeric configuration value, using default %s", default)
        return default


@dataclass(frozen=True)
class OpenAICompatibleConfig:
    """Configuration for an OpenAI-compatible chat-completions endpoint."""

    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    fallback_model: str | None = DEFAULT_FALLBACK_MODEL
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    temperature: float = 0.0
    # Strict schema decoding; only some models support it (on Groq,
    # gpt-oss). Others silently ignore it or reject the request.
    strict: bool = True
    # gpt-oss is a reasoning model; "low" keeps extraction fast and cheap.
    # Set TEXT_LLM_REASONING_EFFORT="" for models that reject the parameter.
    reasoning_effort: str | None = "low"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "OpenAICompatibleConfig":
        """Build configuration from environment variables.

        Raises:
            LLMNotConfiguredError: when no API key is available.
        """
        env = os.environ if env is None else env
        api_key = (env.get("TEXT_LLM_API_KEY") or env.get("GROQ_API_KEY") or "").strip()
        if not api_key:
            raise LLMNotConfiguredError("GROQ_API_KEY / TEXT_LLM_API_KEY is not set")
        return cls(
            api_key=api_key,
            base_url=env.get("TEXT_LLM_BASE_URL") or DEFAULT_BASE_URL,
            model=env.get("TEXT_LLM_MODEL") or DEFAULT_MODEL,
            fallback_model=env.get("TEXT_LLM_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL) or None,
            timeout=_as_float(env.get("EXTRACTION_LLM_TIMEOUT"), DEFAULT_TIMEOUT_SECONDS),
            max_retries=int(_as_float(env.get("EXTRACTION_LLM_MAX_RETRIES"), DEFAULT_MAX_RETRIES)),
            temperature=_as_float(env.get("EXTRACTION_LLM_TEMPERATURE"), 0.0),
            strict=env.get("TEXT_LLM_STRICT", "true").strip().lower() not in {"0", "false", "no"},
            reasoning_effort=env.get("TEXT_LLM_REASONING_EFFORT", "low") or None,
        )


def _is_overloaded(error: Exception) -> bool:
    """True for 429 / 5xx - errors another model on the same host may not have."""
    status = getattr(error, "status_code", None)
    return isinstance(status, int) and (status == 429 or status >= 500)


_SCHEMA_ATTEMPTS_PER_MODEL = 2


def _failed_schema_validation(error: Exception) -> bool:
    """Groq checks the answer against the schema after generating it and
    returns 400 "json_validate_failed" when it doesn't match - a sampling
    accident (seen on long printed-field lists) that a new attempt usually
    doesn't repeat."""
    if getattr(error, "status_code", None) != 400:
        return False
    body = getattr(error, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body = body["error"]
    return isinstance(body, dict) and body.get("code") == "json_validate_failed"


class OpenAICompatibleExtractionClient:
    """:class:`~extraction.llm.LLMClient` backed by an OpenAI-compatible API."""

    def __init__(
        self, config: OpenAICompatibleConfig | None = None, client: Any | None = None
    ) -> None:
        self._config = config or OpenAICompatibleConfig.from_env()
        self._client = client if client is not None else self._build_client()
        # The model that produced the most recent successful answer, for
        # provenance (see DocumentExtractor / documents.source_engine).
        self.last_model: str | None = None

    def _build_client(self) -> Any:
        try:
            from openai import OpenAI
        except ImportError as error:
            raise LLMNotConfiguredError("the openai package is not installed") from error
        return OpenAI(
            api_key=self._config.api_key,
            base_url=self._config.base_url,
            timeout=self._config.timeout,
            max_retries=self._config.max_retries,
        )

    def _models(self) -> list[str]:
        fallback = self._config.fallback_model
        return [self._config.model] + ([fallback] if fallback and fallback != self._config.model else [])

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        """Call the provider with JSON schema enforcement and parse the result.

        An answer that failed the provider's schema check is asked for once
        more from the same model. Moves to the fallback model when the
        primary is overloaded (after the SDK's own retries) or its answer
        failed the check twice; other errors are raised as-is.
        """
        models = self._models()
        for position, model in enumerate(models):
            for attempt in range(_SCHEMA_ATTEMPTS_PER_MODEL):
                try:
                    response = self._client.chat.completions.create(
                        **self._request(model, messages, schema, schema_name)
                    )
                except Exception as error:
                    if _failed_schema_validation(error) and attempt + 1 < _SCHEMA_ATTEMPTS_PER_MODEL:
                        logger.warning("%s answer failed the schema check, asking again", model)
                        continue
                    last_model = position == len(models) - 1
                    if last_model or not (_is_overloaded(error) or _failed_schema_validation(error)):
                        raise LLMRequestError(sanitize_error(error)) from error
                    logger.warning(
                        "%s unavailable (%s), falling back to %s",
                        model,
                        sanitize_error(error),
                        models[position + 1],
                    )
                    break

                payload = _parse_json_content(_first_message_content(response))
                self.last_model = getattr(response, "model", None) or model
                return payload

    def _request(
        self, model: str, messages: list[dict[str, str]], schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self._config.temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": self._config.strict},
            },
        }
        if self._config.reasoning_effort:
            request["reasoning_effort"] = self._config.reasoning_effort
        return request


def _first_message_content(response: Any) -> str:
    """Pull the message content out of a chat completion response."""
    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as error:
        raise LLMResponseError("unexpected response shape") from error
    if not content or not str(content).strip():
        raise LLMResponseError("empty response")
    return str(content)


def _parse_json_content(content: str) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        raise LLMResponseError("malformed JSON response") from error
    if not isinstance(payload, dict):
        raise LLMResponseError("response was not a JSON object")
    return payload
