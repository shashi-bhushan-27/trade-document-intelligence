"""Model provider boundary for the extraction pipeline.

The extractor depends only on the :class:`LLMClient` protocol defined here,
so a provider implementation, a shared client owned by the backend service,
or a stub in tests can be supplied without touching the extraction logic.
The provider actually used by :func:`build_client_from_env` lives in
:mod:`extraction.gemini` - see that module for why (handwritten documents on
this project's OCR fallback path also need Gemini's vision input, so a
single provider covers both extraction paths).

Credentials are read from the environment and never logged.
"""

from __future__ import annotations

import logging
from typing import Any, Mapping, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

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


def is_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return whether model assisted extraction is switched on."""
    import os

    env = os.environ if env is None else env
    return env.get("EXTRACTION_LLM_ENABLED", "true").strip().lower() not in {"0", "false", "no"}


def build_client_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """Build the default client, or ``None`` when the provider is unavailable.

    A missing provider is an expected state, not an error: the extractor falls
    back to deterministic rules and reports the degradation in its warnings.
    The concrete provider (Gemini) lives in :mod:`extraction.gemini`; imported
    lazily here so this module has no hard dependency on the provider SDK.
    """
    from extraction import gemini

    if not is_enabled(env):
        logger.info("model assisted extraction disabled by configuration")
        return None
    try:
        return gemini.GeminiExtractionClient(gemini.GeminiConfig.from_env(env))
    except LLMError as error:
        logger.info("model assisted extraction unavailable: %s", error)
        return None
