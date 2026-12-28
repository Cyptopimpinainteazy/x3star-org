"""Official X3·STAR social media pages shown on /social and in the admin console.

Each channel reads its public page URL from one environment variable. A missing or
invalid URL leaves the channel as "not open yet" on /social, so the page never
links to a page we do not own or a non-HTTPS address.
"""
import os
from urllib.parse import urlsplit

# (key, name, env key, allowed hosts (None = any), note)
CHANNELS = (
    {'key': 'x', 'name': 'X', 'env': 'SITE_X_URL', 'hosts': ('x.com', 'twitter.com'),
     'note': 'Daily leaderboard cards and network updates.'},
    {'key': 'telegram', 'name': 'Telegram', 'env': 'SITE_TELEGRAM_URL',
     'hosts': ('t.me', 'telegram.me', 'telegram.dog'),
     'note': 'Public channel and promo groups.'},
    {'key': 'discord', 'name': 'Discord', 'env': 'SITE_DISCORD_URL',
     'hosts': ('discord.gg', 'discord.com', 'discordapp.com'),
     'note': 'Community server for creators and viewers.'},
    {'key': 'bluesky', 'name': 'Bluesky', 'env': 'SITE_BLUESKY_URL', 'hosts': ('bsky.app',),
     'note': 'Posts on the open social network.'},
    {'key': 'mastodon', 'name': 'Mastodon', 'env': 'SITE_MASTODON_URL', 'hosts': None,
     'note': 'Posts on the open social network.'},
    {'key': 'facebook', 'name': 'Facebook', 'env': 'SITE_FACEBOOK_URL',
     'hosts': ('facebook.com', 'fb.com'),
     'note': 'Official page and creator groups.'},
    {'key': 'instagram', 'name': 'Instagram', 'env': 'SITE_INSTAGRAM_URL', 'hosts': ('instagram.com',),
     'note': 'Creator highlights and updates.'},
    {'key': 'tiktok', 'name': 'TikTok', 'env': 'SITE_TIKTOK_URL', 'hosts': ('tiktok.com',),
     'note': 'Short videos from the network.'},
    {'key': 'youtube', 'name': 'YouTube', 'env': 'SITE_YOUTUBE_URL',
     'hosts': ('youtube.com', 'youtu.be'),
     'note': 'Streams and highlight clips.'},
)

# The Telegram operations account listed on /contact is the one open page by default.
DEFAULTS = {'telegram': 'https://t.me/x3star_ops'}


def _env(name: str) -> str:
    return os.environ.get(name, '').strip()


def clean_url(url: str, hosts) -> str | None:
    """Return a safe public HTTPS page URL on an allowed host, or None."""
    url = (url or '').strip()
    if not url or len(url) > 300 or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
            or port not in (None, 443)):
        return None
    host = parts.hostname.lower()
    if hosts is not None and not any(host == allowed or host.endswith('.' + allowed)
                                     for allowed in hosts):
        return None
    # A profile page needs a path, not just the platform homepage.
    if parts.path in ('', '/'):
        return None
    return url


def channels() -> list[dict]:
    """Every official channel in display order, with its public URL when set."""
    rows = []
    for item in CHANNELS:
        raw = _env(item['env']) or DEFAULTS.get(item['key'], '')
        url = clean_url(raw, item['hosts'])
        rows.append({'key': item['key'], 'name': item['name'], 'env': item['env'],
                     'note': item['note'], 'url': url, 'ready': bool(url)})
    return rows


def status() -> list[dict]:
    """Readiness rows for the admin console: which page links are published."""
    return [{'id': row['key'], 'label': row['name'], 'ready': row['ready'], 'env': row['env']}
            for row in channels()]
