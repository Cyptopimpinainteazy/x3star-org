"""Accounts, the login throttle, sessions and Bigo link claims. Database only."""
import sqlite3

from social import db
from social.security import (
    hash_password,
    hash_token,
    new_link_code,
    new_session_token,
    normalize_username,
    verify_password,
)

SESSION_SECONDS = 14 * 86400
THROTTLE_MAX = 8
THROTTLE_WINDOW = 900
THROTTLE_LOCK = 900
LINK_TTL = 86400

# Checked against unknown usernames too, so login timing does not reveal which names exist.
DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


class UsernameTaken(Exception):
    pass


class LoginLocked(Exception):
    pass


class BigoIdTaken(Exception):
    pass


class AlreadyLinked(Exception):
    pass


def create_account(username: str, password: str, now: int) -> int:
    name = normalize_username(username)
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO accounts (username, password_hash, created_at) VALUES (?, ?, ?)",
            (name, hash_password(password), now),
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise UsernameTaken(name) from exc
    finally:
        conn.close()


def _record_failure(conn: sqlite3.Connection, name: str, now: int) -> None:
    conn.execute(
        "DELETE FROM login_throttle WHERE window_start < ? AND locked_until < ?",
        (now - THROTTLE_WINDOW, now),
    )
    row = conn.execute(
        "SELECT failures, window_start FROM login_throttle WHERE username = ?", (name,)
    ).fetchone()
    if row is None or now - row["window_start"] > THROTTLE_WINDOW:
        failures, window_start = 1, now
    else:
        failures, window_start = row["failures"] + 1, row["window_start"]
    locked_until = now + THROTTLE_LOCK if failures >= THROTTLE_MAX else 0
    conn.execute(
        "INSERT INTO login_throttle (username, failures, window_start, locked_until) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(username) DO UPDATE SET "
        "failures = excluded.failures, window_start = excluded.window_start, "
        "locked_until = excluded.locked_until",
        (name, failures, window_start, locked_until),
    )


def authenticate(username: str, password: str, now: int) -> int | None:
    name = normalize_username(username)
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT locked_until FROM login_throttle WHERE username = ?", (name,)
        ).fetchone()
        if row and row["locked_until"] > now:
            raise LoginLocked(name)
        account = conn.execute(
            "SELECT id, password_hash FROM accounts WHERE username = ?", (name,)
        ).fetchone()
        stored = account["password_hash"] if account else DUMMY_HASH
        ok = verify_password(password, stored) and account is not None
        if ok:
            conn.execute("DELETE FROM login_throttle WHERE username = ?", (name,))
            conn.commit()
            return account["id"]
        _record_failure(conn, name, now)
        conn.commit()
        return None
    finally:
        conn.close()


def create_session(account_id: int, now: int) -> str:
    token = new_session_token()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO sessions (token_hash, account_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (hash_token(token), account_id, now, now + SESSION_SECONDS),
        )
        conn.commit()
    finally:
        conn.close()
    return token


def session_account_id(token: str | None, now: int) -> int | None:
    if not token:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT account_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (hash_token(token), now),
        ).fetchone()
        return row["account_id"] if row else None
    finally:
        conn.close()


def delete_session(token: str | None) -> None:
    if not token:
        return
    conn = db.connect()
    try:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
        conn.commit()
    finally:
        conn.close()


def get_account(account_id: int) -> dict | None:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, username, bigo_id, bigo_verified_at FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def start_link_claim(account_id: int, bigo_id: str, now: int) -> dict:
    conn = db.connect()
    try:
        current = conn.execute(
            "SELECT bigo_id FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        if current is None:
            raise ValueError(f"no account {account_id}")
        if current["bigo_id"]:
            raise AlreadyLinked(current["bigo_id"])
        taken = conn.execute(
            "SELECT id FROM accounts WHERE bigo_id = ? COLLATE NOCASE AND id != ?",
            (bigo_id, account_id),
        ).fetchone()
        if taken:
            raise BigoIdTaken(bigo_id)
        claim = {"bigo_id": bigo_id, "code": new_link_code(), "expires_at": now + LINK_TTL}
        conn.execute(
            "INSERT OR REPLACE INTO link_claims (account_id, bigo_id, code, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (account_id, bigo_id, claim["code"], claim["expires_at"]),
        )
        conn.commit()
        return claim
    finally:
        conn.close()


def get_link_claim(account_id: int, now: int) -> dict | None:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT bigo_id, code, expires_at FROM link_claims "
            "WHERE account_id = ? AND expires_at > ?",
            (account_id, now),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def complete_link(account_id: int, bigo_id: str, code: str, now: int) -> bool:
    """Link the Bigo ID only if the active claim still holds this exact ID and code.

    The check and the write share one transaction. A claim that was replaced or
    expired during the scraper check returns False, so an unproven ID never links.
    """
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        claim = conn.execute(
            "SELECT bigo_id FROM link_claims "
            "WHERE account_id = ? AND bigo_id = ? AND code = ? AND expires_at > ?",
            (account_id, bigo_id, code, now),
        ).fetchone()
        if claim is None:
            conn.rollback()
            return False
        current = conn.execute(
            "SELECT bigo_id FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        if current["bigo_id"]:
            conn.rollback()
            raise AlreadyLinked(current["bigo_id"])
        try:
            conn.execute(
                "UPDATE accounts SET bigo_id = ?, bigo_verified_at = ? WHERE id = ?",
                (bigo_id, now, account_id),
            )
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise BigoIdTaken(bigo_id) from exc
        conn.execute("DELETE FROM link_claims WHERE account_id = ?", (account_id,))
        conn.commit()
        return True
    finally:
        conn.close()


def remove_link(account_id: int) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE accounts SET bigo_id = NULL, bigo_verified_at = NULL WHERE id = ?",
            (account_id,),
        )
        conn.execute("DELETE FROM link_claims WHERE account_id = ?", (account_id,))
        conn.commit()
    finally:
        conn.close()
