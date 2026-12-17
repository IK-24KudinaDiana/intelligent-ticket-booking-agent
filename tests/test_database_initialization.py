import sqlite3

from app import database


def test_init_db_creates_tables(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh_database.db"
    monkeypatch.setattr(database, "DB_NAME", str(db_path))
    database.init_db()
    assert db_path.exists()

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert "trip_requests" in tables
    assert "orders" in tables
    assert "search_results" in tables
    assert "bookings" in tables
    assert "dialog_state" in tables
    assert "passengers" in tables
    assert "clients" in tables
    assert "saved_passengers" in tables
