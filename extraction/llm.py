"""Model provider boundary for the extraction pipeline.

The extractor depends only on the :class:`LLMClient` protocol defined here,
so a provider implementation, a shared client owned by the backend service,
or a stub in tests can be supplied without touching the extraction logic.
The concrete providers live in :mod:`extraction.openai_compatible` (Groq /
self-hosted open models, preferred for reading OCR text) and
:mod:`extraction.gemini` (text fallback, plus the image path for
handwritten documents); see :func:`build_client_from_env`.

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

    Provider exceptions can echo request payloads, so only the exception type
    (plus an HTTP status code, when the provider error carries one) is
    reported outward. Full details stay in the caller's own logs.
    """
    # OpenAI-style errors carry the HTTP status as status_code (their "code"
    # is a string slug); google-genai errors carry it as code.
    for attribute in ("status_code", "code"):
        code = getattr(error, attribute, None)
        if isinstance(code, int):
            return f"{type(error).__name__} {code}"
    return f"{type(error).__name__}"


class FallbackLLMClient:
    """Tries each provider in order, moving on when one fails.

    Exposes last_model like the provider clients, naming the model that
    actually answered.
    """

    def __init__(self, clients: list[LLMClient]) -> None:
        self._clients = list(clients)
        self.last_model: str | None = None

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        last_error: LLMError | None = None
        for client in self._clients:
            try:
                payload = client.complete_json(messages, schema, schema_name)
            except LLMError as error:
                logger.warning(
                    "%s failed (%s), trying the next provider",
                    type(client).__name__,
                    error,
                )
                last_error = error
                continue
            self.last_model = getattr(client, "last_model", None)
            return payload
        raise last_error or LLMNotConfiguredError("no provider configured")


def is_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return whether model assisted extraction is switched on."""
    import os

    env = os.environ if env is None else env
    return env.get("EXTRACTION_LLM_ENABLED", "true").strip().lower() not in {"0", "false", "no"}


def build_printed_fields_client_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """The client for the separate printed-fields listing, or ``None``.

    Measured on a real Tally invoice, Gemini listed every printed field on
    each run while gpt-oss-120b listed 20-44 of them, so by default the
    listing is asked of Gemini in its own call (key fields and line items
    stay with the main client). PRINTED_FIELDS_PROVIDER=same keeps the
    main call's list and makes no extra call.
    """
    import os

    from extraction import gemini

    env = os.environ if env is None else env
    if not is_enabled(env):
        return None
    if env.get("PRINTED_FIELDS_PROVIDER", "gemini").strip().lower() != "gemini":
        return None
    try:
        return gemini.GeminiExtractionClient(gemini.GeminiConfig.from_env(env))
    except LLMError as error:
        logger.info("printed-fields provider unavailable: %s", error)
        return None


def build_client_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """Build the text-extraction client, or ``None`` when no provider is usable.

    Providers, in order of preference, each used only if configured:

    1. an OpenAI-compatible endpoint (:mod:`extraction.openai_compatible`) -
       Groq's open-weight gpt-oss by default, or a self-hosted model;
    2. Gemini (:mod:`extraction.gemini`), as the fallback.

    A missing provider is an expected state, not an error: the extractor
    falls back to deterministic rules and reports the degradation in its
    warnings. Provider modules are imported lazily so this module has no
    hard dependency on any provider SDK.
    """
    from extraction import gemini, openai_compatible

    if not is_enabled(env):
        logger.info("model assisted extraction disabled by configuration")
        return None

    builders = (
        lambda: openai_compatible.OpenAICompatibleExtractionClient(
            openai_compatible.OpenAICompatibleConfig.from_env(env)
        ),
        lambda: gemini.GeminiExtractionClient(gemini.GeminiConfig.from_env(env)),
    )

    clients: list[LLMClient] = []
    for build in builders:
        try:
            clients.append(build())
        except LLMError as error:
            logger.info("text-extraction provider unavailable: %s", error)

    if not clients:
        return None
    return clients[0] if len(clients) == 1 else FallbackLLMClient(clients)
