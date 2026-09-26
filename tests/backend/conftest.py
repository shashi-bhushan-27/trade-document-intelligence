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


def make_session_factory():
    """A fresh in-memory database shared by every session (and thread) that
    uses it - the API runs sync endpoints on a worker thread."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from backend import models  # noqa: F401 - registers the tables
    from backend.database import Base

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture(scope="session")
def new_database():
    """make_session_factory, for fixtures wider than one test."""
    return make_session_factory


@pytest.fixture
def db_session(monkeypatch: pytest.MonkeyPatch):
    """A session on a fresh database, which the API and the background
    processing job also use for the duration of the test."""
    from backend import hsn, main
    from backend.database import get_db

    session_factory = make_session_factory()
    monkeypatch.setattr(main, "SessionLocal", session_factory)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db
    hsn.reset_index()
    session = session_factory()
    yield session
    session.close()
    main.app.dependency_overrides.clear()
    hsn.reset_index()


@pytest.fixture
def client(db_session):
    from fastapi.testclient import TestClient

    from backend import main

    return TestClient(main.app)
