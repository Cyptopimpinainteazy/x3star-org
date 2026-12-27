import sqlite3

import pytest

from social import db


def test_connect_creates_tables_wal_and_foreign_keys(db_path):
    conn = db.connect()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"accounts", "sessions", "login_throttle", "link_claims"} <= tables
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_connect_is_idempotent(db_path):
    db.connect().close()
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0
    conn.close()


def test_bigo_id_is_unique_ignoring_case(db_path):
    conn = db.connect()
    conn.execute(
        "INSERT INTO accounts (username, password_hash, created_at, bigo_id) "
        "VALUES ('a_one', 'x', 1, 'Bigo.Ada')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO accounts (username, password_hash, created_at, bigo_id) "
            "VALUES ('b_two', 'x', 1, 'bigo.ada')"
        )
    conn.close()
