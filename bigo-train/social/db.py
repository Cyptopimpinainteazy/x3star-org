"""SQLite store for accounts, sessions, login throttling and Bigo link claims."""
import os
from contextlib import contextmanager
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS external_connections (
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    handle TEXT NOT NULL,
    did TEXT NOT NULL,
    secret_blob TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(account_id, provider)
);
CREATE TABLE IF NOT EXISTS workspace_sources (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    identifier TEXT NOT NULL,
    label TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(account_id, platform, identifier)
);
CREATE TABLE IF NOT EXISTS inbox_threads (
    id INTEGER PRIMARY KEY,
    account_low INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    account_high INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    UNIQUE(account_low, account_high),
    CHECK(account_low < account_high)
);
CREATE INDEX IF NOT EXISTS inbox_thread_high ON inbox_threads(account_high);
CREATE TABLE IF NOT EXISTS inbox_messages (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES inbox_threads(id) ON DELETE CASCADE,
    sender_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    nonce TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(thread_id, sender_id, nonce)
);
CREATE INDEX IF NOT EXISTS inbox_sender_rate ON inbox_messages(sender_id, created_at);
CREATE INDEX IF NOT EXISTS inbox_message_page ON inbox_messages(thread_id, id);
CREATE TABLE IF NOT EXISTS inbox_reads (
    thread_id INTEGER NOT NULL REFERENCES inbox_threads(id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    last_id INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(thread_id, account_id)
);
CREATE TABLE IF NOT EXISTS inbox_blocks (
    blocker_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    blocked_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    PRIMARY KEY(blocker_id, blocked_id),
    CHECK(blocker_id != blocked_id)
);
CREATE TABLE IF NOT EXISTS creator_profiles (
    account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL,
    published INTEGER NOT NULL DEFAULT 0 CHECK(published IN (0, 1)),
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS creator_published ON creator_profiles(published, account_id DESC);
CREATE INDEX IF NOT EXISTS creator_topic ON creator_profiles(published, topic, account_id DESC);
CREATE TABLE IF NOT EXISTS creator_links (
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    url TEXT NOT NULL,
    PRIMARY KEY (account_id, platform)
);
CREATE INDEX IF NOT EXISTS creator_platform ON creator_links(platform, account_id);
CREATE TABLE IF NOT EXISTS growth_daily (
    day TEXT NOT NULL,
    event TEXT NOT NULL,
    source TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(day, event, source, platform)
);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    bigo_id TEXT UNIQUE COLLATE NOCASE,
    bigo_verified_at INTEGER
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions(account_id);
CREATE TABLE IF NOT EXISTS login_throttle (
    username TEXT PRIMARY KEY,
    failures INTEGER NOT NULL,
    window_start INTEGER NOT NULL,
    locked_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS link_claims (
    account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    bigo_id TEXT NOT NULL,
    code TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
"""


def db_path() -> str:
    return os.getenv("SOCIAL_DB_PATH", "data/social.db")


def connect() -> sqlite3.Connection:
    path = Path(db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def transaction():
    """Commit or roll back and always close the connection."""
    conn = connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()
