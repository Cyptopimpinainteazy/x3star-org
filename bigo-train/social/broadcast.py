"""One broadcast from the admin console to every configured platform.

Only documented HTTPS APIs are used here. Each channel reads its credentials
from environment variables on each call. Missing credentials skip that channel.
Facebook groups and Bigo Bar stay in their browser-session cron scripts.

The text limit is 280 characters so one message fits every channel.
"""
import asyncio
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

MAX_TEXT = 280
X_KEYS = ('X_API_KEY', 'X_API_SECRET', 'X_ACCESS_TOKEN', 'X_ACCESS_SECRET')
BLUESKY_KEYS = ('BROADCAST_BLUESKY_HANDLE', 'BROADCAST_BLUESKY_APP_PASSWORD')
MASTODON_KEYS = ('MASTODON_BASE_URL', 'MASTODON_ACCESS_TOKEN')
FACEBOOK_KEYS = ('FACEBOOK_PAGE_ID', 'FACEBOOK_PAGE_ACCESS_TOKEN')
TELEGRAM_API = 'https://api.telegram.org'
BLUESKY_API = 'https://bsky.social/xrpc/'
FACEBOOK_API = 'https://graph.facebook.com/v21.0'


class BroadcastError(Exception):
    """A public error that never includes credentials or upstream response bodies."""


def _env(name: str) -> str:
    return os.environ.get(name, '').strip()


def _csv(name: str) -> list[str]:
    return [value.strip() for value in os.environ.get(name, '').split(',') if value.strip()]


def _missing(*keys: str) -> list[str]:
    return [key for key in keys if not _env(key)]


def _discord_url_ok(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or '').lower()
    return (parts.scheme == 'https' and not parts.username and not parts.password
            and (host == 'discord.com' or host.endswith('.discord.com')
                 or host == 'discordapp.com' or host.endswith('.discordapp.com'))
            and parts.path.startswith('/api/webhooks/'))


def _discord_targets() -> list[str]:
    return [url for url in _csv('DISCORD_WEBHOOKS') if _discord_url_ok(url)]


def http_client() -> httpx.AsyncClient:
    """The replaceable upstream boundary used by contract tests."""
    return httpx.AsyncClient(timeout=httpx.Timeout(12, connect=4),
                             follow_redirects=False, trust_env=False)


def _row(name: str, label: str, targets: int, missing: list[str]) -> dict:
    return {'id': name, 'label': label, 'ready': not missing and targets > 0,
            'targets': targets, 'missing': missing}


def status() -> list[dict]:
    """What the admin console shows before a broadcast: which channels can send."""
    tg_token = _env('TG_BOT_TOKEN')
    channel = _env('TG_PUBLIC_CHANNEL')
    groups = _csv('TG_PROMO_GROUPS')
    webhooks = _discord_targets()
    x_missing = _missing(*X_KEYS)
    bluesky_missing = _missing(*BLUESKY_KEYS)
    mastodon_missing = _missing(*MASTODON_KEYS)
    facebook_missing = _missing(*FACEBOOK_KEYS)
    return [
        _row('telegram_channel', 'Telegram channel', 1 if channel else 0,
             _missing('TG_BOT_TOKEN', 'TG_PUBLIC_CHANNEL')),
        _row('telegram_groups', 'Telegram groups', len(groups),
             ([key for key in ('TG_BOT_TOKEN',) if not tg_token]
              + ([] if groups else ['TG_PROMO_GROUPS']))),
        _row('discord', 'Discord webhooks', len(webhooks),
             [] if webhooks else ['DISCORD_WEBHOOKS']),
        _row('x', 'X', 0 if x_missing else 1, x_missing),
        _row('bluesky', 'Bluesky', 0 if bluesky_missing else 1, bluesky_missing),
        _row('mastodon', 'Mastodon', 0 if mastodon_missing else 1, mastodon_missing),
        _row('facebook_page', 'Facebook Page', 0 if facebook_missing else 1, facebook_missing),
    ]


def validate_text(value: str) -> str:
    value = (value or '').strip()
    if not 1 <= len(value) <= MAX_TEXT or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise BroadcastError(f'Write a message from 1 to {MAX_TEXT} characters.')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise BroadcastError('The message contains invalid characters.') from None
    return value


async def _json(response: httpx.Response) -> dict | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _skip(name: str, label: str, missing: list[str]) -> dict:
    keys = ', '.join(missing) or 'credentials'
    return {'channel': name, 'label': label, 'status': 'skipped',
            'sent': 0, 'total': 0, 'detail': f'Not configured. Set {keys}.'}


def _outcome(name: str, label: str, total: int, sent: int, errors: list[str]) -> dict:
    if sent == total:
        count = 'target' if sent == 1 else 'targets'
        return {'channel': name, 'label': label, 'status': 'sent',
                'sent': sent, 'total': total, 'detail': f'Sent to {sent} {count}.'}
    if sent:
        return {'channel': name, 'label': label, 'status': 'partial',
                'sent': sent, 'total': total,
                'detail': f'Sent to {sent} of {total}. ' + ' '.join(errors)}
    return {'channel': name, 'label': label, 'status': 'failed',
            'sent': 0, 'total': total, 'detail': ' '.join(errors) or 'The send failed.'}


async def _send_telegram(client: httpx.AsyncClient, token: str, chats: list[str], text: str) -> tuple[int, list[str]]:
    sent = 0
    errors = []
    for chat in chats:
        try:
            response = await client.post(f'{TELEGRAM_API}/bot{token}/sendMessage',
                                         data={'chat_id': chat, 'text': text,
                                               'disable_web_page_preview': 'true'})
            body = await _json(response)
            if response.status_code == 200 and body and body.get('ok') is True:
                sent += 1
            else:
                errors.append(f'Telegram refused a chat (HTTP {response.status_code}).')
        except httpx.HTTPError:
            errors.append('Telegram did not answer.')
    return sent, errors


async def _telegram_channel(client: httpx.AsyncClient, text: str) -> dict:
    token = _env('TG_BOT_TOKEN')
    chat = _env('TG_PUBLIC_CHANNEL')
    missing = _missing('TG_BOT_TOKEN', 'TG_PUBLIC_CHANNEL')
    if not token or not chat:
        return _skip('telegram_channel', 'Telegram channel', missing)
    sent, errors = await _send_telegram(client, token, [chat], text)
    return _outcome('telegram_channel', 'Telegram channel', 1, sent, errors)


async def _telegram_groups(client: httpx.AsyncClient, text: str) -> dict:
    token = _env('TG_BOT_TOKEN')
    groups = _csv('TG_PROMO_GROUPS')
    missing = ([key for key in ('TG_BOT_TOKEN',) if not token]
               + ([] if groups else ['TG_PROMO_GROUPS']))
    if not token or not groups:
        return _skip('telegram_groups', 'Telegram groups', missing)
    sent, errors = await _send_telegram(client, token, groups, text)
    return _outcome('telegram_groups', 'Telegram groups', len(groups), sent, errors)


async def _discord(client: httpx.AsyncClient, text: str) -> dict:
    urls = _discord_targets()
    if not urls:
        return _skip('discord', 'Discord webhooks', ['DISCORD_WEBHOOKS'])
    sent = 0
    errors = []
    for url in urls:
        try:
            response = await client.post(url, json={'content': text})
            if response.status_code in (200, 204):
                sent += 1
            else:
                errors.append(f'Discord refused a webhook (HTTP {response.status_code}).')
        except httpx.HTTPError:
            errors.append('Discord did not answer.')
    return _outcome('discord', 'Discord webhooks', len(urls), sent, errors)


def _send_x_sync(text: str) -> None:
    import tweepy

    client = tweepy.Client(consumer_key=_env('X_API_KEY'), consumer_secret=_env('X_API_SECRET'),
                           access_token=_env('X_ACCESS_TOKEN'), access_token_secret=_env('X_ACCESS_SECRET'))
    response = client.create_tweet(text=text)
    data = getattr(response, 'data', None)
    if not isinstance(data, dict) or not data.get('id'):
        raise BroadcastError('X did not confirm the post.')


async def _x(text: str) -> dict:
    missing = _missing(*X_KEYS)
    if missing:
        return _skip('x', 'X', missing)
    try:
        await asyncio.to_thread(_send_x_sync, text)
    except BroadcastError as error:
        return _outcome('x', 'X', 1, 0, [str(error)])
    except Exception:
        return _outcome('x', 'X', 1, 0, ['X send failed.'])
    return _outcome('x', 'X', 1, 1, [])


async def _bluesky(client: httpx.AsyncClient, text: str) -> dict:
    missing = _missing(*BLUESKY_KEYS)
    if missing:
        return _skip('bluesky', 'Bluesky', missing)
    handle = _env('BROADCAST_BLUESKY_HANDLE').lstrip('@')
    try:
        login = await client.post(BLUESKY_API + 'com.atproto.server.createSession',
                                  json={'identifier': handle,
                                        'password': _env('BROADCAST_BLUESKY_APP_PASSWORD')})
    except httpx.HTTPError:
        return _outcome('bluesky', 'Bluesky', 1, 0, ['Bluesky did not answer.'])
    session = await _json(login)
    if (login.status_code != 200 or not session
            or not isinstance(session.get('accessJwt'), str)
            or not isinstance(session.get('did'), str)):
        return _outcome('bluesky', 'Bluesky', 1, 0, [f'Bluesky sign-in failed (HTTP {login.status_code}).'])
    record = {'$type': 'app.bsky.feed.post', 'text': text,
              'createdAt': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}
    try:
        post = await client.post(BLUESKY_API + 'com.atproto.repo.createRecord',
                                 headers={'Authorization': 'Bearer ' + session['accessJwt']},
                                 json={'repo': session['did'], 'collection': 'app.bsky.feed.post',
                                       'record': record})
    except httpx.HTTPError:
        return _outcome('bluesky', 'Bluesky', 1, 0, ['Bluesky did not confirm the post.'])
    body = await _json(post)
    if (post.status_code == 200 and body and isinstance(body.get('uri'), str)
            and body['uri'].startswith('at://' + session['did'] + '/')):
        return _outcome('bluesky', 'Bluesky', 1, 1, [])
    return _outcome('bluesky', 'Bluesky', 1, 0, [f'Bluesky refused the post (HTTP {post.status_code}).'])


async def _mastodon(client: httpx.AsyncClient, text: str) -> dict:
    missing = _missing(*MASTODON_KEYS)
    if missing:
        return _skip('mastodon', 'Mastodon', missing)
    base = _env('MASTODON_BASE_URL').rstrip('/')
    try:
        parts = urlsplit(base)
    except ValueError:
        parts = None
    if not parts or parts.scheme != 'https' or not parts.hostname:
        return _outcome('mastodon', 'Mastodon', 1, 0, ['MASTODON_BASE_URL must be an HTTPS address.'])
    try:
        response = await client.post(base + '/api/v1/statuses',
                                     headers={'Authorization': 'Bearer ' + _env('MASTODON_ACCESS_TOKEN')},
                                     data={'status': text})
    except httpx.HTTPError:
        return _outcome('mastodon', 'Mastodon', 1, 0, ['Mastodon did not answer.'])
    body = await _json(response)
    if response.status_code == 200 and body and body.get('id'):
        return _outcome('mastodon', 'Mastodon', 1, 1, [])
    return _outcome('mastodon', 'Mastodon', 1, 0, [f'Mastodon refused the post (HTTP {response.status_code}).'])


async def _facebook_page(client: httpx.AsyncClient, text: str) -> dict:
    missing = _missing(*FACEBOOK_KEYS)
    if missing:
        return _skip('facebook_page', 'Facebook Page', missing)
    page = _env('FACEBOOK_PAGE_ID')
    if not re.fullmatch(r'\d{1,30}', page):
        return _outcome('facebook_page', 'Facebook Page', 1, 0, ['FACEBOOK_PAGE_ID must be numeric.'])
    try:
        response = await client.post(f'{FACEBOOK_API}/{page}/feed',
                                     data={'message': text,
                                           'access_token': _env('FACEBOOK_PAGE_ACCESS_TOKEN')})
    except httpx.HTTPError:
        return _outcome('facebook_page', 'Facebook Page', 1, 0, ['Facebook did not answer.'])
    body = await _json(response)
    if response.status_code == 200 and body and body.get('id'):
        return _outcome('facebook_page', 'Facebook Page', 1, 1, [])
    return _outcome('facebook_page', 'Facebook Page', 1, 0,
                    [f'Facebook refused the post (HTTP {response.status_code}).'])


async def send(text: str) -> dict:
    """Send one text to every configured channel. Errors stay per channel."""
    text = validate_text(text)
    async with http_client() as client:
        results = list(await asyncio.gather(
            _telegram_channel(client, text), _telegram_groups(client, text),
            _discord(client, text), _x(text), _bluesky(client, text),
            _mastodon(client, text), _facebook_page(client, text)))
    return {'results': results,
            'sent': sum(item['sent'] for item in results),
            'failed': sum(1 for item in results if item['status'] in ('failed', 'partial'))}
