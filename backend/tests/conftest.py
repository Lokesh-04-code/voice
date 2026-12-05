"""Pytest fixtures providing isolated temporary SQLite databases and HTTP clients."""

from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import _build_engine, get_db, init_db
from app.main import create_app


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    """Return a unique temporary SQLite database path per test."""
    return tmp_path / "test_voiceguard.db"


@pytest.fixture()
def test_session_factory(test_db_path: Path) -> Generator[sessionmaker[Session], None, None]:
    """Create an isolated SQLite engine and initialized schema for a test."""
    engine = _build_engine(f"sqlite:///{test_db_path}")
    init_db(target_engine=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield session_factory
    finally:
        engine.dispose()


@pytest.fixture()
def test_app(test_session_factory: sessionmaker[Session]) -> FastAPI:
    """Return a FastAPI test app wired to the isolated test database."""
    settings = Settings(
        environment="test",
        max_batch_size=5,
        log_level="WARNING",
    )
    app = create_app(settings=settings)

    def _override_get_db() -> Generator[Session, None, None]:
        db = test_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    return app


@pytest.fixture()
def api_client(test_app: FastAPI) -> Generator[TestClient, None, None]:
    """Provide a synchronous HTTPX-backed TestClient bound to the test app."""
    with TestClient(test_app) as client:
        yield client
