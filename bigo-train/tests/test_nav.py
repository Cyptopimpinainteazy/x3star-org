"""Every page that has the site nav links to the account pages."""
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

NAV_PAGES = [
    "account",
    "admin",
    "affiliate",
    "bounty",
    "contact",
    "index",
    "landing",
    "login",
    "pk_poll",
    "profile",
    "scouts",
    "signup",
    "tournament",
]


@pytest.mark.parametrize("name", NAV_PAGES)
def test_nav_links_to_account(name):
    page = (TEMPLATES / f"{name}.html").read_text(encoding="utf-8")
    assert '{% include "site_nav.html" %}' in page
    assert 'href="/account"' in (TEMPLATES / "site_nav.html").read_text(encoding="utf-8")


MENU_PAGES = [
    "/signup", "/login", "/account", "/account/profile", "/workspace",
    "/creators", "/platforms", "/train", "/city", "/tournament",
    "/scouts", "/bounty", "/affiliate", "/social", "/desktop", "/contact",
]


def test_every_page_has_the_site_menu():
    # The widget is an OBS overlay, not a site page.
    for path in TEMPLATES.glob("*.html"):
        if path.name in ("site_nav.html", "widget.html"):
            continue
        page = path.read_text(encoding="utf-8")
        assert ('{% include "site_nav.html" %}' in page
                or '{% extends "community_base.html" %}' in page), path.name


def test_menus_link_every_onboarding_and_public_page():
    nav = (TEMPLATES / "site_nav.html").read_text(encoding="utf-8")
    footer = (TEMPLATES / "community_base.html").read_text(encoding="utf-8")
    for href in MENU_PAGES:
        assert f'href="{href}"' in nav or f'href="{href}"' in footer, href


def test_menu_shows_login_and_signup_when_logged_out(client):
    html = client.get("/creators").text
    assert 'href="/login"' in html and 'href="/signup"' in html


def test_menu_shows_account_name_when_logged_in(client):
    password = "correct horse battery"
    client.post("/signup", data={"username": "nav_ada", "password": password,
                                 "password_confirm": password}, follow_redirects=False)
    html = client.get("/creators").text
    assert 'href="/account"' in html and '>nav_ada</a>' in html
    # Old pages that do not pass `account` still show the signed-in name.
    legacy = client.get("/contact").text
    assert '>nav_ada</a>' in legacy
