"""Shared fixtures for the extraction tests.

The suite runs entirely offline. No test reaches a model provider: either the
provider is switched off, or a stub client is injected explicitly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

SAMPLE_DIR = Path(__file__).parent / "sample_documents"


@pytest.fixture(autouse=True)
def offline_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from a live provider, whatever the local environment."""
    monkeypatch.setenv("EXTRACTION_LLM_ENABLED", "false")
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "TEXT_LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)


def load_sample(name: str) -> dict[str, Any]:
    """Load a sample OCR payload by file name (with or without the suffix)."""
    filename = name if name.endswith(".json") else f"{name}.json"
    return json.loads((SAMPLE_DIR / filename).read_text(encoding="utf-8"))


@pytest.fixture
def sample():
    """Return the sample OCR payload loader."""
    return load_sample


class StubLLMClient:
    """Stand-in for a model provider, returning a canned payload or raising."""

    def __init__(self, payload: dict[str, Any] | None = None, error: Exception | None = None):
        self.payload = payload or {}
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        self.calls.append({"messages": messages, "schema": schema, "schema_name": schema_name})
        if self.error is not None:
            raise self.error
        return self.payload


@pytest.fixture
def stub_client():
    """Return a factory building stub provider clients."""

    def _build(payload: dict[str, Any] | None = None, error: Exception | None = None):
        return StubLLMClient(payload=payload, error=error)

    return _build


@pytest.fixture
def model_fields():
    """Build a model response payload from ``{field: (value, confidence)}``."""

    def _build(values: dict[str, tuple[Any, float]]) -> dict[str, Any]:
        return {
            name: {
                "value": value,
                "confidence": confidence,
                "reason": None if value is not None else "field_not_found",
            }
            for name, (value, confidence) in values.items()
        }

    return _build
