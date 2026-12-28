#!/usr/bin/env python3
"""Disposable real HTTP/SQLite/Chromium integration for the connected workspace.

Provider write calls are not made. Media player construction is tested against an
intercepted blank fixture frame; no external video or music is fetched.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from cryptography.fernet import Fernet
import httpx
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT.parent/'audit-artifacts'/'connected-workspace-20261227'


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def run():
    OUT.mkdir(parents=True,exist_ok=True)
    report={'checks':[],'provider_writes_executed':False}
    with tempfile.TemporaryDirectory(prefix='x3-workspace-') as tmp:
        web_port=port();base=f'http://127.0.0.1:{web_port}'
        env={**os.environ,'SOCIAL_DB_PATH':tmp+'/social.db','REDIS_URL':'redis://127.0.0.1:1',
             'SITE_DOMAIN':'example.test','SECURE_COOKIES':'0','CONNECTOR_ENCRYPTION_KEY':Fernet.generate_key().decode()}
        process=None
        with open(tmp+'/server.log','w') as log:
            def boot():
                nonlocal process
                process=subprocess.Popen([sys.executable,'-m','uvicorn','main:app','--host','127.0.0.1','--port',str(web_port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                for _ in range(100):
                    try:
                        if httpx.get(base).status_code==200:return
                    except httpx.ConnectError:pass
                    if process.poll() is not None:raise RuntimeError('Disposable service failed to start')
                    time.sleep(.1)
                raise RuntimeError('Disposable service timed out')
            try:
                boot();bob=httpx.Client(base_url=base);pw=secrets.token_urlsafe(24)
                assert bob.post('/signup',data={'username':'fixture_bob','password':pw,'password_confirm':pw},follow_redirects=False).status_code==303
                assert bob.post('/account/profile',data={'display_name':'Fixture Bob','bio':'Temporary messaging fixture.',
                    'topic':'Gaming','published':'1','link_twitch':'https://twitch.tv/fixture_bob'}).status_code==303
                with sync_playwright() as p:
                    browser=p.chromium.launch(headless=True)
                    ca=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
                    page=ca.new_page();errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
                    page.goto(base+'/workspace?view=inbox&to=fixture_bob')
                    page.get_by_role('link',name='Create account',exact=True).click()
                    page.locator('#username').fill('fixture_alice')
                    apw=secrets.token_urlsafe(24);page.locator('#password').fill(apw);page.locator('#password_confirm').fill(apw)
                    page.get_by_role('button',name='Create account',exact=True).click()
                    expect(page.locator('#thread-title')).to_have_text('fixture_bob')
                    page.locator('#message-text').fill('Hello Bob. A real local conversation.')
                    page.get_by_role('button',name='Send message',exact=True).click()
                    expect(page.locator('#messages')).to_contain_text('Hello Bob. A real local conversation.')
                    cb=browser.new_context(viewport={'width':1280,'height':900},reduced_motion='reduce')
                    bp=cb.new_page();bp.on('pageerror',lambda err:errors.append(str(err)))
                    bp.goto(base+'/workspace?view=inbox');bp.locator('#username').fill('fixture_bob');bp.locator('#password').fill(pw)
                    bp.get_by_role('button',name='Log in',exact=True).click()
                    bp.locator('#thread-list button').first.click()
                    expect(bp.locator('#messages')).to_contain_text('Hello Bob. A real local conversation.')
                    bp.locator('#message-text').fill('Reply from Bob, inside X3.')
                    bp.get_by_role('button',name='Send message',exact=True).click()
                    expect(bp.locator('#messages')).to_contain_text('Reply from Bob, inside X3.')
                    page.locator('#refresh-inbox').click();expect(page.locator('#messages')).to_contain_text('Reply from Bob, inside X3.')
                    page.screenshot(path=str(OUT/'inbox-desktop.png'),full_page=True)
                    report['checks'].append('Real Chromium two-account signup/return-to-workspace, send, receive, reply and refresh over HTTP/SQLite')
                    # Actual stored snapshots, delivered out of order, must not roll back the view.
                    thread=bob.get('/api/inbox/threads').json()['threads'][0]['id']
                    path=f'/api/inbox/threads/{thread}/messages'
                    old=bob.get(path).json()
                    held=[]
                    def intercept(route):
                        if not held:held.append(route)
                        else:route.continue_()
                    page.route('**'+path,intercept)
                    page.locator('#thread-list button').first.click()
                    page.wait_for_timeout(100)
                    assert held
                    assert bob.post(path,data={'text':'A newer message survives stale delivery.','nonce':secrets.token_hex(16)}).status_code==200
                    page.locator('#thread-list button').first.click()
                    expect(page.locator('#messages')).to_contain_text('A newer message survives stale delivery.')
                    held[0].fulfill(status=200,content_type='application/json',body=json.dumps(old))
                    page.wait_for_timeout(100)
                    expect(page.locator('#messages')).to_contain_text('A newer message survives stale delivery.')
                    page.unroute('**'+path,intercept)
                    report['checks'].append('Out-of-order same-thread HTTP responses cannot replace newer visible messages')
                    held_sends=[]
                    def hold_send(route):
                        if route.request.method=='POST':held_sends.append((route,route.fetch()))
                        else:route.continue_()
                    page.route('**'+path,hold_send)
                    page.locator('#message-text').fill('Sent while the next draft is being written.')
                    page.get_by_role('button',name='Send message',exact=True).click()
                    page.wait_for_timeout(100);assert held_sends
                    page.locator('#message-text').fill('My next draft must survive the acknowledgment.')
                    held_sends[0][0].fulfill(response=held_sends[0][1])
                    expect(page.locator('#workspace-notice')).to_contain_text('Message sent')
                    expect(page.locator('#message-text')).to_have_value('My next draft must survive the acknowledgment.')
                    page.unroute('**'+path,hold_send)
                    report['checks'].append('Delayed send acknowledgment preserves a newer unsent draft')
                    bp.locator('#block-person').click();expect(bp.locator('#block-person')).to_have_text('Unblock messages')
                    assert bob.get(path).json()['blocked'] is True
                    # Bob cannot send while he has blocked the conversation either.
                    assert bob.post(path,data={'text':'Should not deliver','nonce':secrets.token_hex(16)}).status_code==403
                    bp.locator('#block-person').click();expect(bp.locator('#block-person')).to_have_text('Block messages')
                    report['checks'].append('Native block/unblock changes delivery permissions through real server requests')
                    page.goto(base+'/workspace?view=watch')
                    page.locator('#watch-url').fill('https://youtu.be/abcdefghijk');page.locator('#watch-label').fill('Player fixture')
                    page.get_by_role('button',name='Save to Watch',exact=True).click()
                    expect(page.locator('#watch-sources')).to_contain_text('Player fixture')
                    assert page.locator('iframe').count()==0
                    page.route('https://www.youtube-nocookie.com/**',lambda route:route.fulfill(status=200,content_type='text/html',body='<p>Blank local player fixture. No media fetched.</p>'))
                    page.get_by_role('button',name='Load player',exact=True).click()
                    expect(page.locator('iframe')).to_have_attribute('src','https://www.youtube-nocookie.com/embed/abcdefghijk?autoplay=0')
                    page.get_by_role('button',name='Close players',exact=True).click();assert page.locator('iframe').count()==0
                    report['checks'].append('User-selected player loads only after click; fixed official player URL; intercepted media frame, no live playback claim')
                    for width in (390,320):
                        page.set_viewport_size({'width':width,'height':844})
                        for view in ('feed','watch','inbox','connections'):
                            page.goto(base+'/workspace?view='+view)
                            expect(page.locator('.workspace-main')).to_be_visible()
                            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,view)
                        page.goto(base+'/workspace?view=inbox');page.locator('#thread-list button').first.click()
                        expect(page.locator('#messages')).to_contain_text('Reply from Bob, inside X3.')
                        page.screenshot(path=str(OUT/f'inbox-mobile-{width}.png'),full_page=True)
                    page.goto(base+'/workspace?view=connections')
                    expect(page.locator('#bluesky-state')).to_have_text('Not connected')
                    assert page.locator('#bluesky-connect').get_attribute('method')=='post'
                    assert page.locator('#bluesky-password').input_value()==''
                    page.screenshot(path=str(OUT/'connections-mobile.png'),full_page=True)
                    report['checks'].append('Desktop/390/320px workspace views, safe connect form, no JavaScript errors')
                    assert not errors,errors
                    browser.close()
                process.terminate();process.wait(timeout=10);boot()
                assert 'Reply from Bob, inside X3.' in json.dumps(bob.get(path).json())
                assert bob.get('/api/inbox/threads').status_code==200
                report['checks'].append('Full web-process restart preserves messages and login sessions')
                report['result']='PASS'
                report['environment']={'python':sys.version.split()[0],'storage':'disposable real SQLite WAL','transport':'loopback HTTP','redis':'intentionally unavailable; workspace independent'}
                report['limitations']=['No live Bluesky private account connected; provider writes covered by upstream contract tests only.',
                    'Watch test intercepts the official player frame; no external media fetched.',
                    'Desktop provider login/media compatibility is not established by local fixture tests.']
            finally:
                if process and process.poll() is None:process.terminate();process.wait(timeout=10)
    (OUT/'workspace-integration.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':run()
