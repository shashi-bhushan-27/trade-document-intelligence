"""Model provider boundary for the extraction pipeline.

Everything provider specific lives here. The extractor depends only on the
:class:`LLMClient` protocol, so a different provider, a shared client owned by
the backend service, or a stub in tests can be supplied without touching the
extraction logic.

Credentials are read from the environment and never logged.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 2


class LLMError(Exception):
    """Base class for model provider failures."""


class LLMNotConfiguredError(LLMError):
    """Raised when no usable provider configuration is available."""


class LLMRequestError(LLMError):
    """Raised when the provider call fails or times out."""


class LLMResponseError(LLMError):
    """Raised when the provider returns an empty or malformed response."""


@runtime_checkable
class LLMClient(Protocol):
    """Minimal contract the extractor needs from a model provider."""

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        """Return the model's JSON response as a dictionary."""


def sanitize_error(error: BaseException) -> str:
    """Render an error without leaking credentials or document content.

    Provider exceptions can echo request payloads, so only the exception type is
    reported outward. Full details stay in the caller's own logs.
    """
    return f"{type(error).__name__}"


@dataclass(frozen=True)
class OpenAIConfig:
    """Configuration for the OpenAI backed client."""

    api_key: str
    model: str = DEFAULT_MODEL
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    temperature: float = 0.0
    base_url: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "OpenAIConfig":
        """Build configuration from environment variables.

        Raises:
            LLMNotConfiguredError: when no API key is available.
        """
        env = os.environ if env is None else env
        api_key = env.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise LLMNotConfiguredError("OPENAI_API_KEY is not set")
        return cls(
            api_key=api_key,
            model=env.get("EXTRACTION_LLM_MODEL", DEFAULT_MODEL),
            timeout=_as_float(env.get("EXTRACTION_LLM_TIMEOUT"), DEFAULT_TIMEOUT_SECONDS),
            max_retries=int(_as_float(env.get("EXTRACTION_LLM_MAX_RETRIES"), DEFAULT_MAX_RETRIES)),
            temperature=_as_float(env.get("EXTRACTION_LLM_TEMPERATURE"), 0.0),
            base_url=env.get("OPENAI_BASE_URL") or None,
        )


def _as_float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        logger.warning("invalid numeric configuration value, using default %s", default)
        return default


class OpenAIExtractionClient:
    """:class:`LLMClient` implementation backed by the OpenAI SDK."""

    def __init__(self, config: OpenAIConfig | None = None, client: Any | None = None) -> None:
        self._config = config or OpenAIConfig.from_env()
        self._client = client if client is not None else self._build_client()

    def _build_client(self) -> Any:
        try:
            from openai import OpenAI
        except ImportError as error:  # pragma: no cover - depends on the install
            raise LLMNotConfiguredError("the openai package is not installed") from error
        return OpenAI(
            api_key=self._config.api_key,
            base_url=self._config.base_url,
            timeout=self._config.timeout,
            max_retries=self._config.max_retries,
        )

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        """Call the provider with JSON schema enforcement and parse the result."""
        try:
            response = self._client.chat.completions.create(
                model=self._config.model,
                messages=messages,
                temperature=self._config.temperature,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": schema_name, "schema": schema, "strict": True},
                },
            )
        except Exception as error:  # provider errors, timeouts, transport failures
            raise LLMRequestError(sanitize_error(error)) from error

        return _parse_json_content(_first_message_content(response))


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


def is_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return whether model assisted extraction is switched on."""
    env = os.environ if env is None else env
    return env.get("EXTRACTION_LLM_ENABLED", "true").strip().lower() not in {"0", "false", "no"}


def build_client_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """Build the default client, or ``None`` when the provider is unavailable.

    A missing provider is an expected state, not an error: the extractor falls
    back to deterministic rules and reports the degradation in its warnings.
    """
    if not is_enabled(env):
        logger.info("model assisted extraction disabled by configuration")
        return None
    try:
        return OpenAIExtractionClient(OpenAIConfig.from_env(env))
    except LLMError as error:
        logger.info("model assisted extraction unavailable: %s", error)
        return None
