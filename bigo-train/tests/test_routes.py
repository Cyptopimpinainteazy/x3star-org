"""Account routes: signup, login, logout, the account page and the Bigo link.

Success paths redirect with 303 (post/redirect/get). Refusals render the page again
with the status code and a message in role="alert".
"""
import re
import time

from social import accounts, db

PW = "correct horse battery"
CODE_RE = re.compile(r"X3-[0-9A-Z]{8}")


def now():
    return int(time.time())


def signup(client, username="ada_01", password=PW, origin=None):
    headers = {"Origin": origin} if origin else {}
    return client.post(
        "/signup",
        data={"username": username, "password": password, "password_confirm": password},
        headers=headers,
        follow_redirects=False,
    )


def account_id(username):
    conn = db.connect()
    try:
        return conn.execute("SELECT id FROM accounts WHERE username = ?", (username,)).fetchone()["id"]
    finally:
        conn.close()


def link_directly(account, bigo_id):
    """Link an ID through the store, without the scraper."""
    claim = accounts.start_link_claim(account, bigo_id, now())
    assert accounts.complete_link(account, bigo_id, claim["code"], now())


def test_signup_sets_cookie_and_redirects_to_account(client):
    res = signup(client)
    assert res.status_code == 303 and res.headers["location"] == "/account"
    cookie = res.headers["set-cookie"].lower()
    assert "x3_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/account", follow_redirects=False).status_code == 200


def test_session_cookie_is_secure_when_configured(client, monkeypatch):
    from social import routes

    monkeypatch.setattr(routes, "SECURE_COOKIES", True)
    assert "secure" in signup(client).headers["set-cookie"].lower()


def test_bad_signup_inputs_are_refused(client):
    assert signup(client, username="ab").status_code == 400
    assert signup(client, username="\uff41da_01").status_code == 400  # lookalike Unicode
    assert signup(client, password="x" * 9).status_code == 400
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


def test_a_refused_signup_never_echoes_the_password(client):
    leak = "not-echoed-password-123"
    res = signup(client, username="ab", password=leak)
    assert res.status_code == 400
    assert leak not in res.text


def test_duplicate_username_is_refused(client):
    signup(client)
    client.cookies.clear()
    assert signup(client, username="Ada_01").status_code == 400


def test_login_with_the_right_password_redirects_to_account(client):
    signup(client)
    client.post("/logout", follow_redirects=False)
    res = client.post("/login", data={"username": "ada_01", "password": PW}, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/account"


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
    assert "Too many attempts." in res.text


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
    evil = {"Origin": "https://evil.example"}
    login = client.post("/login", data={"username": "ada_01", "password": PW}, headers=evil)
    assert login.status_code == 403
    assert client.post("/logout", headers=evil, follow_redirects=False).status_code == 403
    link = client.post(
        "/account/link/start", data={"bigo_id": "bigo.ada"}, headers=evil, follow_redirects=False
    )
    assert link.status_code == 403


def test_form_fields_have_labels_and_errors_are_announced(client):
    page = client.get("/signup").text
    for field in ("username", "password", "password_confirm"):
        assert f'for="{field}"' in page
    assert 'role="alert"' in signup(client, username="ab").text


def test_link_start_shows_code_and_verify_links_on_match(client, monkeypatch):
    from social import routes

    signup(client)
    res = client.post("/account/link/start", data={"bigo_id": "bigo.ada"}, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/account"
    code = CODE_RE.search(client.get("/account", follow_redirects=False).text).group(0)

    async def found(bigo_id, marker):
        return bigo_id == "bigo.ada" and marker == code

    monkeypatch.setattr(routes, "find_marker_on_bigo_page", found)
    res = client.post("/account/link/verify", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/account?notice=linked"
    page = client.get(res.headers["location"], follow_redirects=False).text
    assert "Linked and verified." in page
    assert "tag-a" in page


def test_link_verify_without_code_or_match(client, monkeypatch):
    from social import routes

    signup(client)
    res = client.post("/account/link/verify", follow_redirects=False)
    assert res.status_code == 400 and "No active code" in res.text

    client.post("/account/link/start", data={"bigo_id": "bigo.ada"}, follow_redirects=False)

    async def missing(bigo_id, marker):
        return False

    monkeypatch.setattr(routes, "find_marker_on_bigo_page", missing)
    res = client.post("/account/link/verify", follow_redirects=False)
    assert res.status_code == 400 and "Code not found yet" in res.text
    assert accounts.get_account(account_id("ada_01"))["bigo_id"] is None


def test_a_claim_replaced_during_the_check_is_not_linked(client, monkeypatch):
    from social import routes

    signup(client)
    client.post("/account/link/start", data={"bigo_id": "bigo.ada"}, follow_redirects=False)
    old_code = CODE_RE.search(client.get("/account", follow_redirects=False).text).group(0)
    ada = account_id("ada_01")

    async def swap_then_find(bigo_id, marker):
        accounts.start_link_claim(ada, bigo_id, now())  # a new code replaces the old one
        return marker == old_code

    monkeypatch.setattr(routes, "find_marker_on_bigo_page", swap_then_find)
    res = client.post("/account/link/verify", follow_redirects=False)
    assert res.status_code == 400 and "No active code" in res.text
    assert accounts.get_account(ada)["bigo_id"] is None


def test_link_start_refuses_an_id_linked_elsewhere(client):
    signup(client, username="ada_01")
    link_directly(account_id("ada_01"), "bigo.ada")
    client.cookies.clear()
    signup(client, username="bob_01")
    res = client.post("/account/link/start", data={"bigo_id": "bigo.ada"}, follow_redirects=False)
    assert res.status_code == 409
    assert "already linked to another account" in res.text


def test_a_linked_account_cannot_start_a_second_link(client):
    signup(client)
    link_directly(account_id("ada_01"), "bigo.ada")
    res = client.post("/account/link/start", data={"bigo_id": "bigo.other"}, follow_redirects=False)
    assert res.status_code == 409 and "Remove the current link first." in res.text


def test_remove_link_clears_the_id(client):
    signup(client)
    ada = account_id("ada_01")
    link_directly(ada, "bigo.ada")
    res = client.post("/account/link/remove", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/account?notice=removed"
    assert accounts.get_account(ada)["bigo_id"] is None


def test_account_pages_need_a_session(client):
    res = client.get("/account", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/login"


def test_social_routes_are_mounted_on_the_app(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {"/signup", "/login", "/logout", "/account"} <= paths
    assert {"/account/link/start", "/account/link/verify", "/account/link/remove"} <= paths
