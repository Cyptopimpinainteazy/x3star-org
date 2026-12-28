"""Bluesky text feeds, posts and direct messages through documented fixed hosts.

API hosts/auth: https://bsky.network/docs/api-directory/
Entryway routing: https://bsky.network/ja/docs/entryway/
Canonical app/chat schemas: https://github.com/bluesky-social/bsky/tree/main/lexicons
AT session schemas: https://github.com/bluesky-social/atproto/tree/main/lexicons

Only session tokens are persisted, encrypted with an operator-provided Fernet key.
App passwords, imported media, feed bodies and private message bodies are not stored.
"""
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from cryptography.fernet import Fernet, InvalidToken

from social import db

PUBLIC_HOST = 'https://public.api.bsky.app'
SESSION_HOST = 'https://bsky.social'
CHAT_PROXY = 'did:web:api.bsky.chat#bsky_chat'
MAX_RESPONSE_BYTES = 1_048_576
ID_RE = re.compile(r'[A-Za-z0-9_-]{1,160}')
DID_RE = re.compile(r'did:(?:plc:[a-z2-7]{24}|web:[A-Za-z0-9._:%-]{1,220})')
LABEL_RE = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
RKEY_RE = re.compile(r'[A-Za-z0-9._~:-]{1,512}')
TOKEN_RE = re.compile(r'[A-Za-z0-9._-]{1,16384}')
REAUTH_MESSAGE = 'Reconnect Bluesky using an app password. Direct messages require an app password with message access.'


class ConnectorError(Exception):
    """A bounded public error: never includes upstream error bodies or credentials."""
    def __init__(self, status: int, detail: str, *, retry_after: int | None = None):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after


def _cipher() -> Fernet:
    try:
        key = os.environ.get('CONNECTOR_ENCRYPTION_KEY', '')
        return Fernet(key.encode('ascii'))
    except (ValueError, UnicodeError):
        raise ConnectorError(503, 'Bluesky connection storage is not configured. The operator must set CONNECTOR_ENCRYPTION_KEY.') from None


def configured() -> bool:
    try:
        _cipher()
        return True
    except ConnectorError:
        return False


def http_client() -> httpx.Client:
    """The replaceable upstream boundary used by contract tests, not a retrying client."""
    return httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False,
                        trust_env=False, limits=httpx.Limits(max_connections=4))


def _retry_after(response: httpx.Response) -> int:
    value = response.headers.get('retry-after', '')
    return min(max(int(value), 1), 3600) if value.isascii() and value.isdigit() and len(value) <= 5 else 60


def _request(client: httpx.Client, host: str, endpoint: str, *, method: str = 'GET',
             token: str | None = None, chat: bool = False, params: dict | None = None,
             payload: dict | None = None) -> dict:
    headers = {'Accept': 'application/json', 'User-Agent': 'X3STAR-Workspace/1.0'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if chat:
        headers['atproto-proxy'] = CHAT_PROXY
    try:
        with client.stream(method, host + '/xrpc/' + endpoint, headers=headers,
                           params=params, json=payload) as response:
            if response.status_code == 429:
                raise ConnectorError(429, 'Bluesky is rate limiting requests. Try again later.', retry_after=_retry_after(response))
            if response.status_code == 401:
                raise ConnectorError(401, REAUTH_MESSAGE)
            if response.status_code == 403:
                raise ConnectorError(403, 'Bluesky refused this action. Check account and app-password permissions, including direct-message access.')
            if response.status_code == 404:
                raise ConnectorError(404, 'That Bluesky account or conversation is unavailable.')
            if response.status_code == 400:
                raise ConnectorError(400, 'Bluesky could not complete this request. Check the supplied account, conversation or content.')
            if response.status_code >= 500:
                raise ConnectorError(503, 'Bluesky is temporarily unavailable. Check Bluesky before retrying a send.')
            if not 200 <= response.status_code < 300:
                raise ConnectorError(502, 'Bluesky returned an unexpected response.')
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise ConnectorError(502, 'Bluesky returned more data than this view supports.')
        body = json.loads(content)
        if not isinstance(body, dict):
            raise ValueError('Unexpected response shape')
        return body
    except httpx.TimeoutException:
        detail = ('Bluesky did not confirm the send. Check Bluesky before retrying to avoid duplicate messages or posts.'
                  if method == 'POST' else 'Bluesky did not respond in time. Try again later.')
        raise ConnectorError(504, detail) from None
    except httpx.TransportError:
        raise ConnectorError(503, 'The Bluesky connection failed. Check Bluesky before retrying a send.') from None
    except (ValueError, UnicodeError):
        raise ConnectorError(502, 'Bluesky returned an unreadable response.') from None


def validate_actor(raw: str) -> str:
    actor = raw.strip().removeprefix('@')
    if DID_RE.fullmatch(actor):
        return actor
    actor = actor.lower()
    labels = actor.split('.')
    if (not 3 <= len(actor) <= 253 or len(labels) < 2 or not labels[-1][:1].isalpha()
            or not all(LABEL_RE.fullmatch(label) for label in labels)):
        raise ConnectorError(400, 'Enter a Bluesky handle such as name.bsky.social, or an account DID.')
    return actor


def _cursor(value: str = '') -> str:
    if len(value) > 2048 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ConnectorError(400, 'Invalid Bluesky page cursor.')
    return value


def _convo_id(value: str) -> str:
    if not ID_RE.fullmatch(value):
        raise ConnectorError(400, 'Invalid Bluesky conversation ID.')
    return value


def _text(value: str, maximum: int) -> str:
    value = value.strip()
    if not 1 <= len(value) <= maximum or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise ConnectorError(400, f'Enter text between 1 and {maximum} characters.')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ConnectorError(400, 'The supplied text contains invalid characters.') from None
    return value


def _session(payload: dict, *, expected_did: str | None = None) -> dict:
    keys = ('accessJwt', 'refreshJwt', 'handle', 'did')
    if any(not isinstance(payload.get(k), str) or not payload[k] for k in keys):
        raise ConnectorError(502, 'Bluesky returned an incomplete session.')
    if (not DID_RE.fullmatch(payload['did']) or any(not TOKEN_RE.fullmatch(payload[k])
            for k in ('accessJwt', 'refreshJwt')) or payload.get('active') is False):
        raise ConnectorError(502, 'Bluesky returned an unusable session.')
    handle = validate_actor(payload['handle'])
    if handle.startswith('did:') or (expected_did and payload['did'] != expected_did):
        raise ConnectorError(502, 'Bluesky returned a different account identity.')
    return {key: (handle if key == 'handle' else payload[key]) for key in keys}


def _seal(account_id: int, session: dict) -> str:
    value = {'account_id': account_id, 'provider': 'bluesky', 'session': session}
    return _cipher().encrypt(json.dumps(value, separators=(',', ':')).encode()).decode('ascii')


def _connection(account_id: int) -> dict | None:
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM external_connections WHERE account_id=? AND provider='bluesky'", (account_id,)).fetchone()
        return dict(row) if row else None


def _open(row: dict) -> dict:
    try:
        envelope = json.loads(_cipher().decrypt(row['secret_blob'].encode('ascii')))
        if envelope['account_id'] != row['account_id'] or envelope['provider'] != 'bluesky':
            raise ValueError('Wrong owner')
        return _session(envelope['session'], expected_did=row['did'])
    except (InvalidToken, ValueError, UnicodeError, KeyError, TypeError):
        raise ConnectorError(401, REAUTH_MESSAGE) from None


def connection_status(account_id: int) -> dict:
    row = _connection(account_id)
    ready = configured()
    usable = False
    if ready and row:
        try:
            _open(row)
            usable = True
        except ConnectorError:
            pass
    return {'connected': usable, 'handle': row['handle'] if usable else None,
            'configured': ready, 'reconnect_required': bool(row and not usable),
            'service': SESSION_HOST, 'message_access': 'Requires an app password with direct-message access.'}


def connect(account_id: int, handle: str, app_password: str) -> dict:
    _cipher()  # Configuration failure precedes any credential transmission.
    handle = validate_actor(handle)
    if (not 8 <= len(app_password) <= 128 or any(c.isspace() for c in app_password)):
        raise ConnectorError(400, 'Enter a Bluesky app password. Do not use your main account password.')
    with http_client() as client:
        payload = _request(client, SESSION_HOST, 'com.atproto.server.createSession', method='POST',
                           payload={'identifier': handle, 'password': app_password})
    session = _session(payload)
    with db.transaction() as conn:
        conn.execute("INSERT INTO external_connections (account_id,provider,handle,did,secret_blob,updated_at) "
                     "VALUES (?,'bluesky',?,?,?,?) ON CONFLICT(account_id,provider) DO UPDATE SET "
                     'handle=excluded.handle,did=excluded.did,secret_blob=excluded.secret_blob,updated_at=excluded.updated_at',
                     (account_id, session['handle'], session['did'], _seal(account_id, session), int(time.time())))
    return {'connected': True, 'handle': session['handle']}


def disconnect(account_id: int) -> dict:
    with db.transaction() as conn:
        conn.execute("DELETE FROM external_connections WHERE account_id=? AND provider='bluesky'", (account_id,))
    return {'connected': False, 'handle': None}


def _authorized(account_id: int, endpoint: str, *, method: str = 'GET', chat: bool = False,
                params: dict | None = None, payload: dict | None = None,
                expected_did: str | None = None) -> tuple[dict, dict]:
    row = _connection(account_id)
    if not row:
        raise ConnectorError(409, 'Connect your Bluesky account first.')
    session = _open(row)
    if expected_did and row['did'] != expected_did:
        raise ConnectorError(409, 'The connected Bluesky account changed. Reopen the conversation before sending.')
    with http_client() as client:
        try:
            return _request(client, SESSION_HOST, endpoint, method=method, token=session['accessJwt'],
                            chat=chat, params=params, payload=payload), row
        except ConnectorError as error:
            # Never retry a post/send automatically, including after a 401.
            if error.status != 401 or method != 'GET':
                raise
        try:
            refreshed = _session(_request(client, SESSION_HOST, 'com.atproto.server.refreshSession', method='POST',
                                          token=session['refreshJwt']), expected_did=row['did'])
        except ConnectorError as error:
            if error.status == 401:
                latest = _connection(account_id)
                if latest and latest['secret_blob'] != row['secret_blob']:
                    latest_session = _open(latest)
                    if expected_did and latest['did'] != expected_did:
                        raise ConnectorError(409, 'The connected Bluesky account changed. Reopen the conversation.')
                    return _request(client, SESSION_HOST, endpoint, token=latest_session['accessJwt'],
                                    chat=chat, params=params), latest
                # A 401 is not evidence that this encrypted record is safe to delete:
                # another process may already have rotated the refresh token and be
                # about to persist it. Only an explicit disconnect removes a record.
            raise
        secret = _seal(account_id, refreshed)
        with db.transaction() as conn:
            updated = conn.execute("UPDATE external_connections SET secret_blob=?,handle=?,updated_at=? "
                                   "WHERE account_id=? AND provider='bluesky' AND secret_blob=?",
                                   (secret, refreshed['handle'], int(time.time()), account_id, row['secret_blob'])).rowcount
        if not updated:
            # A disconnect/reconnect/other refresh won the race. Use its persisted state,
            # never resurrect a disconnected session or write over a newer token pair.
            row = _connection(account_id)
            if row is None:
                raise ConnectorError(409, 'Bluesky was disconnected. Connect again to continue.')
            refreshed = _open(row)
            if expected_did and row['did'] != expected_did:
                raise ConnectorError(409, 'The connected Bluesky account changed. Reopen the conversation.')
        else:
            row = {**row, 'secret_blob': secret, 'handle': refreshed['handle']}
        try:
            return _request(client, SESSION_HOST, endpoint, token=refreshed['accessJwt'],
                            chat=chat, params=params), row
        except ConnectorError:
            # Keep session state on auth failure for the same cross-process race
            # reason as above. Provider authorization still fails closed.
            raise


def _post_url(uri: str) -> str:
    pieces = uri.removeprefix('at://').split('/')
    if (not uri.startswith('at://') or len(pieces) != 3 or not DID_RE.fullmatch(pieces[0])
            or pieces[1] != 'app.bsky.feed.post' or not RKEY_RE.fullmatch(pieces[2])):
        return ''
    return 'https://bsky.app/profile/' + quote(pieces[0], safe=':') + '/post/' + quote(pieces[2], safe='')


def public_feed(actor: str, cursor: str = '') -> dict:
    params = {'actor': validate_actor(actor), 'limit': 20, 'filter': 'posts_no_replies'}
    if cursor:
        params['cursor'] = _cursor(cursor)
    with http_client() as client:
        data = _request(client, PUBLIC_HOST, 'app.bsky.feed.getAuthorFeed', params=params)
    if not isinstance(data.get('feed'), list):
        raise ConnectorError(502, 'Bluesky returned an incomplete feed.')
    posts = []
    for item in data['feed'][:20]:
        if not isinstance(item, dict) or not isinstance(item.get('post'), dict):
            continue
        post = item['post']; author = post.get('author') or {}; record = post.get('record') or {}
        if not isinstance(author, dict) or not isinstance(record, dict):
            continue
        uri = post.get('uri', '')
        url = _post_url(uri) if isinstance(uri, str) else ''
        if not url or not isinstance(record.get('text'), str):
            continue
        posts.append({'id': uri, 'author': str(author.get('displayName') or author.get('handle') or 'Bluesky creator')[:160],
                      'handle': str(author.get('handle') or '')[:253], 'text': record['text'][:3000],
                      'url': url, 'created_at': str(record.get('createdAt') or '')[:50]})
    return {'posts': posts, 'cursor': _cursor(str(data.get('cursor') or ''))}


def _message(item: dict, my_did: str, profiles: dict | None = None) -> dict:
    sender = item.get('sender') or {}
    did = str(sender.get('did') or '') if isinstance(sender, dict) else ''
    text = item.get('text')
    if not isinstance(text, str):
        text = '[Message deleted or system event]'
    return {'id': str(item.get('id') or '')[:160], 'author': (profiles or {}).get(did, did or 'Bluesky'),
            'text': text[:10000], 'created_at': str(item.get('sentAt') or '')[:50],
            'is_mine': bool(did and did == my_did)}


def conversations(account_id: int, cursor: str = '') -> dict:
    params = {'limit': 50}
    if cursor:
        params['cursor'] = _cursor(cursor)
    data, row = _authorized(account_id, 'chat.bsky.convo.listConvos', chat=True, params=params)
    if not isinstance(data.get('convos'), list):
        raise ConnectorError(502, 'Bluesky returned an incomplete conversation list.')
    result = []
    for convo in data['convos'][:50]:
        if not isinstance(convo, dict) or not ID_RE.fullmatch(str(convo.get('id', ''))):
            continue
        members = convo.get('members') or []
        if not isinstance(members, list):
            continue
        others = [m for m in members if isinstance(m, dict) and m.get('did') != row['did']]
        kind = convo.get('kind') or {}
        title = kind.get('name') if isinstance(kind, dict) else None
        title = title or ', '.join(str(m.get('displayName') or m.get('handle') or 'Bluesky member')[:120] for m in others[:5]) or 'Bluesky conversation'
        last = convo.get('lastMessage')
        last = _message(last, row['did']) if isinstance(last, dict) and last else {}
        unread = convo.get('unreadCount', 0)
        result.append({'id': convo['id'], 'title': str(title)[:240], 'last_message': last.get('text', '')[:500],
                       'unread_count': max(0, min(unread, 1_000_000)) if isinstance(unread, int) else 0,
                       'updated_at': last.get('created_at', '')})
    return {'conversations': result, 'cursor': _cursor(str(data.get('cursor') or ''))}


def messages(account_id: int, convo_id: str, cursor: str = '') -> dict:
    params = {'convoId': _convo_id(convo_id), 'limit': 50}
    if cursor:
        params['cursor'] = _cursor(cursor)
    data, row = _authorized(account_id, 'chat.bsky.convo.getMessages', chat=True, params=params)
    if not isinstance(data.get('messages'), list):
        raise ConnectorError(502, 'Bluesky returned an incomplete message list.')
    profiles_data = data.get('relatedProfiles') or []
    if not isinstance(profiles_data, list):
        raise ConnectorError(502, 'Bluesky returned incomplete message authors.')
    profiles = {p['did']: str(p.get('displayName') or p.get('handle') or p['did'])[:160]
                for p in profiles_data if isinstance(p, dict) and isinstance(p.get('did'), str)}
    normalized = [_message(item, row['did'], profiles) for item in data['messages'][:50] if isinstance(item, dict)]
    return {'messages': list(reversed(normalized)), 'cursor': _cursor(str(data.get('cursor') or ''))}


def _conversation_account(account_id: int, convo_id: str) -> dict:
    # A read preflight can refresh an expired token without replaying a write.
    data, row = _authorized(account_id, 'chat.bsky.convo.getConvo', chat=True, params={'convoId': convo_id})
    convo = data.get('convo') or {}
    members = (convo.get('members') or []) if isinstance(convo, dict) else []
    if not isinstance(members, list) or not any(isinstance(m, dict) and m.get('did') == row['did'] for m in members):
        raise ConnectorError(403, 'This Bluesky conversation is not available to the connected account.')
    return row


def send_message(account_id: int, convo_id: str, text: str) -> dict:
    convo_id = _convo_id(convo_id); text = _text(text, 1000)
    row = _conversation_account(account_id, convo_id)
    data, sent_as = _authorized(account_id, 'chat.bsky.convo.sendMessage', method='POST', chat=True,
                               payload={'convoId': convo_id, 'message': {'text': text}}, expected_did=row['did'])
    sender = data.get('sender') or {}
    if (not isinstance(data.get('id'), str) or not ID_RE.fullmatch(data['id'])
            or not isinstance(data.get('text'), str) or not isinstance(sender, dict)
            or sender.get('did') != sent_as['did']):
        raise ConnectorError(502, 'Bluesky did not confirm the sent message. Check Bluesky before retrying.')
    return {'message': _message(data, sent_as['did'])}


def mark_read(account_id: int, convo_id: str, last_id: str) -> dict:
    convo_id = _convo_id(convo_id)
    if not ID_RE.fullmatch(last_id):
        raise ConnectorError(400, 'A valid Bluesky message ID is required.')
    row = _conversation_account(account_id, convo_id)
    data, _ = _authorized(account_id, 'chat.bsky.convo.updateRead', method='POST', chat=True,
                          payload={'convoId': convo_id, 'messageId': last_id}, expected_did=row['did'])
    convo = data.get('convo') or {}
    if not isinstance(convo, dict) or convo.get('id') != convo_id:
        raise ConnectorError(502, 'Bluesky did not confirm the read marker. Refresh the conversation.')
    return {'read': True}


def create_post(account_id: int, text: str) -> dict:
    text = _text(text, 300)
    # A safe GET checks/renews the session before the single non-retried write.
    _, row = _authorized(account_id, 'com.atproto.server.getSession')
    data, _ = _authorized(account_id, 'com.atproto.repo.createRecord', method='POST', expected_did=row['did'],
                          payload={'repo': row['did'], 'collection': 'app.bsky.feed.post', 'record': {
                              '$type': 'app.bsky.feed.post', 'text': text,
                              'createdAt': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}})
    uri = data.get('uri', '')
    url = _post_url(uri) if isinstance(uri, str) else ''
    if not url or not uri.startswith('at://' + row['did'] + '/'):
        raise ConnectorError(502, 'Bluesky did not return a usable post reference. Check Bluesky before retrying.')
    return {'uri': uri, 'url': url}
