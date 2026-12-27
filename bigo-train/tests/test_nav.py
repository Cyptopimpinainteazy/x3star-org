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
