"""Routes that act for a Bigo ID need a logged-in account that linked that exact ID.

Anonymous -> 401. Logged in without a matching link -> 403. The guard runs before any
Redis read, so the refusal tests need no live Redis. The "linked owner gets past the
guard" tests use a client that returns 500 instead of raising, because Redis is closed
in tests: a 500 there proves the request reached the handler.
"""
import asyncio
import json
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from social import accounts
from social.guard import require_linked_owner
from social.routes import SESSION_COOKIE

# "{id}" is replaced with the ID under test. Each row is one route that acts for a rider.
GATED_POSTS = [
    ("/join", {"bigo_id": "{id}", "platform": "bigo"}),
    ("/join/all", {"accounts_json": '{"bigo": "{id}"}'}),
    ("/follow/start", {"follower_id": "{id}", "target_id": "rider2", "platform": "bigo"}),
    ("/follow/verify", {"follower_id": "{id}", "target_id": "rider2", "platform": "bigo"}),
    ("/boost/vip", {"bigo_id": "{id}", "platform": "bigo"}),
    ("/daily/signin", {"bigo_id": "{id}"}),
    ("/daily/quest/claim", {"bigo_id": "{id}", "quest_key": "follow_3"}),
    ("/spin/daily", {"bigo_id": "{id}"}),
    ("/raid/join-drop", {"bigo_id": "{id}"}),
    ("/bulletin/verify", {"bigo_id": "{id}"}),
    ("/u/{id}/customize", {"bio_headline": "hi", "top8_ids": ""}),
    ("/u/bigo/{id}/links", {"linked_apps_json": "{}"}),
    ("/u/{id}/scout-toggle", {"open_to_agency": "1", "contact_handle": ""}),
    ("/agency/claim-bonus", {"bigo_id": "{id}", "target_app": "poppo", "new_app_id": "x1"}),
    ("/checkout/crypto", {"bigo_id": "{id}", "tier": "vip24"}),
    ("/checkout/stripe", {"bigo_id": "{id}", "tier": "vip24"}),
    ("/voucher/redeem", {"bigo_id": "{id}", "code": "NOPE"}),
]


def fill(text: str, rider_id: str) -> str:
    return text.replace("{id}", rider_id)


def sign_in(client, username: str, linked_id: str | None = None) -> int:
    """Creates an account through the real code, links it if asked, and sets its session cookie."""
    now = int(time.time())
    account_id = accounts.create_account(username, "correct horse battery", now)
    if linked_id is not None:
        claim = accounts.start_link_claim(account_id, linked_id, now)
        assert accounts.complete_link(account_id, linked_id, claim["code"], now) is True
    client.cookies.set(SESSION_COOKIE, accounts.create_session(account_id, now))
    return account_id


@pytest.fixture()
def open_client(db_path):
    import main

    return TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture()
def fake_scrapers(monkeypatch):
    import main

    async def no_profile(*args, **kwargs):
        return {"exists": False}

    async def no_post(*args, **kwargs):
        return False

    monkeypatch.setattr(main, "fetch_bigo_profile", no_profile)
    monkeypatch.setattr(main, "verify_bigo_bulletin_post", no_post)


class FakeRedis:
    def __init__(self, data: dict):
        self.data = data

    async def get(self, key):
        return self.data.get(key)


# ---- anonymous and unlinked refusals -------------------------------------------------

@pytest.mark.parametrize("path,data", GATED_POSTS)
def test_anonymous_is_refused_with_401(client, path, data):
    response = client.post(fill(path, "rider1"), data={k: fill(v, "rider1") for k, v in data.items()})
    assert response.status_code == 401


@pytest.mark.parametrize("path,data", GATED_POSTS)
def test_logged_in_without_a_link_is_refused_with_403(client, path, data):
    sign_in(client, "norlink")
    response = client.post(fill(path, "rider1"), data={k: fill(v, "rider1") for k, v in data.items()})
    assert response.status_code == 403
    assert "Link your Bigo ID" in response.json()["detail"]


@pytest.mark.parametrize("path,data", GATED_POSTS)
def test_linked_account_cannot_act_for_another_id(client, path, data):
    sign_in(client, "rider_one", linked_id="rider1")
    response = client.post(fill(path, "someone"), data={k: fill(v, "someone") for k, v in data.items()})
    assert response.status_code == 403


# ---- the linked owner gets past the guard -------------------------------------------

@pytest.mark.parametrize("path,data", GATED_POSTS)
def test_linked_owner_reaches_the_handler(open_client, fake_scrapers, path, data):
    sign_in(open_client, "rider_one", linked_id="rider1")
    response = open_client.post(fill(path, "rider1"), data={k: fill(v, "rider1") for k, v in data.items()})
    assert response.status_code not in (401, 403)


def test_cross_site_post_is_refused_even_with_a_valid_owner_session(client):
    sign_in(client, "rider_one", linked_id="rider1")
    response = client.post(
        "/u/rider1/scout-toggle",
        data={"open_to_agency": "1"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Cross-site form posts are refused."


# ---- read routes ---------------------------------------------------------------------

def test_public_affiliate_balance_by_id_is_gone(client):
    assert client.get("/api/affiliate/rider1").status_code == 404


def test_affiliate_me_needs_a_linked_account(client):
    assert client.get("/api/affiliate/me").status_code == 401
    sign_in(client, "norlink")
    assert client.get("/api/affiliate/me").status_code == 403


def test_affiliate_me_reaches_the_handler_for_a_linked_owner(open_client):
    sign_in(open_client, "rider_one", linked_id="rider1")
    assert open_client.get("/api/affiliate/me").status_code not in (401, 403)


def test_daily_status_needs_the_owner(client):
    assert client.get("/api/daily/status/rider1").status_code == 401
    sign_in(client, "rider_one", linked_id="rider1")
    assert client.get("/api/daily/status/someone").status_code == 403


def test_api_me_reports_anonymous(client):
    response = client.get("/api/me")
    assert response.status_code == 200
    assert response.json() == {"logged_in": False, "username": None, "bigo_id": None}


def test_api_me_reports_the_linked_id(client):
    sign_in(client, "rider_one", linked_id="rider1")
    assert client.get("/api/me").json() == {"logged_in": True, "username": "rider_one", "bigo_id": "rider1"}


def test_api_me_reports_an_unlinked_account(client):
    sign_in(client, "norlink")
    assert client.get("/api/me").json() == {"logged_in": True, "username": "norlink", "bigo_id": None}


# ---- PK vote: tally stays open, the bonus needs the voter's login --------------------

def test_pk_vote_without_a_voter_is_still_counted(open_client):
    response = open_client.post("/pk/match/a-vs-b/vote", data={"side": "v1"})
    assert response.status_code not in (401, 403)


def test_pk_vote_with_a_voter_needs_that_voters_login(client):
    form = {"side": "v1", "voter_id": "someone"}
    assert client.post("/pk/match/a-vs-b/vote", data=form).status_code == 401
    sign_in(client, "rider_one", linked_id="rider1")
    assert client.post("/pk/match/a-vs-b/vote", data=form).status_code == 403


# ---- cash-outs: paused first, then gated -----------------------------------------------

@pytest.mark.parametrize("path", ["/affiliate/convert-vip", "/affiliate/payout"])
def test_cashouts_stay_paused_while_disabled(client, path):
    response = client.post(path, data={"bigo_id": "rider1", "method": "x", "destination": "y"})
    assert response.status_code == 503


@pytest.mark.parametrize("path", ["/affiliate/convert-vip", "/affiliate/payout"])
def test_cashouts_are_gated_once_enabled(client, monkeypatch, path):
    import main

    monkeypatch.setattr(main, "CASHOUTS_ENABLED", True)
    form = {"bigo_id": "rider1", "method": "x", "destination": "y"}
    assert client.post(path, data=form).status_code == 401
    sign_in(client, "norlink")
    assert client.post(path, data=form).status_code == 403


# ---- the guard and the Bigo-only lookup ------------------------------------------------

def test_guard_needs_the_exact_id_on_the_bigo_platform():
    owner = {"bigo_id": "Rider1"}
    require_linked_owner(owner, " Rider1 ")  # surrounding spaces are not part of the ID
    with pytest.raises(HTTPException) as case_variant:
        require_linked_owner(owner, "rider1")
    assert case_variant.value.status_code == 403
    with pytest.raises(HTTPException) as other_platform:
        require_linked_owner(owner, "Rider1", platform="poppo")
    assert other_platform.value.status_code == 403
    with pytest.raises(HTTPException) as unlinked:
        require_linked_owner({"bigo_id": None}, "Rider1")
    assert unlinked.value.status_code == 403


def test_bigo_only_lookup_never_reads_another_platform(monkeypatch):
    import main

    other = json.dumps({"bigo_id": "12345", "platform": "poppo"})
    monkeypatch.setattr(main, "r", FakeRedis({"user:poppo:12345": other}))
    assert asyncio.run(main.load_bigo_user("12345")) is None
