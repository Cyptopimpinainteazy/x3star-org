"""Official X3·STAR social media pages: safe links, /social page, menu and admin."""
from pathlib import Path

import pytest

from social import site_social

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
ENV_KEYS = ('SITE_X_URL', 'SITE_TELEGRAM_URL', 'SITE_DISCORD_URL', 'SITE_BLUESKY_URL',
            'SITE_MASTODON_URL', 'SITE_FACEBOOK_URL', 'SITE_INSTAGRAM_URL',
            'SITE_TIKTOK_URL', 'SITE_YOUTUBE_URL')
ALL_URLS = {
    'SITE_X_URL': 'https://x.com/x3star',
    'SITE_TELEGRAM_URL': 'https://t.me/x3star_ops',
    'SITE_DISCORD_URL': 'https://discord.gg/x3star',
    'SITE_BLUESKY_URL': 'https://bsky.app/profile/x3star.bsky.social',
    'SITE_MASTODON_URL': 'https://mastodon.social/@x3star',
    'SITE_FACEBOOK_URL': 'https://facebook.com/x3star',
    'SITE_INSTAGRAM_URL': 'https://instagram.com/x3star',
    'SITE_TIKTOK_URL': 'https://tiktok.com/@x3star',
    'SITE_YOUTUBE_URL': 'https://youtube.com/@x3star',
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_every_channel_is_listed_and_only_the_telegram_page_is_open_by_default():
    rows = site_social.channels()
    assert [row['key'] for row in rows] == [
        'x', 'telegram', 'discord', 'bluesky', 'mastodon',
        'facebook', 'instagram', 'tiktok', 'youtube']
    ready = {row['key']: row['url'] for row in rows if row['ready']}
    assert ready == {'telegram': 'https://t.me/x3star_ops'}


def test_all_configured_pages_are_ready(monkeypatch):
    for key, value in ALL_URLS.items():
        monkeypatch.setenv(key, value)
    rows = site_social.channels()
    assert all(row['ready'] for row in rows)
    assert all(item['ready'] for item in site_social.status())


@pytest.mark.parametrize('url', [
    'http://x.com/x3star',
    'https://evil.test/x3star',
    'https://x.com/',
    'https://user:pass@x.com/x3star',
    'javascript:alert(1)',
    'https://x.com/x3star?bad=\x00',
    'https://x.com/' + 'a' * 320,
])
def test_unsafe_or_off_platform_urls_are_refused(url):
    assert site_social.clean_url(url, ('x.com', 'twitter.com')) is None


def test_platform_subdomains_and_any_mastodon_instance_are_allowed():
    assert site_social.clean_url('https://mobile.twitter.com/x3star', ('x.com', 'twitter.com'))
    assert site_social.clean_url('https://fosstodon.org/@x3star', None)
    assert site_social.clean_url('https://fosstodon.org/@x3star', ('x.com',)) is None


def test_social_page_lists_every_channel_and_marks_closed_pages(client):
    response = client.get('/social')
    assert response.status_code == 200
    html = response.text
    for row in site_social.channels():
        assert row['name'] in html
    assert 'https://t.me/x3star_ops' in html
    assert 'Page not open yet' in html
    assert '1 of 9 pages are open now.' in html
    assert 'target="_blank" rel="noopener noreferrer"' in html


def test_social_page_shows_configured_links_only(client, monkeypatch):
    for key, value in ALL_URLS.items():
        monkeypatch.setenv(key, value)
    response = client.get('/social')
    html = response.text
    for value in ALL_URLS.values():
        assert f'href="{value}"' in html
    assert '9 of 9 pages are open now.' in html
    assert 'Page not open yet' not in html


def test_social_page_ignores_an_off_platform_url(client, monkeypatch):
    monkeypatch.setenv('SITE_X_URL', 'https://evil.test/x3star')
    html = client.get('/social').text
    assert 'evil.test' not in html
    assert 'Page not open yet' in html


def test_menus_link_to_the_social_page():
    nav = (TEMPLATES / 'site_nav.html').read_text(encoding='utf-8')
    footer = (TEMPLATES / 'community_base.html').read_text(encoding='utf-8')
    assert 'href="/social"' in nav
    assert 'href="/social"' in footer


def test_sitemap_includes_the_social_page(client):
    assert 'https://example.test/social' in client.get('/sitemap.xml').text
    assert 'https://example.test/social' in client.get('/sitemap-static.xml').text
