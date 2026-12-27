# Social Profiles Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Execution is native and inline in this session; no subagents.

**Goal:** Add username-and-password accounts with cookie sessions, a Bigo ID link proven by a one-time code, and an account page, without changing the rider or money routes that the open decision still covers.

**Architecture:** A `social/` package holds the logic. `security.py` does hashing, tokens and validators. `db.py` owns the SQLite schema and connections. `accounts.py` handles accounts, the login throttle, sessions and link claims. `routes.py` is a FastAPI router mounted in `main.py`. The scraper gains one check that looks for an exact code on a public Bigo page. Pages reuse the existing terminal CSS and design tokens.

**Tech Stack:** Python 3.12, FastAPI, Jinja2, SQLite (standard-library `sqlite3`), `hashlib.scrypt`, pytest (dev only), Playwright (existing; used by the scraper only).

**Spec:** `docs/superpowers/specs/2026-12-27-social-profiles-design.md`

## Global Constraints

- No new runtime dependencies. The social layer uses the standard library only. `pytest` goes in `requirements-dev.txt`.
- Cookie `x3_session`: HttpOnly, SameSite=Lax, Path=/, Secure unless `SECURE_COOKIES=0`, max age 1209600 seconds (14 days). Host-only, no `Domain`.
- Passwords: 10 to 128 characters. Hash: `hashlib.scrypt`, n=16384, r=8, p=1, 16-byte salt, 32-byte key. Stored as `scrypt$16384$8$1$<salt hex>$<key hex>`.
- Usernames: 3 to 24 characters from `[a-z0-9_]`. Compared and stored lowercase.
- Bigo IDs: 3 to 32 characters from `[A-Za-z0-9_.]`.
- Throttle: 8 failures within a 900-second window lock that name for 900 seconds. Applies to unknown names too.
- Link code: `X3-` followed by 8 characters from `0123456789ABCDEFGHJKMNPQRSTVWXYZ`. Valid for 86400 seconds.
- Success redirects are `303`.
- Status codes: invalid, mismatched or taken name 400; wrong credentials 401; lock 429; foreign Origin 403; link conflict 409; no active code 400.
- Never log or echo passwords, session tokens or link codes.
- No commit steps: `bigo-train/` is not under version control. Phase 0 backup: `/home/lojak/backups/bigo-train-pre-social-20261227.tar.gz`.
- Run tests from `bigo-train/` with `.venv/bin/python -m pytest -q`.
- Visual rules: colours and type only from `static/tokens.css`; hard corners; no shadows; no emoji; sentence case; `// eyebrow` labels; one display headline per page, ending in the blinking `_` cursor.

## Review Focus

1. Usernames that differ only by case, or use lookalike Unicode, must not create a second account. Pinned by `test_username_rules` (Task 1), `test_usernames_are_unique_ignoring_case` (Task 3), `test_duplicate_username_is_refused` (Task 5).
2. A 9-character password is refused. A 129-character password is refused before any hashing. Pinned by `test_password_length_bounds` (Task 1) and `test_bad_signup_inputs_are_refused` (Task 5).
3. Repeated guesses, including against names that do not exist, lock out. Pinned by `test_eight_failures_lock_the_name_even_for_unknown_accounts` (Task 3) and `test_login_lock_returns_429` (Task 5).
4. Two accounts claiming one Bigo ID, an expired claim, a scraper that finds nothing, or an empty code: exactly one link is written, and every other path fails with a clear message. Pinned by `test_second_claim_on_the_same_id_loses_the_race` and `test_claim_expires_after_24_hours` (Task 3), `test_empty_marker_never_opens_a_browser` (Task 4), `test_link_verify_without_code_or_match` (Task 5).
5. Cross-site form posts, replayed cookies and garbage cookies. Pinned by `test_cross_origin_post_is_refused`, `test_logout_revokes_the_session` and `test_garbage_or_missing_cookie_is_treated_as_logged_out` (Task 5).

---

## File Structure

Create:
- `social/__init__.py`: package marker, one docstring.
- `social/security.py`: hashing, tokens, validators, link codes. No I/O.
- `social/db.py`: database path, connection, schema.
- `social/accounts.py`: accounts, throttle, sessions, link claims. Database only.
- `social/routes.py`: FastAPI router: pages, forms, cookies, Origin check.
- `templates/signup.html`, `templates/login.html`, `templates/account.html`.
- `tests/test_security.py`, `tests/test_db.py`, `tests/test_accounts.py`, `tests/test_scraper_marker.py`, `tests/test_routes.py`.
- `requirements-dev.txt`.

Modify:
- `main.py`: include the social router (Task 5).
- `scraper.py`: add `page_contains_marker` and `find_marker_on_bigo_page` (Task 4). Existing functions stay as they are.
- `docker-compose.yml`, `Caddyfile`, `.gitignore` (Task 6).

Existing and kept: `tests/conftest.py`, `tests/test_money_and_admin.py`.

---

### Task 1: Security primitives

**Files:**
- Create: `social/__init__.py`, `social/security.py`
- Test: `tests/test_security.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `hash_password(password: str) -> str`
  - `verify_password(password: str, stored: str) -> bool`: returns False for any malformed stored value; never raises
  - `hash_token(token: str) -> str`: SHA-256 hex digest
  - `new_session_token() -> str`: `secrets.token_urlsafe(32)`
  - `normalize_username(raw: str) -> str`: strip, then lowercase
  - `validate_username(username: str) -> str | None`: error text, or None. Expects a normalized name.
  - `validate_password(password: str) -> str | None`
  - `validate_bigo_id(bigo_id: str) -> str | None`
  - `new_link_code() -> str`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_security.py
import hashlib
import re

from social import security as s


def test_password_hash_is_salted_scrypt_and_verifies():
    a = s.hash_password("correct horse 1")
    b = s.hash_password("correct horse 1")
    assert a != b
    assert a.startswith("scrypt$16384$8$1$")
    assert s.verify_password("correct horse 1", a) is True
    assert s.verify_password("correct horse 2", a) is False


def test_verify_password_rejects_malformed_values():
    assert s.verify_password("anything", "not-a-hash") is False


def test_tokens_are_long_unique_and_hashed_with_sha256():
    t1, t2 = s.new_session_token(), s.new_session_token()
    assert t1 != t2 and len(t1) >= 43
    assert s.hash_token("abc") == hashlib.sha256(b"abc").hexdigest()


def test_username_rules():
    assert s.normalize_username("  Ada_Lovelace ") == "ada_lovelace"
    assert s.validate_username("ada_lovelace") is None
    assert s.validate_username("ab") is not None
    assert s.validate_username("a" * 25) is not None
    assert s.validate_username("bad name") is not None
    assert s.validate_username("ａｄａ") is not None  # fullwidth lookalike


def test_password_length_bounds():
    assert s.validate_password("x" * 9) is not None
    assert s.validate_password("x" * 10) is None
    assert s.validate_password("x" * 128) is None
    assert s.validate_password("x" * 129) is not None


def test_bigo_id_rules():
    assert s.validate_bigo_id("ab") is not None
    assert s.validate_bigo_id("bigo.user_01") is None
    assert s.validate_bigo_id("bad id") is not None


def test_link_code_uses_crockford_alphabet():
    assert re.fullmatch(r"X3-[0-9A-HJKMNP-TV-Z]{8}", s.new_link_code())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_security.py`
Expected: collection error, `ModuleNotFoundError: No module named 'social'`.

- [ ] **Step 3: Implement `social/security.py`**

Create `social/__init__.py` with a one-line docstring. In `security.py`, define `PASSWORD_MIN = 10`, `PASSWORD_MAX = 128`, `USERNAME_RE = re.compile(r"[a-z0-9_]{3,24}")`, `BIGO_ID_RE = re.compile(r"[A-Za-z0-9_.]{3,32}")` and `CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"`. Match with `fullmatch`, so the fullwidth name is refused. Hash with `hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)` and a 16-byte salt from `secrets.token_bytes`. Compare with `hmac.compare_digest`. Build the link code with `secrets.choice` over `CROCKFORD`, eight times, after the `X3-` prefix.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_security.py`
Expected: `7 passed`.

---

### Task 2: Database schema and connections

**Files:**
- Create: `social/db.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `db_path() -> str`: returns `os.getenv("SOCIAL_DB_PATH", "data/social.db")`. Read on every call, not at import, so tests can change it.
  - `connect() -> sqlite3.Connection`: creates the parent folder, opens the file with `timeout=5`, sets `row_factory = sqlite3.Row`, runs `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`, runs `SCHEMA`, and returns the connection.
  - `SCHEMA`: `CREATE TABLE IF NOT EXISTS` for `accounts`, `sessions`, `login_throttle` and `link_claims`, with the columns the design doc lists. `sessions` gets an index on `account_id`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_db.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_db.py`
Expected: `ModuleNotFoundError: No module named 'social.db'`.

- [ ] **Step 3: Implement `social/db.py`**

Write `db_path()`, `SCHEMA` and `connect()` as listed under Interfaces.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_db.py`
Expected: `2 passed`.

---

### Task 3: Account store, throttle, sessions and link claims

**Files:**
- Create: `social/accounts.py`
- Test: `tests/test_accounts.py`

**Interfaces:**
- Consumes: `social.db.connect`; everything in `social.security`.
- Produces:
  - Exceptions: `UsernameTaken`, `LoginLocked`, `BigoIdTaken`, `AlreadyLinked`.
  - Constants: `SESSION_SECONDS = 14 * 86400`, `THROTTLE_MAX = 8`, `THROTTLE_WINDOW = 900`, `THROTTLE_LOCK = 900`, `LINK_TTL = 86400`.
  - `create_account(username: str, password: str, now: int) -> int`: normalizes the name; raises `UsernameTaken` on a duplicate.
  - `authenticate(username: str, password: str, now: int) -> int | None`: raises `LoginLocked` while the name is locked.
  - `create_session(account_id: int, now: int) -> str`
  - `session_account_id(token: str | None, now: int) -> int | None`
  - `delete_session(token: str | None) -> None`
  - `get_account(account_id: int) -> dict | None`: keys `id`, `username`, `bigo_id`, `bigo_verified_at`.
  - `start_link_claim(account_id: int, bigo_id: str, now: int) -> dict`: keys `bigo_id`, `code`, `expires_at`. Raises `AlreadyLinked` if the account already has a link, and `BigoIdTaken` if another account has that ID.
  - `get_link_claim(account_id: int, now: int) -> dict | None`
  - `complete_link(account_id: int, now: int) -> bool`: returns False when there is no active claim; raises `BigoIdTaken` on a race.
  - `remove_link(account_id: int) -> None`

Behaviour: `authenticate` checks the lock first, then looks up the normalized name. For an unknown name it still runs `verify_password` against a module-level `DUMMY_HASH`, so timing does not reveal which names exist. On success it deletes the throttle row. On failure it calls `record_failure`, which counts within the window, locks at `THROTTLE_MAX`, and on every failure deletes stale rows (window started more than `THROTTLE_WINDOW` ago and not locked). `create_session` stores only `hash_token(token)`. `session_account_id` filters on `expires_at > now`. `start_link_claim` uses `INSERT OR REPLACE` keyed by account. Translate `sqlite3.IntegrityError` at the insert and update sites into `UsernameTaken` and `BigoIdTaken`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_accounts.py
import pytest

from social import accounts as a
from social import db
from social.security import hash_token

NOW = 1_800_000_000
PW = "correct horse battery"


def test_create_then_authenticate(db_path):
    a.create_account("Ada_01", PW, NOW)
    assert a.authenticate("ADA_01", PW, NOW) is not None
    assert a.authenticate("ada_01", "wrong password x", NOW) is None
    assert a.authenticate("nobody_here", PW, NOW) is None


def test_usernames_are_unique_ignoring_case(db_path):
    a.create_account("ada_01", PW, NOW)
    with pytest.raises(a.UsernameTaken):
        a.create_account("ADA_01", PW, NOW)


def test_eight_failures_lock_the_name_even_for_unknown_accounts(db_path):
    a.create_account("ada_01", PW, NOW)
    for _ in range(8):
        assert a.authenticate("ada_01", "wrong password x", NOW) is None
    with pytest.raises(a.LoginLocked):
        a.authenticate("ada_01", PW, NOW + 1)
    for _ in range(8):
        assert a.authenticate("ghost_user", "wrong password x", NOW) is None
    with pytest.raises(a.LoginLocked):
        a.authenticate("ghost_user", "wrong password x", NOW + 1)


def test_lock_expires_after_900_seconds(db_path):
    a.create_account("ada_01", PW, NOW)
    for _ in range(8):
        a.authenticate("ada_01", "wrong password x", NOW)
    assert a.authenticate("ada_01", PW, NOW + 900) is not None


def test_stale_throttle_rows_are_pruned(db_path):
    a.authenticate("old_name", "wrong password x", NOW)
    a.authenticate("new_name", "wrong password x", NOW + 2000)
    count = db.connect().execute(
        "SELECT COUNT(*) FROM login_throttle WHERE username = 'old_name'"
    ).fetchone()[0]
    assert count == 0


def test_session_round_trip_expiry_and_revocation(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    token = a.create_session(acc, NOW)
    assert a.session_account_id(token, NOW) == acc
    assert a.session_account_id(token, NOW + 14 * 86400) is None
    assert a.session_account_id("tampered", NOW) is None
    assert a.session_account_id(None, NOW) is None
    a.delete_session(token)
    assert a.session_account_id(token, NOW) is None


def test_sessions_store_only_the_hash(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    token = a.create_session(acc, NOW)
    rows = db.connect().execute("SELECT token_hash FROM sessions").fetchall()
    assert [r[0] for r in rows] == [hash_token(token)]


def test_link_claim_issue_replace_and_complete(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    first = a.start_link_claim(acc, "bigo.ada", NOW)
    assert first["code"].startswith("X3-") and first["expires_at"] == NOW + 86400
    second = a.start_link_claim(acc, "bigo.ada", NOW + 5)
    assert second["code"] != first["code"]
    assert a.get_link_claim(acc, NOW + 6)["code"] == second["code"]
    assert a.complete_link(acc, NOW + 7) is True
    assert a.get_account(acc)["bigo_id"] == "bigo.ada"
    assert a.get_link_claim(acc, NOW + 7) is None


def test_claim_expires_after_24_hours(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    a.start_link_claim(acc, "bigo.ada", NOW)
    assert a.get_link_claim(acc, NOW + 86400) is None
    assert a.complete_link(acc, NOW + 86400) is False


def test_second_claim_on_the_same_id_loses_the_race(db_path):
    ada = a.create_account("ada_01", PW, NOW)
    bob = a.create_account("bob_01", PW, NOW)
    a.start_link_claim(ada, "bigo.race", NOW)
    a.start_link_claim(bob, "bigo.race", NOW)  # both pending: nothing linked yet
    assert a.complete_link(ada, NOW) is True
    with pytest.raises(a.BigoIdTaken):
        a.complete_link(bob, NOW)


def test_taken_id_cannot_be_claimed_and_linked_account_must_unlink_first(db_path):
    ada = a.create_account("ada_01", PW, NOW)
    bob = a.create_account("bob_01", PW, NOW)
    a.start_link_claim(ada, "bigo.ada", NOW)
    a.complete_link(ada, NOW)
    with pytest.raises(a.BigoIdTaken):
        a.start_link_claim(bob, "bigo.ada", NOW)
    with pytest.raises(a.AlreadyLinked):
        a.start_link_claim(ada, "bigo.other", NOW)


def test_remove_link_clears_the_id(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    a.start_link_claim(acc, "bigo.ada", NOW)
    a.complete_link(acc, NOW)
    a.remove_link(acc)
    assert a.get_account(acc)["bigo_id"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_accounts.py`
Expected: `ModuleNotFoundError: No module named 'social.accounts'`.

- [ ] **Step 3: Implement `social/accounts.py`**

Implement the interfaces and behaviour above. Each public function opens its own connection from `db.connect()`, commits explicitly and closes it.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_accounts.py`
Expected: `12 passed`.

---

### Task 4: Exact-code check on a Bigo page

**Files:**
- Modify: `scraper.py` (append two functions; existing functions untouched)
- Test: `tests/test_scraper_marker.py`

**Interfaces:**
- Consumes: `_new_bigo_page` already in `scraper.py`.
- Produces:
  - `page_contains_marker(html: str, marker: str) -> bool`: pure. Returns False for an empty marker; otherwise a case-insensitive substring test.
  - `async def find_marker_on_bigo_page(bigo_id: str, marker: str) -> bool`: returns False without opening a browser when the marker is empty. Otherwise it follows the steps in `verify_bigo_bulletin_post` (open the page, click the Posts/Bar/Moments tab if present, read the content) and returns `page_contains_marker(content, marker)`. Any exception returns False.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_scraper_marker.py
import asyncio

import scraper


def test_marker_match_is_case_insensitive_and_never_matches_empty():
    assert scraper.page_contains_marker("<p>x3-abcd2345</p>", "X3-ABCD2345") is True
    assert scraper.page_contains_marker("<p>hello</p>", "X3-ABCD2345") is False
    assert scraper.page_contains_marker("<p>anything</p>", "") is False


def test_empty_marker_never_opens_a_browser():
    assert asyncio.run(scraper.find_marker_on_bigo_page("bigo.ada", "")) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_scraper_marker.py`
Expected: `AttributeError: module 'scraper' has no attribute 'page_contains_marker'`.

- [ ] **Step 3: Implement in `scraper.py`**

Append both functions. Copy the tab-click calls from `verify_bigo_bulletin_post` rather than refactoring that function, so the existing bulletin check does not change.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_scraper_marker.py`
Expected: `2 passed`. The live bigo.tv check is not in the suite. It is a manual step in Task 7.

---

### Task 5: Routes, pages and the Origin check

**Files:**
- Create: `social/routes.py`, `templates/signup.html`, `templates/login.html`, `templates/account.html`
- Test: `tests/test_routes.py`

**Step 0, before any template is written:** invoke `ui-consistency:finding-patterns`. The SessionStart hook requires it for user-visible pages. Use its output to confirm the nav, panel, label and error patterns, and note in the report which patterns it settled.

**Interfaces:**
- Consumes: `social.accounts.*`, `social.security.*`, `scraper.find_marker_on_bigo_page`.
- Produces:
  - `router: APIRouter`
  - `SESSION_COOKIE = "x3_session"`
  - `SECURE_COOKIES: bool = os.getenv("SECURE_COOKIES", "1") == "1"`
  - `current_account(request: Request) -> dict | None`
  - `require_same_origin(request: Request) -> None`: if an `Origin` header is present and its netloc differs from the `Host` header, raise `HTTPException(403)`.
  - Context for `account.html`: `account` (the `get_account` dict plus `verified_text: str | None`, the `bigo_verified_at` date in UTC as `YYYY-MM-DD`), `claim` (dict or None), `error` (str or None), `notice` (str or None).

Routes:

| Route | Success | Refusals |
|---|---|---|
| `GET /signup` | 200, signup page | |
| `POST /signup` (`username`, `password`, `password_confirm`) | 303 to `/account`; sets cookie | 400 invalid, mismatched or `That username is taken.`; 403 foreign Origin |
| `GET /login` | 200, login page | |
| `POST /login` (`username`, `password`) | 303 to `/account`; sets cookie | 401 `Username or password is wrong.`; 429 `Too many attempts. Try again in a few minutes.`; 403 |
| `POST /logout` | 303 to `/login`; clears cookie | 403 |
| `GET /account` | 200, account page | 303 to `/login` without a valid session |
| `POST /account/link/start` (`bigo_id`) | 200, account page showing the code | 400 invalid ID; 409 `Remove the current link first.` (`AlreadyLinked`) or `That Bigo ID is already linked to another account.` (`BigoIdTaken`); 303 without a session |
| `POST /account/link/verify` | 200, notice `Linked and verified.` | 400 `No active code. Start again.` (no claim, or the claim expired during the check); 400 `Code not found yet. Make sure the post is public and contains the code exactly.`; 409 on a race; 303 without a session |
| `POST /account/link/remove` | 200, notice `Link removed.` | 303 without a session |

Details:
- Set the cookie with `response.set_cookie(SESSION_COOKIE, token, max_age=1209600, httponly=True, samesite="lax", secure=SECURE_COOKIES, path="/")`.
- Call `validate_username` on `normalize_username(username)` and `validate_password` before any hashing, so a 129-character password never reaches scrypt.
- Never echo the password. Forms re-render with the username only.
- `verify` is `async def`, because the scraper is async. The other routes are plain `def`.
- Templates: each repeats the `<head>` from `affiliate.html` (fonts, `/static/tokens.css`, `/static/x3-terminal.css`). The nav matches `affiliate.html` and adds `// Account`. Every field has a `<label>`. Errors render in `<p class="body" role="alert">`. Never use `|safe`.
- `signup.html` and `login.html`: an eyebrow `// ACCOUNT`, a `<h1 class="h1">` headline ending in `<span class="cursor">_</span>` (`Create account` / `Log in`), one panel with the form, a submit `btn-primary`, and a link to the other page.
- `account.html`: eyebrow `// ACCOUNT`, headline `Your account_`, a panel `Signed in as {username}`. If linked: a `tag tag-a` reading `Linked and verified`, the Bigo ID, the verified date, a link to `/u/{bigo_id}`, and a `Remove link` form posting to `/account/link/remove`. If not linked: a `Link a Bigo ID` form posting to `/account/link/start`. If a claim is active: show the code in an `<p class="h2">`, the sentence `Post this exact code publicly on your Bigo profile (Posts tab), then press Verify.`, and a `Verify` form posting to `/account/link/verify`. Always: a `Log out` form posting to `/logout`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_routes.py
import re

from social import accounts, db

PW = "correct horse battery"


def signup(client, username="ada_01", password=PW, origin=None):
    headers = {"Origin": origin} if origin else {}
    return client.post(
        "/signup",
        data={"username": username, "password": password, "password_confirm": password},
        headers=headers,
        follow_redirects=False,
    )


def test_signup_sets_cookie_and_redirects_to_account(client):
    res = signup(client)
    assert res.status_code == 303 and res.headers["location"] == "/account"
    cookie = res.headers["set-cookie"].lower()
    assert "x3_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/account", follow_redirects=False).status_code == 200


def test_bad_signup_inputs_are_refused(client):
    assert signup(client, username="ab").status_code == 400
    assert signup(client, password="x" * 129).status_code == 400
    mismatch = client.post(
        "/signup",
        data={"username": "ada_01", "password": PW, "password_confirm": "different one"},
        follow_redirects=False,
    )
    assert mismatch.status_code == 400
    signup(client)
    client.cookies.clear()
    taken = signup(client, username="ADA_01")
    assert taken.status_code == 400 and "taken" in taken.text.lower()


def test_duplicate_username_is_refused(client):
    signup(client)
    client.cookies.clear()
    assert signup(client, username="Ada_01").status_code == 400


def test_wrong_password_is_generic(client):
    signup(client)
    client.post("/logout", follow_redirects=False)
    res = client.post(
        "/login", data={"username": "ada_01", "password": "wrong password x"}, follow_redirects=False
    )
    assert res.status_code == 401
    assert "Username or password is wrong." in res.text


def test_login_lock_returns_429(client):
    signup(client)
    client.post("/logout", follow_redirects=False)
    for _ in range(8):
        client.post("/login", data={"username": "ada_01", "password": "wrong password x"})
    res = client.post("/login", data={"username": "ada_01", "password": PW}, follow_redirects=False)
    assert res.status_code == 429


def test_logout_revokes_the_session(client):
    signup(client)
    token = client.cookies.get("x3_session")
    assert client.post("/logout", follow_redirects=False).status_code == 303
    assert client.get("/account", follow_redirects=False).headers["location"] == "/login"
    client.cookies.set("x3_session", token)  # replay the old token
    assert client.get("/account", follow_redirects=False).status_code == 303


def test_garbage_or_missing_cookie_is_treated_as_logged_out(client):
    client.cookies.set("x3_session", "garbage")
    assert client.get("/account", follow_redirects=False).status_code == 303
    client.cookies.clear()
    assert client.post("/logout", follow_redirects=False).status_code == 303


def test_cross_origin_post_is_refused(client):
    assert signup(client, origin="https://evil.example").status_code == 403
    assert signup(client, origin="http://testserver").status_code == 303


def test_link_start_shows_code_and_verify_links_on_match(client, monkeypatch):
    from social import routes

    signup(client)
    res = client.post("/account/link/start", data={"bigo_id": "bigo.ada"})
    assert res.status_code == 200
    code = re.search(r"X3-[0-9A-Z]{8}", res.text).group(0)

    async def found(bigo_id, marker):
        return bigo_id == "bigo.ada" and marker == code

    monkeypatch.setattr(routes, "find_marker_on_bigo_page", found)
    res = client.post("/account/link/verify")
    assert res.status_code == 200 and "Linked and verified." in res.text


def test_link_verify_without_code_or_match(client, monkeypatch):
    from social import routes

    signup(client)
    res = client.post("/account/link/verify")
    assert res.status_code == 400 and "No active code" in res.text

    client.post("/account/link/start", data={"bigo_id": "bigo.ada"})

    async def missing(bigo_id, marker):
        return False

    monkeypatch.setattr(routes, "find_marker_on_bigo_page", missing)
    res = client.post("/account/link/verify")
    assert res.status_code == 400 and "Code not found yet" in res.text


def test_link_start_refuses_an_id_linked_elsewhere(client):
    import time

    now = int(time.time())
    signup(client, username="ada_01")
    ada_id = db.connect().execute("SELECT id FROM accounts WHERE username = 'ada_01'").fetchone()[0]
    accounts.start_link_claim(ada_id, "bigo.ada", now)
    accounts.complete_link(ada_id, now)
    client.cookies.clear()
    signup(client, username="bob_01")
    res = client.post("/account/link/start", data={"bigo_id": "bigo.ada"})
    assert res.status_code == 409


def test_account_pages_need_a_session(client):
    assert client.get("/account", follow_redirects=False).status_code == 303


def test_social_routes_are_mounted_on_the_app(client):
    import main

    paths = {r.path for r in main.app.routes}
    assert {"/signup", "/login", "/logout", "/account"} <= paths
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_routes.py`
Expected: failures. The router does not exist yet, so the routes return 404.

- [ ] **Step 3: Implement the router and pages**

Create `social/routes.py` with `router = APIRouter()` and `templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))`. Implement the helpers and the route table above. Create the three templates as described. Mount the router in `main.py`: after the `templates = Jinja2Templates(...)` line, add `from social.routes import router as social_router` and `app.include_router(social_router)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_routes.py`
Expected: all pass. The count goes in the Task 8 report.

---

### Task 6: Deployment files

**Files:**
- Modify: `docker-compose.yml`, `Caddyfile`, `.gitignore`
- Create: `requirements-dev.txt`
- Test: the grep and YAML checks in Step 2. This task is configuration only.

**Interfaces:**
- Consumes: the router mounted in Task 5.
- Produces: the `web` service has its database volume and settings; the proxy rate-limits the new paths.

- [ ] **Step 1: Make the config changes**

- `docker-compose.yml`: under `web.environment`, add `SOCIAL_DB_PATH=/data/social.db`, `SECURE_COOKIES=${SECURE_COOKIES:-1}` and `CASHOUTS_ENABLED=${CASHOUTS_ENABLED:-0}`. Under `web`, add `volumes:` with `social_data:/data`. Under the top-level `volumes:`, add `social_data:`.
- `Caddyfile`: append `/signup /login /account/link/*` to the `path` line inside `@api_heavy`.
- `.gitignore`: add a line `data/`.
- `requirements-dev.txt`: one line, `pytest`.

- [ ] **Step 2: Verify the config**

Run: `grep -n "social_data" docker-compose.yml` (three lines), `grep -n "account/link" Caddyfile` (one line), `grep -n "^data/" .gitignore` (one line). If `.venv/bin/python -c "import yaml"` succeeds, run `.venv/bin/python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"`; expected no output, exit 0. Then run `.venv/bin/python -m pytest -q`; expected all pass.

---

### Task 7: Browser and HTTP check of the pages

**Files:** none changed. Scratch scripts and screenshots go in the scratchpad folder.

- [ ] **Step 1: Start the app on a scratch database**

Run: `SOCIAL_DB_PATH=<scratchpad>/live.db SECURE_COOKIES=0 SITE_DOMAIN=localhost ADMIN_SECRET=<32 hex chars> REDIS_URL=redis://127.0.0.1:1 .venv/bin/python -m uvicorn main:app --port 8765`, in the background. Record the PID.
Expected: the server logs `Uvicorn running on http://127.0.0.1:8765`.

- [ ] **Step 2: Drive the pages in headless Chromium**

With Playwright's Python API in `.venv/bin/python`, open `/signup`, submit a new account, and screenshot `/account`. Log out, open `/login`, submit a wrong password, and check the message `Username or password is wrong.`. Log in with the right password. Start a link and screenshot `/account` with the code showing. Screenshot `/signup`, `/login` and `/account`.
Expected: each step lands where the route table says.

- [ ] **Step 3: Read the screenshots against the design rules**

Check: hard corners, no shadows, no emoji, sentence case, star colours only on small marks, a visible focus ring on every control, the cursor on the headline.

- [ ] **Step 4: Check the HTTP refusals**

Run `curl` against port 8765:
- `POST /affiliate/payout` with form fields returns 503 and the detail `Cash-outs are paused while accounts are being built. Nothing was changed.`
- `POST /signup` with `Origin: https://evil.example` returns 403.

- [ ] **Step 5: Stop the server**

Stop the uvicorn process by its recorded PID, then confirm with `kill -0 <PID>` that it has exited.

---

### Task 8: Full verification and report

- [ ] **Step 1: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass. Report the count.

- [ ] **Step 2: Compile check**

Run: `.venv/bin/python -m py_compile main.py scraper.py social/*.py`
Expected: no output.

- [ ] **Step 3: Clean up scratch data**

Delete `data/test-social.db*` and the scratch database from Task 7. Keep the backup tarball.

- [ ] **Step 4: Report**

Report the test count; the Task 7 results; what the live Bigo check could not cover (no test Bigo account, so `find_marker_on_bigo_page` is unverified against bigo.tv); and the open decision.

---

## Self-Review

**Spec coverage:** accounts and sessions (Tasks 1, 3, 5); throttle (Tasks 3, 5); Origin check (Task 5); Bigo link by code (Tasks 3, 4, 5); pages (Tasks 5, 7); storage and compose (Tasks 2, 6); Caddy and gitignore (Task 6); tests (every task). Phase 0 is already done. The open decision is excluded on purpose.

**Type consistency:** `create_account`, `authenticate`, `create_session`, `session_account_id`, `delete_session`, `get_account`, `start_link_claim`, `get_link_claim`, `complete_link` and `remove_link` match between Interfaces and the tests in Tasks 3 and 5. The exceptions `UsernameTaken`, `LoginLocked`, `BigoIdTaken` and `AlreadyLinked` are used the same way everywhere.

**Proportion:** the plan is longer than the spec only by its test code, which is the requirement for TDD steps.

**Execution:** native and inline in this session (`superpowers:executing-plans`). No subagent reviewer, because this session does not spawn agents unless asked. The self-review above is the review.
