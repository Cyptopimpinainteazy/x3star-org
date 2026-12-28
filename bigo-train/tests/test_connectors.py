"""Bluesky HTTP contracts with real SQLite and an isolated upstream HTTP transport.

No provider posts/messages are sent live. The public-feed live check is separate.
"""
import json
import time

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from social import bluesky, db
from social.connector_routes import router
from social.routes import router as accounts_router

MY_DID = 'did:plc:aaaaaaaaaaaaaaaaaaaaaaaa'
OTHER_DID = 'did:plc:bbbbbbbbbbbbbbbbbbbbbbbb'
ACCESS = 'fixture-access-token'
REFRESH = 'fixture-refresh-token'
APP_PASSWORD = 'xxxx-yyyy-zzzz-aaaa'


def session(handle='ada.bsky.social', did=MY_DID, access=ACCESS, refresh=REFRESH):
    return {'accessJwt': access, 'refreshJwt': refresh, 'handle': handle, 'did': did}


def signup(client, name='ada_01'):
    value = 'a-password-for-connector-tests'
    response = client.post('/signup', data={'username': name, 'password': value, 'password_confirm': value}, follow_redirects=False)
    assert response.status_code == 303


def connection(client, handle='ada.bsky.social'):
    return client.post('/account/connectors/bluesky', data={'handle': handle, 'app_password': APP_PASSWORD})


def db_row(name='ada_01'):
    with db.transaction() as conn:
        row = conn.execute('SELECT e.* FROM external_connections e JOIN accounts a ON a.id=e.account_id WHERE a.username=?', (name,)).fetchone()
        return dict(row) if row else None


def default_response(request):
    endpoint = request.url.path.split('/')[-1]
    if endpoint == 'com.atproto.server.createSession':
        handle = json.loads(request.content)['identifier']
        return httpx.Response(200, json=session(handle=handle))
    if endpoint == 'com.atproto.server.getSession':
        return httpx.Response(200, json={'did': MY_DID, 'handle': 'ada.bsky.social'})
    if endpoint == 'app.bsky.feed.getAuthorFeed':
        return httpx.Response(200, json={'feed': [{'post': {
            'uri': f'at://{OTHER_DID}/app.bsky.feed.post/3fixture',
            'author': {'did': OTHER_DID, 'displayName': 'Other creator', 'handle': 'other.bsky.social'},
            'record': {'text': 'Public fixture post', 'createdAt': '2026-12-27T22:00:00Z'},
            'embed': {'external': {'uri': 'https://not-fetched.example/music.mp3'}},
        }}], 'cursor': 'page:2'})
    if endpoint == 'chat.bsky.convo.listConvos':
        return httpx.Response(200, json={'convos': [{'id': 'convo1', 'members': [
            {'did': MY_DID, 'handle': 'ada.bsky.social'}, {'did': OTHER_DID, 'handle': 'other.bsky.social', 'displayName': 'Other creator'}],
            'unreadCount': 2, 'lastMessage': {'id': 'msg1', 'text': 'Hi Ada', 'sender': {'did': OTHER_DID}, 'sentAt': '2026-12-27T22:00:00Z'}}]})
    if endpoint == 'chat.bsky.convo.getConvo':
        return httpx.Response(200, json={'convo': {'id': 'convo1', 'members': [{'did': MY_DID}, {'did': OTHER_DID}]}})
    if endpoint == 'chat.bsky.convo.getMessages':
        return httpx.Response(200, json={'messages': [
            {'id': 'msg2', 'text': 'Hello', 'sender': {'did': MY_DID}, 'sentAt': '2026-12-27T22:01:00Z'},
            {'id': 'msg1', 'text': 'Hi Ada', 'sender': {'did': OTHER_DID}, 'sentAt': '2026-12-27T22:00:00Z'}],
            'relatedProfiles': [{'did': OTHER_DID, 'displayName': 'Other creator'}], 'cursor': 'older:page'})
    if endpoint == 'chat.bsky.convo.sendMessage':
        return httpx.Response(200, json={'id': 'msg3', 'text': json.loads(request.content)['message']['text'],
            'sender': {'did': MY_DID}, 'sentAt': '2026-12-27T22:02:00Z'})
    if endpoint == 'chat.bsky.convo.updateRead':
        return httpx.Response(200, json={'convo': {'id': 'convo1', 'unreadCount': 0}})
    if endpoint == 'com.atproto.repo.createRecord':
        return httpx.Response(200, json={'uri': f'at://{MY_DID}/app.bsky.feed.post/3newpost', 'cid': 'fixture-cid'})
    raise AssertionError(f'Unexpected upstream endpoint: {endpoint}')


@pytest.fixture()
def connector_client(tmp_path, monkeypatch):
    monkeypatch.setenv('SOCIAL_DB_PATH', str(tmp_path / 'connectors.db'))
    monkeypatch.setenv('CONNECTOR_ENCRYPTION_KEY', Fernet.generate_key().decode())
    app = FastAPI(); app.include_router(accounts_router); app.include_router(router)
    return TestClient(app)


@pytest.fixture()
def upstream(monkeypatch):
    state = {'requests': [], 'handler': default_response}
    def transport(request):
        state['requests'].append(request)
        return state['handler'](request)
    monkeypatch.setattr(bluesky, 'http_client', lambda: httpx.Client(transport=httpx.MockTransport(transport), follow_redirects=False))
    return state


def test_all_connector_endpoints_require_session(connector_client, upstream):
    client = connector_client
    for method, path, data in (
        ('get', '/api/connectors/status', None), ('get', '/api/connectors/bluesky/feed?actor=bsky.app', None),
        ('get', '/api/connectors/bluesky/conversations', None), ('get', '/api/connectors/bluesky/conversations/convo1/messages', None),
        ('post', '/account/connectors/bluesky', {'handle': 'ada.bsky.social', 'app_password': APP_PASSWORD}),
        ('post', '/account/connectors/bluesky/disconnect', {}),
        ('post', '/api/connectors/bluesky/posts', {'text': 'Hi'}),
        ('post', '/api/connectors/bluesky/conversations/convo1/read', {'last_id': 'msg1'}),
        ('post', '/api/connectors/bluesky/conversations/convo1/messages', {'text': 'Hi'}),
    ):
        response = getattr(client, method)(path, **({'data': data} if data is not None else {}))
        assert response.status_code == 401, path
    assert not upstream['requests']


def test_connection_requires_encryption_before_sending_credentials(connector_client, upstream, monkeypatch):
    signup(connector_client)
    for value in ('', 'invalid-encryption-key'):
        monkeypatch.setenv('CONNECTOR_ENCRYPTION_KEY', value)
        response = connection(connector_client)
        assert response.status_code == 503 and 'CONNECTOR_ENCRYPTION_KEY' in response.json()['detail']
        assert not upstream['requests']
    assert connector_client.get('/api/connectors/bluesky/feed?actor=bsky.app').status_code == 200


def test_connection_encrypts_only_session_and_status_has_no_secrets(connector_client, upstream, monkeypatch):
    signup(connector_client)
    assert connection(connector_client).json() == {'connected': True, 'handle': 'ada.bsky.social'}
    row = db_row(); assert row is not None
    for secret in (ACCESS, REFRESH, APP_PASSWORD):
        assert secret not in row['secret_blob']
    cipher = bluesky._cipher()
    stored = json.loads(cipher.decrypt(row['secret_blob'].encode()))
    assert stored['account_id'] == row['account_id'] and stored['provider'] == 'bluesky'
    assert stored['session']['accessJwt'] == ACCESS
    assert APP_PASSWORD not in json.dumps(stored)
    result = connector_client.get('/api/connectors/status')
    assert result.json()['bluesky']['connected'] is True
    assert result.headers['cache-control'] == 'no-store'
    assert all(value not in result.text for value in (ACCESS, REFRESH, APP_PASSWORD, row['secret_blob']))
    request = upstream['requests'][0]
    assert request.url.host == 'bsky.social' and request.url.scheme == 'https'
    assert request.headers.get('authorization') is None


def test_public_feed_uses_fixed_host_no_auth_and_never_fetches_media(connector_client, upstream):
    signup(connector_client)
    result = connector_client.get('/api/connectors/bluesky/feed?actor=%40bsky.app')
    assert result.status_code == 200
    post = result.json()['posts'][0]
    assert post['text'] == 'Public fixture post'
    assert post['url'] == f'https://bsky.app/profile/{OTHER_DID}/post/3fixture'
    assert result.json()['cursor'] == 'page:2'
    assert len(upstream['requests']) == 1
    request = upstream['requests'][0]
    assert request.url.host == 'public.api.bsky.app'
    assert request.url.params['actor'] == 'bsky.app' and request.url.params['limit'] == '20'
    assert 'authorization' not in request.headers and 'atproto-proxy' not in request.headers
    assert 'not-fetched' not in result.text


@pytest.mark.parametrize('actor', ['https://127.0.0.1', 'localhost', 'file:///etc/passwd', 'a..b', 'a/b.test', 'a@b.test', 'a.b-' ])
def test_actor_input_cannot_change_upstream_host(connector_client, upstream, actor):
    signup(connector_client)
    response = connector_client.get('/api/connectors/bluesky/feed', params={'actor': actor})
    assert response.status_code == 400
    assert not upstream['requests']


def test_unconnected_accounts_cannot_read_or_send_external_messages(connector_client, upstream):
    signup(connector_client)
    assert connector_client.get('/api/connectors/bluesky/conversations').status_code == 409
    assert connector_client.post('/api/connectors/bluesky/posts', data={'text':'Hello'}).status_code == 409
    assert not upstream['requests']


def test_chat_lists_messages_and_explicit_send_use_account_token_and_proxy(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    result=client.get('/api/connectors/bluesky/conversations')
    convo=result.json()['conversations'][0]
    assert convo['title']=='Other creator' and convo['unread_count']==2
    result=client.get('/api/connectors/bluesky/conversations/convo1/messages')
    assert [m['id'] for m in result.json()['messages']]==['msg1','msg2']
    assert result.json()['messages'][0]['author']=='Other creator'
    assert result.json()['messages'][1]['is_mine'] is True
    assert client.post('/api/connectors/bluesky/conversations/convo1/messages',data={'text':'Explicit send'}).json()['message']['text']=='Explicit send'
    chat=[r for r in upstream['requests'] if r.url.path.startswith('/xrpc/chat.')]
    assert all(r.url.host=='bsky.social' and r.headers['atproto-proxy']==bluesky.CHAT_PROXY for r in chat)
    assert all(r.headers['authorization']=='Bearer '+ACCESS for r in chat)
    writes=[r for r in chat if r.method=='POST']
    assert len(writes)==1 and json.loads(writes[0].content)=={'convoId':'convo1','message':{'text':'Explicit send'}}


def test_other_x3_account_cannot_use_connected_identity_or_disconnect_it(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    first_blob=db_row()['secret_blob']
    with TestClient(client.app) as other:
        signup(other,'bob_02')
        assert other.get('/api/connectors/status').json()['bluesky']['connected'] is False
        assert other.get('/api/connectors/bluesky/conversations').status_code==409
        assert other.post('/account/connectors/bluesky/disconnect').status_code==200
    assert db_row()['secret_blob']==first_blob
    assert client.get('/api/connectors/status').json()['bluesky']['connected'] is True


def test_copied_ciphertext_is_bound_to_x3_account(connector_client, upstream):
    client=connector_client;signup(client);connection(client);row=db_row()
    with TestClient(client.app) as other:
        signup(other,'bob_02')
        with db.transaction() as conn:
            bob=conn.execute("SELECT id FROM accounts WHERE username='bob_02'").fetchone()['id']
            conn.execute("INSERT INTO external_connections VALUES (?,'bluesky',?,?,?,?)",(bob,row['handle'],row['did'],row['secret_blob'],int(time.time())))
        prior=len(upstream['requests'])
        assert other.get('/api/connectors/bluesky/conversations').status_code==401
        assert len(upstream['requests'])==prior


def test_invalid_encryption_key_cannot_read_connection(connector_client, upstream, monkeypatch):
    signup(connector_client);connection(connector_client)
    monkeypatch.setenv('CONNECTOR_ENCRYPTION_KEY',Fernet.generate_key().decode())
    assert connector_client.get('/api/connectors/status').json()['bluesky']['reconnect_required'] is True
    assert connector_client.get('/api/connectors/bluesky/conversations').status_code==401


def test_cross_origin_writes_refused_before_upstream(connector_client, upstream):
    signup(connector_client)
    result=connector_client.post('/account/connectors/bluesky',data={'handle':'ada.bsky.social','app_password':APP_PASSWORD},headers={'Origin':'https://evil.test'})
    assert result.status_code==403 and not upstream['requests']


def test_expired_read_refreshes_once_persists_and_retries_without_password(connector_client, upstream):
    client=connector_client;signup(client);connection(client);old=db_row()['secret_blob']
    def handler(request):
        endpoint=request.url.path.split('/')[-1]
        if endpoint=='com.atproto.server.refreshSession':
            assert request.headers['authorization']=='Bearer '+REFRESH
            assert APP_PASSWORD not in request.content.decode()
            return httpx.Response(200,json=session(access='fresh-access',refresh='fresh-refresh'))
        if request.headers.get('authorization')=='Bearer '+ACCESS:
            return httpx.Response(401,json={'error':'ExpiredToken','message':'private-upstream-detail'})
        return default_response(request)
    upstream['handler']=handler
    assert client.get('/api/connectors/bluesky/conversations').status_code==200
    assert db_row()['secret_blob']!=old
    calls=upstream['requests'][1:]
    assert [r.method for r in calls]==['GET','POST','GET']
    assert calls[-1].headers['authorization']=='Bearer fresh-access'


def test_revoked_refresh_fails_closed_without_deleting_potential_concurrent_session(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    upstream['handler']=lambda request:httpx.Response(401,json={'error':'InvalidToken','message':ACCESS+' '+REFRESH})
    result=client.get('/api/connectors/bluesky/conversations')
    assert result.status_code==401 and ACCESS not in result.text and REFRESH not in result.text
    # A concurrent process may have rotated this token and be about to persist it.
    # Only explicit disconnect is allowed to delete the row.
    assert db_row() is not None
    assert len(upstream['requests'])==3


def test_refresh_cannot_resurrect_a_connection_disconnected_in_flight(connector_client, upstream):
    client=connector_client;signup(client);connection(client);account=db_row()['account_id']
    def handler(request):
        if request.url.path.endswith('refreshSession'):
            bluesky.disconnect(account)
            return httpx.Response(200,json=session(access='fresh-access',refresh='fresh-refresh'))
        return httpx.Response(401,json={'error':'ExpiredToken'})
    upstream['handler']=handler
    assert client.get('/api/connectors/bluesky/conversations').status_code==409
    assert db_row() is None


def test_send_denied_when_connected_identity_not_in_conversation(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    upstream['handler']=lambda request:httpx.Response(200,json={'convo':{'members':[{'did':OTHER_DID}]}})
    result=client.post('/api/connectors/bluesky/conversations/convo1/messages',data={'text':'No access'})
    assert result.status_code==403
    assert upstream['requests'][-1].method=='GET'
    assert len(upstream['requests'])==2


def test_public_post_is_single_explicit_write_to_connected_repo(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    response=client.post('/api/connectors/bluesky/posts',data={'text':'Explicit public fixture'})
    assert response.status_code==200 and response.json()['url'].endswith('/post/3newpost')
    writes=[r for r in upstream['requests'] if r.url.path.endswith('createRecord')]
    assert len(writes)==1
    body=json.loads(writes[0].content)
    assert body['repo']==MY_DID and body['record']['text']=='Explicit public fixture'
    assert body['record']['$type']=='app.bsky.feed.post'
    assert 'atproto-proxy' not in writes[0].headers


@pytest.mark.parametrize('kind', ['post','message'])
def test_timed_out_write_is_not_retried_and_reports_uncertain_delivery(connector_client, upstream, kind):
    client=connector_client;signup(client);connection(client)
    target='createRecord' if kind=='post' else 'sendMessage'
    def handler(request):
        if request.url.path.endswith(target):
            raise httpx.ReadTimeout('private-token-detail',request=request)
        return default_response(request)
    upstream['handler']=handler
    path='/api/connectors/bluesky/posts' if kind=='post' else '/api/connectors/bluesky/conversations/convo1/messages'
    result=client.post(path,data={'text':'Explicit action'})
    assert result.status_code==504 and 'before retrying' in result.json()['detail']
    assert 'private-token-detail' not in result.text
    assert len([r for r in upstream['requests'] if r.url.path.endswith(target)])==1


@pytest.mark.parametrize('status', [400,401,403,404,429,500])
def test_upstream_failures_are_bounded_and_do_not_echo_response(connector_client, upstream, status):
    signup(connector_client)
    upstream['handler']=lambda request:httpx.Response(status,json={'message':'never-expose-'+ACCESS},headers={'Retry-After':'999999999999'})
    result=connector_client.get('/api/connectors/bluesky/feed?actor=bsky.app')
    assert result.status_code==(503 if status==500 else status)
    assert ACCESS not in result.text
    if status==429:assert result.headers['retry-after']=='60'


def test_unexpected_redirect_and_malformed_or_oversized_payloads_fail_closed(connector_client, upstream):
    signup(connector_client)
    for reply in (httpx.Response(302,headers={'Location':'https://evil.test'}),
                  httpx.Response(200,text='not JSON'), httpx.Response(200,json=[]),
                  httpx.Response(200,content=b'x'*(bluesky.MAX_RESPONSE_BYTES+1))):
        upstream['handler']=lambda request,reply=reply:reply
        assert connector_client.get('/api/connectors/bluesky/feed?actor=bsky.app').status_code==502
    assert len(upstream['requests'])==4


def test_input_limits_prevent_upstream_writes_and_unsafe_cursor(connector_client, upstream):
    client=connector_client;signup(client);connection(client);upstream['requests'].clear()
    for text in ('','x'*301,'nul\x00value'):
        assert client.post('/api/connectors/bluesky/posts',data={'text':text}).status_code==400
    assert client.post('/api/connectors/bluesky/conversations/convo1/messages',data={'text':'x'*1001}).status_code==400
    assert client.get('/api/connectors/bluesky/conversations',params={'cursor':'\nHeader'}).status_code==400
    assert not upstream['requests']


def test_malformed_write_success_is_not_presented_as_delivered(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    def handler(request):
        if request.url.path.endswith(('sendMessage','createRecord')):
            return httpx.Response(200,json={})
        return default_response(request)
    upstream['handler']=handler
    assert client.post('/api/connectors/bluesky/posts',data={'text':'Test'}).status_code==502
    assert client.post('/api/connectors/bluesky/conversations/convo1/messages',data={'text':'Test'}).status_code==502


def test_failed_concurrent_refresh_cannot_delete_winner_before_it_persists(connector_client, upstream, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    client=connector_client; signup(client); connection(client); account=db_row()['account_id']
    winner_waiting=threading.Event(); release_winner=threading.Event()
    original_seal=bluesky._seal
    def paused_seal(account_id, payload):
        if payload['accessJwt']=='winner-access':
            winner_waiting.set()
            assert release_winner.wait(5), 'Test did not release the winning refresh'
        return original_seal(account_id,payload)
    monkeypatch.setattr(bluesky,'_seal',paused_seal)
    refreshes=0
    lock=threading.Lock()
    def handler(request):
        nonlocal refreshes
        if request.url.path.endswith('refreshSession'):
            with lock:
                refreshes+=1
                current=refreshes
            if current==1:
                return httpx.Response(200,json=session(access='winner-access',refresh='winner-refresh'))
            return httpx.Response(401,json={'error':'ExpiredToken'})
        if request.headers.get('authorization')=='Bearer '+ACCESS:
            return httpx.Response(401,json={'error':'ExpiredToken'})
        return default_response(request)
    upstream['handler']=handler
    with ThreadPoolExecutor(max_workers=2) as pool:
        winner=pool.submit(bluesky.conversations,account)
        assert winner_waiting.wait(3)
        try:
            with pytest.raises(bluesky.ConnectorError) as failed:
                bluesky.conversations(account)
            assert failed.value.status==401
            assert db_row() is not None
        finally:
            release_winner.set()
        assert winner.result(timeout=5)['conversations'][0]['id']=='convo1'
    stored=bluesky._open(db_row())
    assert stored['accessJwt']=='winner-access' and stored['refreshJwt']=='winner-refresh'


def test_bluesky_read_marker_uses_membership_preflight_and_single_proxy_write(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    result=client.post('/api/connectors/bluesky/conversations/convo1/read',data={'last_id':'msg2'})
    assert result.status_code==200 and result.json()=={'read':True}
    calls=upstream['requests'][1:]
    assert [r.url.path.split('/')[-1] for r in calls]==['chat.bsky.convo.getConvo','chat.bsky.convo.updateRead']
    assert calls[-1].method=='POST' and calls[-1].headers['atproto-proxy']==bluesky.CHAT_PROXY
    assert json.loads(calls[-1].content)=={'convoId':'convo1','messageId':'msg2'}
    assert client.post('/api/connectors/bluesky/conversations/convo1/read',data={'last_id':'../../x'}).status_code==400
    result=client.post('/api/connectors/bluesky/conversations/convo1/read',data={'last_id':'msg2'},headers={'Origin':'https://evil.test'})
    assert result.status_code==403


def test_bluesky_read_marker_denies_non_member_and_does_not_retry_timeout(connector_client, upstream):
    client=connector_client;signup(client);connection(client)
    upstream['handler']=lambda request:httpx.Response(200,json={'convo':{'id':'convo1','members':[{'did':OTHER_DID}]}})
    assert client.post('/api/connectors/bluesky/conversations/convo1/read',data={'last_id':'msg2'}).status_code==403
    def handler(request):
        if request.url.path.endswith('updateRead'):
            raise httpx.ReadTimeout('fixture timeout',request=request)
        return default_response(request)
    upstream['handler']=handler
    assert client.post('/api/connectors/bluesky/conversations/convo1/read',data={'last_id':'msg2'}).status_code==504
    assert len([r for r in upstream['requests'] if r.url.path.endswith('updateRead')])==1
