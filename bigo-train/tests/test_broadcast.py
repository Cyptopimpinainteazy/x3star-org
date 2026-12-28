"""Broadcast contracts with a mocked upstream HTTP transport.

No provider posts are sent live. Missing credentials skip a channel without any request.
"""
import asyncio
from urllib.parse import parse_qs

import httpx
import pytest

from social import broadcast

ENV_KEYS = ('TG_BOT_TOKEN', 'TG_PUBLIC_CHANNEL', 'TG_PROMO_GROUPS', 'DISCORD_WEBHOOKS',
            'X_API_KEY', 'X_API_SECRET', 'X_ACCESS_TOKEN', 'X_ACCESS_SECRET',
            'BROADCAST_BLUESKY_HANDLE', 'BROADCAST_BLUESKY_APP_PASSWORD',
            'MASTODON_BASE_URL', 'MASTODON_ACCESS_TOKEN',
            'FACEBOOK_PAGE_ID', 'FACEBOOK_PAGE_ACCESS_TOKEN')
REPLY_BODY = {'message': 'private-upstream-detail'}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture()
def upstream(monkeypatch):
    state = {'requests': [], 'handler': None}

    def handler(request):
        state['requests'].append(request)
        if state['handler']:
            return state['handler'](request)
        path = request.url.path
        if path.endswith('/sendMessage'):
            return httpx.Response(200, json={'ok': True, 'result': {'message_id': 1}})
        if request.url.host in ('discord.com', 'discordapp.com'):
            return httpx.Response(204)
        if path.endswith('com.atproto.server.createSession'):
            return httpx.Response(200, json={'accessJwt': 'fixture-access',
                                             'did': 'did:plc:aaaaaaaaaaaaaaaaaaaaaaaa'})
        if path.endswith('com.atproto.repo.createRecord'):
            return httpx.Response(200, json={'uri': 'at://did:plc:aaaaaaaaaaaaaaaaaaaaaaaa/app.bsky.feed.post/3fixture'})
        if path == '/api/v1/statuses':
            return httpx.Response(200, json={'id': 'status-1'})
        if path == '/v21.0/123456789/feed':
            return httpx.Response(200, json={'id': 'page-post-1'})
        raise AssertionError(f'Unexpected request: {request.method} {request.url}')

    monkeypatch.setattr(broadcast, 'http_client', lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False))
    return state


@pytest.fixture()
def x_sent(monkeypatch):
    sent = []

    def fake_send_x(text):
        sent.append(text)

    monkeypatch.setattr(broadcast, '_send_x_sync', fake_send_x)
    return sent


def configure_all(monkeypatch):
    values = {
        'TG_BOT_TOKEN': 'tg-secret-token',
        'TG_PUBLIC_CHANNEL': '@x3star_ops',
        'TG_PROMO_GROUPS': '-100111,-100222',
        'DISCORD_WEBHOOKS': 'https://discord.com/api/webhooks/1/aaa,https://discordapp.com/api/webhooks/2/bbb',
        'X_API_KEY': 'x-key', 'X_API_SECRET': 'x-secret',
        'X_ACCESS_TOKEN': 'x-token', 'X_ACCESS_SECRET': 'x-token-secret',
        'BROADCAST_BLUESKY_HANDLE': '@x3star.bsky.social',
        'BROADCAST_BLUESKY_APP_PASSWORD': 'bluesky-app-password',
        'MASTODON_BASE_URL': 'https://mastodon.example',
        'MASTODON_ACCESS_TOKEN': 'mastodon-token',
        'FACEBOOK_PAGE_ID': '123456789',
        'FACEBOOK_PAGE_ACCESS_TOKEN': 'facebook-token',
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)


def test_missing_credentials_skip_every_channel_without_http(upstream):
    result = asyncio.run(broadcast.send('Hello orbit'))
    assert result['sent'] == 0 and result['failed'] == 0
    assert all(item['status'] == 'skipped' for item in result['results'])
    assert not upstream['requests']
    assert all(not row['ready'] and row['missing'] for row in broadcast.status())


def test_all_configured_channels_receive_one_message(upstream, x_sent, monkeypatch):
    configure_all(monkeypatch)
    result = asyncio.run(broadcast.send('Hello orbit'))
    assert [item['channel'] for item in result['results']] == [
        'telegram_channel', 'telegram_groups', 'discord', 'x', 'bluesky', 'mastodon', 'facebook_page']
    assert all(item['status'] == 'sent' for item in result['results'])
    assert result['sent'] == 9 and result['failed'] == 0
    assert x_sent == ['Hello orbit']
    assert all(row['ready'] for row in broadcast.status())

    telegram = [r for r in upstream['requests'] if r.url.path.endswith('/sendMessage')]
    assert [r.url.path for r in telegram] == [
        '/bottg-secret-token/sendMessage'] * 3
    assert [parse_qs(r.content.decode())['chat_id'][0] for r in telegram] == [
        '@x3star_ops', '-100111', '-100222']
    assert all(parse_qs(r.content.decode())['text'][0] == 'Hello orbit' for r in telegram)

    discord = [r for r in upstream['requests'] if r.url.host in ('discord.com', 'discordapp.com')]
    assert sorted(r.url.host for r in discord) == ['discord.com', 'discordapp.com']
    assert all(r.content.decode() == '{"content":"Hello orbit"}' for r in discord)

    login = [r for r in upstream['requests'] if r.url.path.endswith('createSession')][0]
    assert login.url.host == 'bsky.social'
    assert login.content.decode() == '{"identifier":"x3star.bsky.social","password":"bluesky-app-password"}'
    post = [r for r in upstream['requests'] if r.url.path.endswith('createRecord')][0]
    assert post.headers['authorization'] == 'Bearer fixture-access'
    assert '"text":"Hello orbit"' in post.content.decode()
    assert post.content.decode().count('"app.bsky.feed.post"') == 2

    mastodon = [r for r in upstream['requests'] if r.url.path == '/api/v1/statuses'][0]
    assert mastodon.headers['authorization'] == 'Bearer mastodon-token'
    assert parse_qs(mastodon.content.decode())['status'] == ['Hello orbit']

    facebook = [r for r in upstream['requests'] if r.url.host == 'graph.facebook.com'][0]
    form = parse_qs(facebook.content.decode())
    assert facebook.url.path == '/v21.0/123456789/feed'
    assert form['message'] == ['Hello orbit'] and form['access_token'] == ['facebook-token']


def test_one_failed_channel_does_not_stop_the_others_and_hides_details(upstream, x_sent, monkeypatch):
    configure_all(monkeypatch)

    def partial_handler(request):
        path = request.url.path
        if request.url.host == 'discord.com':
            return httpx.Response(500, json=REPLY_BODY)
        if request.url.host == 'discordapp.com':
            return httpx.Response(204)
        if path.endswith('/sendMessage'):
            if b'-100222' in request.content:
                return httpx.Response(400, json=REPLY_BODY)
            return httpx.Response(200, json={'ok': True})
        if path.endswith('createSession'):
            return httpx.Response(200, json={'accessJwt': 'fixture-access',
                                             'did': 'did:plc:aaaaaaaaaaaaaaaaaaaaaaaa'})
        if path.endswith('createRecord'):
            return httpx.Response(200, json={'uri': 'at://did:plc:aaaaaaaaaaaaaaaaaaaaaaaa/app.bsky.feed.post/3fixture'})
        if path == '/api/v1/statuses' or path == '/v21.0/123456789/feed':
            return httpx.Response(200, json={'id': 'ok'})
        raise AssertionError(f'Unexpected request: {request.method} {request.url}')

    upstream['handler'] = partial_handler
    result = asyncio.run(broadcast.send('Partial orbit'))
    by_channel = {item['channel']: item for item in result['results']}
    assert by_channel['telegram_channel']['status'] == 'sent'
    assert by_channel['telegram_groups']['status'] == 'partial'
    assert by_channel['discord']['status'] == 'partial'
    assert by_channel['bluesky']['status'] == 'sent'
    assert by_channel['mastodon']['status'] == 'sent'
    assert by_channel['facebook_page']['status'] == 'sent'
    assert result['failed'] == 2
    response_text = str(result)
    for secret in ('tg-secret-token', 'private-upstream-detail', 'x-secret', 'facebook-token', 'fixture-access'):
        assert secret not in response_text


def test_invalid_message_text_is_refused_before_any_request(upstream):
    for text in ('', '   ', 'x' * 281, 'bad\x00text'):
        with pytest.raises(broadcast.BroadcastError):
            asyncio.run(broadcast.send(text))
    assert not upstream['requests']


def test_invalid_discord_webhook_and_http_mastodon_url_never_get_credentials(upstream, monkeypatch):
    monkeypatch.setenv('DISCORD_WEBHOOKS', 'https://evil.test/api/webhooks/1/aaa,http://discord.com/api/webhooks/1/aaa')
    monkeypatch.setenv('MASTODON_BASE_URL', 'http://mastodon.example')
    monkeypatch.setenv('MASTODON_ACCESS_TOKEN', 'mastodon-token')
    rows = {row['id']: row for row in broadcast.status()}
    assert rows['discord']['ready'] is False
    result = asyncio.run(broadcast.send('Hello orbit'))
    by_channel = {item['channel']: item for item in result['results']}
    assert by_channel['discord']['status'] == 'skipped'
    assert by_channel['mastodon']['status'] == 'failed'
    assert 'mastodon-token' not in str(result)
    assert not upstream['requests']


def test_bluesky_sign_in_failure_is_reported_without_the_password(upstream, monkeypatch):
    monkeypatch.setenv('BROADCAST_BLUESKY_HANDLE', 'x3star.bsky.social')
    monkeypatch.setenv('BROADCAST_BLUESKY_APP_PASSWORD', 'bluesky-secret-password')
    upstream['handler'] = lambda request: httpx.Response(401, json=REPLY_BODY)
    result = asyncio.run(broadcast.send('Hello orbit'))
    item = next(row for row in result['results'] if row['channel'] == 'bluesky')
    assert item['status'] == 'failed'
    assert 'bluesky-secret-password' not in str(result)
    assert 'private-upstream-detail' not in str(result)


def test_x_failure_is_reported_without_exception_details(monkeypatch):
    for key in broadcast.X_KEYS:
        monkeypatch.setenv(key, 'x-value')

    def broken(text):
        raise RuntimeError('private-x-token')

    monkeypatch.setattr(broadcast, '_send_x_sync', broken)
    result = asyncio.run(broadcast.send('Hello orbit'))
    item = next(row for row in result['results'] if row['channel'] == 'x')
    assert item['status'] == 'failed' and item['detail'] == 'X send failed.'
    assert 'private-x-token' not in str(result)


def test_admin_broadcast_rejects_bad_text(client, monkeypatch):
    import main

    secret = 'a-real-secret-of-sufficient-length'
    monkeypatch.setattr(main, 'ADMIN_SECRET', secret)
    for text in ('', 'x' * 281):
        response = client.post('/admin/broadcast', data={'secret': secret, 'text': text})
        assert response.status_code == 400
