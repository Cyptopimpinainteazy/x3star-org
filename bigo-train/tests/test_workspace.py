"""Workspace persistence and private messaging through real HTTP/SQLite boundaries."""
import uuid
from fastapi.testclient import TestClient
from test_routes import signup
from test_community import publish


def another(name):
    import main
    client = TestClient(main.app)
    assert signup(client, username=name).status_code == 303
    assert publish(client, display_name=name).status_code == 303
    return client


def start(client, name):
    return client.post('/api/inbox/threads', data={'username':name})


def send(client, thread, text='Hello from X3', nonce=None):
    return client.post(f'/api/inbox/threads/{thread}/messages',
        data={'text':text,'nonce':nonce or str(uuid.uuid4())})


def test_private_delivery_unread_and_three_account_isolation(client):
    signup(client)
    a = another('second_user')
    stranger = another('third_user')
    thread = start(client,'second_user').json()['thread']['id']
    assert send(client,thread).status_code == 200
    inbox = a.get('/api/inbox/threads').json()['threads']
    assert inbox[0]['unread_count'] == 1
    messages = a.get(f'/api/inbox/threads/{thread}/messages').json()['messages']
    assert messages[0]['text'] == 'Hello from X3' and messages[0]['author'] == 'ada_01'
    assert stranger.get(f'/api/inbox/threads/{thread}/messages').status_code == 404
    assert send(stranger,thread).status_code == 404
    assert stranger.post(f'/api/inbox/threads/{thread}/read',data={'last_id':messages[0]['id']}).status_code == 404
    assert a.post(f'/api/inbox/threads/{thread}/read',data={'last_id':messages[0]['id']}).status_code == 200
    assert a.get('/api/inbox/threads').json()['threads'][0]['unread_count'] == 0
    assert send(a,thread,'A reply').status_code == 200
    assert client.get('/api/inbox/threads').json()['threads'][0]['unread_count'] == 1


def test_messaging_nonce_blocking_and_input_limits(client):
    signup(client)
    recipient = another('second_user')
    thread = start(client,'second_user').json()['thread']['id']
    nonce = str(uuid.uuid4())
    one=send(client,thread,nonce=nonce)
    two=send(client,thread,nonce=nonce)
    assert one.json()['message']['id'] == two.json()['message']['id']
    assert send(client,thread,'Changed body',nonce=nonce).status_code == 409
    assert send(client,thread,' ').status_code == 400
    assert send(client,thread,'x'*4001).status_code == 400
    assert recipient.post('/api/inbox/block',data={'username':'ada_01'}).status_code == 200
    assert send(client,thread).status_code == 403
    assert send(recipient,thread).status_code == 403
    assert recipient.post('/api/inbox/unblock',data={'username':'ada_01'}).status_code == 200
    assert send(client,thread,'Unblocked').status_code == 200


def test_message_pages_are_bounded_and_cursor_scoped(client):
    signup(client)
    another('second_user')
    thread=start(client,'second_user').json()['thread']['id']
    # Message history volume is fixture setup; the endpoint under test must paginate.
    from social import db
    with db.transaction() as conn:
        owner=conn.execute("SELECT id FROM accounts WHERE username='ada_01'").fetchone()[0]
        conn.executemany('INSERT INTO inbox_messages(thread_id,sender_id,body,nonce,created_at) VALUES(?,?,?,?,?)',
            [(thread,owner,str(i),str(uuid.uuid4()),i+1) for i in range(65)])
    first=client.get(f'/api/inbox/threads/{thread}/messages').json()
    assert len(first['messages']) == 50
    second=client.get(f'/api/inbox/threads/{thread}/messages?before={first["next_before"]}').json()
    assert len(second['messages']) == 15 and second['next_before'] is None
    assert {x['id'] for x in first['messages']}.isdisjoint(x['id'] for x in second['messages'])


def test_workspace_auth_origin_and_personal_source_ownership(client):
    assert client.get('/workspace',follow_redirects=False).status_code == 303
    assert client.get('/api/workspace/sources').status_code == 401
    signup(client)
    assert client.get('/workspace').headers['cache-control'] == 'no-store'
    assert 'noindex' in client.get('/workspace').headers['x-robots-tag']
    assert client.post('/api/workspace/sources',data={},headers={'Origin':'https://evil.test'}).status_code == 403
    result=client.post('/api/workspace/sources',data={'platform':'bluesky','value':'bsky.app','label':'Bluesky'})
    assert result.status_code == 200
    source=result.json()['source']
    other=another('other_user')
    assert other.get('/api/workspace/sources').json()['sources'] == []
    assert other.post(f'/api/workspace/sources/{source["id"]}/remove').status_code == 404
    assert client.post(f'/api/workspace/sources/{source["id"]}/remove').status_code == 200


def test_watch_sources_are_validated_and_players_are_opt_in(client):
    signup(client)
    for platform,value in [('youtube','https://youtu.be/abcdefghijk'),('twitch','https://www.twitch.tv/example_channel')]:
        r=client.post('/api/workspace/sources',data={'platform':platform,'value':value,'label':'Example'})
        assert r.status_code == 200
    items=client.get('/api/workspace/sources').json()['sources']
    assert len(items) == 2
    yt=next(x for x in items if x['platform']=='youtube')
    tw=next(x for x in items if x['platform']=='twitch')
    assert yt['embed_url'].startswith('https://www.youtube-nocookie.com/embed/abcdefghijk')
    assert tw['embed_url'].startswith('https://player.twitch.tv/?')
    assert 'autoplay=false' in tw['embed_url'] and 'parent=testserver' in tw['embed_url']
    for platform,value in [('youtube','javascript:alert(1)'),('youtube','https://evil.test/watch?v=abcdefghijk'),
                           ('twitch','https://twitch.tv.evil.test/a'),('bluesky','http://127.0.0.1/private')]:
        assert client.post('/api/workspace/sources',data={'platform':platform,'value':value}).status_code == 400
    html=client.get('/workspace?view=watch').text
    assert '<iframe' not in html  # Created only after an explicit Load action.


def test_auth_return_to_workspace_is_safe(client):
    path='/workspace?view=inbox&to=some_user'
    r=client.post('/signup',data={'username':'new_user','password':'long-test-password','password_confirm':'long-test-password','return_to':path},follow_redirects=False)
    assert r.status_code==303 and r.headers['location']==path
    client.post('/logout')
    r=client.post('/login',data={'username':'new_user','password':'long-test-password','return_to':'https://evil.test'},follow_redirects=False)
    assert r.headers['location']=='/account'


def test_private_forms_never_default_to_get_and_bad_redirects_do_not_crash(client):
    signup(client)
    for view in ('feed','watch','inbox','connections'):
        html=client.get('/workspace?view='+view).text
        from html.parser import HTMLParser
        forms=[]
        class Forms(HTMLParser):
            def handle_starttag(self,tag,attrs):
                if tag=='form': forms.append(dict(attrs))
        Forms().feed(html)
        assert forms and all(form.get('method')=='post' for form in forms)
    assert client.get('/login?next=https://[').status_code==200
    assert client.get('/api/inbox/threads/999999999999999999999999999999999/messages').status_code==422
    assert client.get('/api/inbox/threads/1/messages?before=99999999999999999999999999999').status_code==422
