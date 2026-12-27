"""Cash-outs stay paused, and admin secrets fail closed."""
import main


def test_affiliate_payout_is_paused_and_never_reaches_redis(client):
    # A 503 (not a 500 from the unreachable Redis) proves the route returned before touching state.
    res = client.post(
        "/affiliate/payout",
        data={"bigo_id": "123", "method": "USDT (TRC20)", "destination": "attacker-wallet"},
    )
    assert res.status_code == 503
    assert "paused" in res.json()["detail"].lower()


def test_convert_to_vip_is_paused_and_never_reaches_redis(client):
    res = client.post("/affiliate/convert-vip", data={"bigo_id": "123"})
    assert res.status_code == 503
    assert "paused" in res.json()["detail"].lower()


def test_admin_secret_fails_closed_for_empty_placeholder_and_short_values(monkeypatch):
    for configured in ("", "change_me_admin", "short"):
        monkeypatch.setattr(main, "ADMIN_SECRET", configured)
        assert main.admin_authorized("") is False
        assert main.admin_authorized(configured) is False


def test_admin_secret_accepts_only_the_exact_configured_value(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_SECRET", "a-real-secret-of-sufficient-length")
    assert main.admin_authorized("a-real-secret-of-sufficient-length") is True
    assert main.admin_authorized("a-real-secret-of-sufficient-lengt") is False
    assert main.admin_authorized("") is False


def test_admin_routes_refuse_an_empty_configured_secret(client, monkeypatch):
    monkeypatch.setattr(main, "ADMIN_SECRET", "")
    # A non-empty guess: FastAPI already rejects an empty form value with a 422.
    banner = client.post(
        "/admin/banner",
        data={"secret": "guess", "title": "t", "subtitle": "s", "link_url": "https://example.test"},
    )
    assert banner.status_code == 403
    stats = client.get("/admin/stats", params={"key": ""})
    assert stats.status_code == 403


def test_admin_routes_refuse_a_wrong_secret(client):
    res = client.post("/admin/family-wars/reset", data={"secret": "wrong-secret"})
    assert res.status_code == 403
