"""Shared setup for backend tests.

backend.database refuses to import without DATABASE_URL, so point it at an
in-memory SQLite database before any test module imports the backend.
"""

import os

import pytest

os.environ["DATABASE_URL"] = "sqlite://"


@pytest.fixture(autouse=True)
def offline_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from a live provider, even with a key in .env."""
    monkeypatch.setenv("EXTRACTION_LLM_ENABLED", "false")
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "TEXT_LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
