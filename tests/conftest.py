"""Pytest configuration with isolated temporary SQLite databases."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app, ensure_initialized  # noqa: E402


@pytest.fixture()
def temp_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Configure an isolated temporary SQLite database for each test."""
    db_file = tmp_path / "test_transit.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    ensure_initialized(db_path=db_file, seed=True)
    return db_file


@pytest.fixture()
def client(temp_db_path: Path) -> TestClient:
    """FastAPI TestClient backed by an isolated temporary database."""
    with TestClient(app) as test_client:
        yield test_client
