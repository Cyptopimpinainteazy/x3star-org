"""Account pages: sign up, log in, log out, and linking a Bigo ID by a public code.

Forms post here. Success redirects with 303. Refusals render the page again with
the status code and a message in role="alert". Nothing echoes a password.
"""
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from scraper import find_marker_on_bigo_page
from social import accounts
from social.security import (
    normalize_username,
    validate_bigo_id,
    validate_password,
    validate_username,
)

router = APIRouter()
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)

SESSION_COOKIE = "x3_session"
SECURE_COOKIES: bool = os.getenv("SECURE_COOKIES", "1") == "1"
NOTICES = {"linked": "Linked and verified.", "removed": "Link removed."}

MSG_MISMATCH = "Passwords do not match."
MSG_TAKEN_NAME = "That username is taken."
MSG_WRONG = "Username or password is wrong."
MSG_LOCKED = "Too many attempts. Try again in a few minutes."
MSG_NO_CODE = "No active code. Start again."
MSG_NOT_FOUND = "Code not found yet. Make sure the post is public and contains the code exactly."
MSG_TAKEN_ID = "That Bigo ID is already linked to another account."
MSG_ALREADY_LINKED = "Remove the current link first."


def _now() -> int:
    return int(time.time())


def current_account(request: Request) -> dict | None:
    account_id = accounts.session_account_id(request.cookies.get(SESSION_COOKIE), _now())
    return None if account_id is None else accounts.get_account(account_id)


def require_same_origin(request: Request) -> None:
    """Refuse a form post whose Origin names another site. A missing Origin is allowed."""
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host", ""):
        raise HTTPException(status_code=403, detail="Cross-site form posts are refused.")


def _set_session(response: RedirectResponse, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=accounts.SESSION_SECONDS,
        httponly=True,
        samesite="lax",
        secure=SECURE_COOKIES,
        path="/",
    )


def _utc_date(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")


def safe_return(value: str) -> str:
    """Allow only local workspace destinations; never accept a redirect origin."""
    if len(value) > 1000 or any(ord(c) < 32 for c in value) or "\\" in value:
        return "/account"
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "/account"
    if not value.startswith("/workspace") or parsed.scheme or parsed.netloc or parsed.path != "/workspace":
        return "/account"
    return value


def _auth_page(request: Request, name: str, username: str, error: str | None, status: int, return_to: str = ""):
    target = safe_return(return_to or request.query_params.get("next", ""))
    return templates.TemplateResponse(
        request, name, {"username": username, "error": error, "return_to": target if target != "/account" else ""}, status_code=status
    )


def _account_page(
    request: Request,
    account: dict,
    status: int = 200,
    error: str | None = None,
    notice: str | None = None,
    bigo_id_value: str | None = None,
):
    claim = accounts.get_link_claim(account["id"], _now())
    verified_at = account.get("bigo_verified_at")
    if bigo_id_value is None:
        bigo_id_value = claim["bigo_id"] if claim else ""
    context = {
        "account": {**account, "verified_text": _utc_date(verified_at) if verified_at else None},
        "claim": claim,
        "bigo_id_value": bigo_id_value,
        "error": error,
        "notice": notice,
    }
    return templates.TemplateResponse(request, "account.html", context, status_code=status)


@router.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return _auth_page(request, "signup.html", "", None, 200)


@router.post("/signup")
def signup(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    return_to: str = Form(""),
):
    require_same_origin(request)
    name = normalize_username(username)
    shown = username.strip()[:64]
    # Checked before any hashing, so an oversized password never reaches scrypt.
    error = validate_username(name) or validate_password(password)
    if error is None and password != password_confirm:
        error = MSG_MISMATCH
    if error is not None:
        return _auth_page(request, "signup.html", shown, error, 400, return_to)
    try:
        account_id = accounts.create_account(name, password, _now())
    except accounts.UsernameTaken:
        return _auth_page(request, "signup.html", shown, MSG_TAKEN_NAME, 400, return_to)
    response = RedirectResponse(safe_return(return_to), status_code=303)
    _set_session(response, accounts.create_session(account_id, _now()))
    return response


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return _auth_page(request, "login.html", "", None, 200)


@router.post("/login")
def login(request: Request, username: str = Form(""), password: str = Form(""), return_to: str = Form("")):
    require_same_origin(request)
    now = _now()
    shown = username.strip()[:64]
    try:
        account_id = accounts.authenticate(username, password, now)
    except accounts.LoginLocked:
        return _auth_page(request, "login.html", shown, MSG_LOCKED, 429, return_to)
    if account_id is None:
        return _auth_page(request, "login.html", shown, MSG_WRONG, 401, return_to)
    response = RedirectResponse(safe_return(return_to), status_code=303)
    _set_session(response, accounts.create_session(account_id, now))
    return response


@router.post("/logout")
def logout(request: Request):
    require_same_origin(request)
    accounts.delete_session(request.cookies.get(SESSION_COOKIE))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/api/me")
def api_me(request: Request):
    """Who the browser is signed in as. Anonymous is an answer, not an error."""
    account = current_account(request)
    if account is None:
        return {"logged_in": False, "username": None, "bigo_id": None}
    return {"logged_in": True, "username": account["username"], "bigo_id": account.get("bigo_id")}


@router.get("/account", response_class=HTMLResponse)
def account_page(request: Request, notice: str | None = None):
    account = current_account(request)
    if account is None:
        return RedirectResponse("/login", status_code=303)
    return _account_page(request, account, notice=NOTICES.get(notice or ""))


@router.post("/account/link/start")
def link_start(request: Request, bigo_id: str = Form("")):
    require_same_origin(request)
    account = current_account(request)
    if account is None:
        return RedirectResponse("/login", status_code=303)
    typed = bigo_id.strip()[:64]
    error = validate_bigo_id(typed)
    if error is not None:
        return _account_page(request, account, 400, error=error, bigo_id_value=typed)
    try:
        accounts.start_link_claim(account["id"], typed, _now())
    except accounts.AlreadyLinked:
        return _account_page(request, account, 409, error=MSG_ALREADY_LINKED, bigo_id_value=typed)
    except accounts.BigoIdTaken:
        return _account_page(request, account, 409, error=MSG_TAKEN_ID, bigo_id_value=typed)
    return RedirectResponse("/account", status_code=303)


@router.post("/account/link/verify")
async def link_verify(request: Request):
    require_same_origin(request)
    account = current_account(request)
    if account is None:
        return RedirectResponse("/login", status_code=303)
    claim = accounts.get_link_claim(account["id"], _now())
    if claim is None:
        return _account_page(request, account, 400, error=MSG_NO_CODE)
    found = await find_marker_on_bigo_page(claim["bigo_id"], claim["code"])
    if not found:
        return _account_page(request, account, 400, error=MSG_NOT_FOUND)
    # Re-checks the same ID and code inside one transaction, so a claim replaced or
    # expired during the scrape cannot link.
    try:
        linked = accounts.complete_link(account["id"], claim["bigo_id"], claim["code"], _now())
    except accounts.AlreadyLinked:
        return _account_page(request, account, 409, error=MSG_ALREADY_LINKED)
    except accounts.BigoIdTaken:
        return _account_page(request, account, 409, error=MSG_TAKEN_ID)
    if not linked:
        return _account_page(request, account, 400, error=MSG_NO_CODE)
    return RedirectResponse("/account?notice=linked", status_code=303)


@router.post("/account/link/remove")
def link_remove(request: Request):
    require_same_origin(request)
    account = current_account(request)
    if account is None:
        return RedirectResponse("/login", status_code=303)
    accounts.remove_link(account["id"])
    return RedirectResponse("/account?notice=removed", status_code=303)
