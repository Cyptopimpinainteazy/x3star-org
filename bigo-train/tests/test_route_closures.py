"""Closes the routes that stayed open after the rider lock, one closure per test.

Written before the fixes: on the code as it stood, the closure tests fail.
The route table at the bottom must list every unsafe route. A new route fails the
inventory test until someone decides how it is guarded.
"""
import asyncio
import hashlib
import hmac
import json
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

fakeredis_aioredis = pytest.importorskip("fakeredis.aioredis")

PLACEHOLDER = "change_me_admin"
REAL_KEY = "a-real-admin-key-0123456789"
WRONG_KEY = "not-the-admin-key-0123456789"

# Values a rider keeps private. None may appear in a public page or public JSON.
PRIVATE_VALUES = ["5550123", "77.25", "88.8", "scout-private-handle"]

RIDER = {
    "bigo_id": "rider1",
    "platform": "bigo",
    "nickname": "Rider One",
    "avatar": "https://example.test/rider1.png",
    "is_live": True,
    "points": 40,
    "vip_until": 0,
    "ripple_count": 2,
    "streak": 3,
    "top8": [],
    "linked_apps": {},
    "open_to_agency": False,
    # Private: contact details, money, and the chat the rider is reached on.
    "tg_chat_id": "5550123",
    "affiliate_balance": 77.25,
    "affiliate_total_earned": 88.8,
    "agency_contact": "scout-private-handle",
}


async def seed_rider(fake):
    await fake.set("user:bigo:rider1", json.dumps(RIDER))
    await fake.zadd("train:queue:bigo", {"rider1": 40})
    await fake.zadd("affiliate:top_earners", {"rider1": 88.8})


@pytest.fixture()
def fake_redis(db_path, monkeypatch):
    import main

    fake = fakeredis_aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(main, "r", fake)
    return fake


@pytest.fixture()
def app_client(fake_redis):
    import main

    return TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture()
def seeded(fake_redis, app_client):
    asyncio.run(seed_rider(fake_redis))
    return app_client


# ---- admin routes ------------------------------------------------------------------------

# Every admin POST route, with the form fields it needs so validation cannot answer first.
ADMIN_ROUTES = [
    ("/admin/scout-pass/create", {"agency_name": "Agency", "days": "30"}),
    ("/admin/bounty/configure", {"prize_text": "$1", "reset_scores": "0"}),
    ("/admin/tournament/configure", {"title": "Final", "live_note": "", "active": "1"}),
    ("/admin/tournament/drop-code", {"code": "CROWN", "hours": "24", "max_uses": "5"}),
    ("/admin/voucher/create", {"code": "CROWN", "hours": "24", "max_uses": "5"}),
    ("/admin/banner", {"title": "t", "subtitle": "s", "link_url": "https://example.test/", "active": "1"}),
    ("/admin/family-wars/reset", {}),
    ("/admin/broadcast", {"text": "Fixture broadcast"}),
]


@pytest.mark.parametrize("path,data", ADMIN_ROUTES)
def test_admin_routes_refuse_a_wrong_key(app_client, monkeypatch, path, data):
    import main

    monkeypatch.setattr(main, "ADMIN_SECRET", REAL_KEY)
    response = app_client.post(path, data={**data, "secret": WRONG_KEY})
    assert response.status_code == 403


@pytest.mark.parametrize("path,data", ADMIN_ROUTES)
def test_admin_routes_refuse_the_placeholder_when_it_is_the_configured_key(app_client, monkeypatch, path, data):
    import main

    monkeypatch.setattr(main, "ADMIN_SECRET", PLACEHOLDER)
    response = app_client.post(path, data={**data, "secret": PLACEHOLDER})
    assert response.status_code == 403


@pytest.mark.parametrize("path,data", ADMIN_ROUTES)
def test_admin_routes_refuse_a_short_configured_key(app_client, monkeypatch, path, data):
    import main

    monkeypatch.setattr(main, "ADMIN_SECRET", "short-key")
    response = app_client.post(path, data={**data, "secret": "short-key"})
    assert response.status_code == 403


@pytest.mark.parametrize("path,data", ADMIN_ROUTES)
def test_admin_routes_accept_the_real_key(app_client, monkeypatch, path, data):
    import main

    monkeypatch.setattr(main, "ADMIN_SECRET", REAL_KEY)
    response = app_client.post(path, data={**data, "secret": REAL_KEY})
    assert response.status_code == 200


def test_admin_page_lists_every_admin_control(app_client, monkeypatch):
    import main

    monkeypatch.setattr(main, "ADMIN_SECRET", REAL_KEY)
    response = app_client.get("/admin/stats", params={"key": REAL_KEY})
    assert response.status_code == 200
    for endpoint in ("/admin/broadcast", "/admin/voucher/create", "/admin/tournament/drop-code",
                     "/admin/tournament/configure", "/admin/bounty/configure", "/admin/banner",
                     "/admin/scout-pass/create", "/admin/family-wars/reset"):
        assert endpoint in response.text
    # The admin page also shows the official social media page readiness.
    assert "SITE_X_URL" in response.text and 'href="/social"' in response.text


@pytest.mark.parametrize("path,data", [
    ("/affiliate/convert-vip", {"bigo_id": "rider1"}),
    ("/affiliate/payout", {"bigo_id": "rider1", "method": "usdt", "destination": "x"}),
])
def test_cashouts_still_need_an_owner_when_they_are_reopened(app_client, monkeypatch, path, data):
    import main

    monkeypatch.setattr(main, "CASHOUTS_ENABLED", True)
    assert app_client.post(path, data=data).status_code == 401


# ---- image generators that made branded claims from free text --------------------------

@pytest.mark.parametrize("path", ["/receipt/rider1.png", "/pk/flyer.png?host1=rider1&host2=rider2"])
def test_image_generators_that_printed_free_text_are_gone(seeded, path):
    assert seeded.get(path).status_code == 404


# ---- public reads show public fields only ----------------------------------------------

def test_raid_target_shows_public_fields_only(seeded):
    response = seeded.get("/api/raid/status")
    assert response.status_code == 200
    target = response.json()["target"]
    assert target["nickname"] == "Rider One"
    assert set(target) <= {"bigo_id", "platform", "nickname", "avatar", "is_live"}
    for private in PRIVATE_VALUES:
        assert private not in response.text


def test_affiliate_page_names_partners_without_their_earnings(seeded):
    response = seeded.get("/affiliate")
    assert response.status_code == 200
    assert "Rider One" in response.text
    assert "88.8" not in response.text


@pytest.mark.parametrize("path", ["/u/rider1", "/u/bigo/rider1"])
def test_public_rider_card_shows_no_private_values(seeded, path):
    response = seeded.get(path)
    assert response.status_code == 200
    assert "Rider One" in response.text
    for private in PRIVATE_VALUES:
        assert private not in response.text


def test_city_feed_shows_no_private_values(seeded):
    response = seeded.get("/api/city/data")
    assert response.status_code == 200
    assert "rider1" in response.text
    for private in PRIVATE_VALUES:
        assert private not in response.text


def test_obs_widget_shows_no_private_values(seeded):
    response = seeded.get("/widget/rider1")
    assert response.status_code == 200
    assert "Rider One" in response.text
    for private in PRIVATE_VALUES:
        assert private not in response.text


# ---- payment webhooks fail closed --------------------------------------------------------

def test_payment_webhooks_refuse_a_forged_signature_when_no_secret_is_set(app_client, monkeypatch):
    import main

    monkeypatch.setattr(main, "NOWPAYMENTS_IPN_SECRET", "")
    monkeypatch.setattr(main, "STRIPE_WEBHOOK_SECRET", "")
    body = json.dumps({"payment_status": "finished", "order_id": "vip24_rider1_1700000000"}).encode()
    # What a caller would compute with an empty key. It must still be refused.
    forged = hmac.new(b"", body, hashlib.sha512).hexdigest()
    crypto = app_client.post("/webhook/crypto", content=body, headers={"x-nowpayments-sig": forged})
    card = app_client.post("/webhook/stripe", content=body, headers={"stripe-signature": forged})
    assert crypto.status_code == 503
    assert card.status_code == 503


# ---- inventory: every unsafe route is reviewed --------------------------------------------

OWNER = "owner"      # a logged-in account that linked this Bigo ID (anonymous 401, other ID 403)
ACCOUNT = "account"  # any logged-in account (anonymous 401, or a redirect to /login)
ADMIN = "admin"      # the admin key, checked with admin_authorized
SIGNED = "signed"    # the payment provider's signature, checked before anything is credited
PUBLIC = "public"    # anyone may call; the note says why

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

UNSAFE_ROUTES = {
    ("POST", "/pk/match/{host1}-vs-{host2}/vote"): PUBLIC,  # anonymous votes count; only the bonus needs the owner
    ("POST", "/u/{bigo_id}/customize"): OWNER,
    ("POST", "/u/{platform}/{user_id}/links"): OWNER,
    ("POST", "/u/{bigo_id}/scout-toggle"): OWNER,
    ("POST", "/admin/scout-pass/create"): ADMIN,
    ("POST", "/admin/bounty/configure"): ADMIN,
    ("POST", "/agency/claim-bonus"): OWNER,
    ("POST", "/affiliate/convert-vip"): OWNER,  # also paused by CASHOUTS_ENABLED
    ("POST", "/affiliate/payout"): OWNER,  # also paused by CASHOUTS_ENABLED
    ("POST", "/admin/tournament/configure"): ADMIN,
    ("POST", "/admin/tournament/drop-code"): ADMIN,
    ("POST", "/checkout/crypto"): OWNER,
    ("POST", "/webhook/crypto"): SIGNED,
    ("POST", "/checkout/stripe"): OWNER,
    ("POST", "/webhook/stripe"): SIGNED,
    ("POST", "/voucher/redeem"): OWNER,
    ("POST", "/admin/voucher/create"): ADMIN,
    ("POST", "/admin/banner"): ADMIN,
    ("POST", "/admin/family-wars/reset"): ADMIN,
    ("POST", "/admin/broadcast"): ADMIN,
    ("POST", "/join"): OWNER,
    ("POST", "/join/all"): OWNER,
    ("POST", "/follow/start"): OWNER,
    ("POST", "/follow/verify"): OWNER,
    ("POST", "/boost/vip"): OWNER,
    ("POST", "/daily/signin"): OWNER,
    ("POST", "/daily/quest/claim"): OWNER,
    ("POST", "/spin/daily"): OWNER,
    ("POST", "/raid/join-drop"): OWNER,
    ("POST", "/bulletin/verify"): OWNER,
    ("POST", "/signup"): PUBLIC,  # creates an account; Origin-checked
    ("POST", "/login"): PUBLIC,  # signs in; throttled per username
    ("POST", "/logout"): PUBLIC,  # ends the caller's own session
    ("POST", "/account/link/start"): ACCOUNT,
    ("POST", "/account/link/verify"): ACCOUNT,
    ("POST", "/account/link/remove"): ACCOUNT,
    ("POST", "/account/profile"): ACCOUNT,
    ("POST", "/account/connectors/bluesky"): ACCOUNT,
    ("POST", "/account/connectors/bluesky/disconnect"): ACCOUNT,
    ("POST", "/api/connectors/bluesky/conversations/{convo_id}/messages"): ACCOUNT,
    ("POST", "/api/connectors/bluesky/posts"): ACCOUNT,
    ("POST", "/api/connectors/bluesky/conversations/{convo_id}/read"): ACCOUNT,
    ("POST", "/api/workspace/sources"): ACCOUNT,
    ("POST", "/api/workspace/sources/{source_id}/remove"): ACCOUNT,
    ("POST", "/api/inbox/threads"): ACCOUNT,
    ("POST", "/api/inbox/threads/{thread_id}/messages"): ACCOUNT,
    ("POST", "/api/inbox/threads/{thread_id}/read"): ACCOUNT,
    ("POST", "/api/inbox/block"): ACCOUNT,
    ("POST", "/api/inbox/unblock"): ACCOUNT,
}


def served_api_routes(app):
    """Every API route the app serves, including the routes of included routers."""
    for item in app.routes:
        if isinstance(item, APIRoute):
            yield item
        elif hasattr(item, "original_router"):  # FastAPI wraps each include_router() call
            yield from (r for r in item.original_router.routes if isinstance(r, APIRoute))


def test_every_unsafe_route_has_a_reviewed_guard():
    import main

    found = {
        (method, route.path)
        for route in served_api_routes(main.app)
        for method in route.methods
        if method in UNSAFE
    }
    assert len(found) > 40
    assert sorted(found - set(UNSAFE_ROUTES)) == []  # routes nobody has reviewed
    assert sorted(set(UNSAFE_ROUTES) - found) == []  # rows for routes that no longer exist


@pytest.mark.parametrize("method,path", [key for key, kind in UNSAFE_ROUTES.items() if kind == ACCOUNT])
def test_account_routes_refuse_anonymous_callers(app_client, method, path):
    url = re.sub(r"\{[^}]+\}", "1", path)
    response = app_client.request(method, url, follow_redirects=False)
    assert response.status_code in (401, 303)
