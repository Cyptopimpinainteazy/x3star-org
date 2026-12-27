"""Who may act for a Bigo ID.

Every route that changes a rider's points, card, purchases or cash-outs uses these.
An anonymous request gets 401. A logged-in account gets 403 unless it linked exactly
this ID on the Bigo platform. The ID is compared exactly, because the train keeps its
records under the exact string, so a case variant could reach someone else's record.
"""
from fastapi import HTTPException, Request

from social.routes import current_account, require_same_origin

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

LOGIN_REQUIRED = "Log in to continue."
LINK_REQUIRED = "Link your Bigo ID on your Account page first."
NOT_LINKED = "That ID is not linked to your account."
BIGO_ONLY = "Only your linked Bigo ID can be used right now."


def require_account(request: Request) -> dict:
    """Dependency: 401 unless a session cookie names an account. Refuses cross-site posts."""
    if request.method.upper() in UNSAFE_METHODS:
        require_same_origin(request)
    account = current_account(request)
    if account is None:
        raise HTTPException(status_code=401, detail=LOGIN_REQUIRED)
    return account


def require_linked_owner(account: dict, bigo_id: str, platform: str = "bigo") -> None:
    """403 unless this account linked exactly this ID. Other platforms cannot be linked yet."""
    if platform != "bigo":
        raise HTTPException(status_code=403, detail=BIGO_ONLY)
    linked = account.get("bigo_id")
    if not linked:
        raise HTTPException(status_code=403, detail=LINK_REQUIRED)
    if (bigo_id or "").strip() != linked:
        raise HTTPException(status_code=403, detail=NOT_LINKED)


def viewer_state(account: dict | None, rider_id: str, platform: str = "bigo") -> str:
    """What a page should offer this viewer: 'anonymous', 'unlinked', 'owner' or 'other'."""
    if account is None:
        return "anonymous"
    linked = account.get("bigo_id")
    if not linked:
        return "unlinked"
    if platform == "bigo" and (rider_id or "").strip() == linked:
        return "owner"
    return "other"


def linked_bigo_id(request: Request) -> str:
    """The Bigo ID this request's account linked, or an empty string."""
    account = current_account(request)
    return (account or {}).get("bigo_id") or ""
