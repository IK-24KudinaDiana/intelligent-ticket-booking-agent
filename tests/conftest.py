import pytest

from app import database


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_NAME", str(tmp_path / "test_database.db"))
    monkeypatch.setenv("OLLAMA_SLOTS", "0")
    database.init_db()
