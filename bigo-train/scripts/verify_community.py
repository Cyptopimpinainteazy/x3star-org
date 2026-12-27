#!/usr/bin/env python3
"""Real socket/SQLite/Redis/browser verification using disposable local services.

Run from bigo-train: .venv/bin/python scripts/verify_community.py
Does not touch the existing Redis, account DB, web server or external social APIs.
"""
import asyncio
import json
import math
import os
from pathlib import Path
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT.parent / 'audit-artifacts' / 'creator-network-20261227'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def signup(client, name):
    password = secrets.token_urlsafe(20)
    response = client.post('/signup', data={'username': name, 'password': password, 'password_confirm': password})
    assert response.status_code == 303


def run():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = {'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'checks': []}
    processes = []
    with tempfile.TemporaryDirectory(prefix='x3-community-') as tmp:
        redis_port, web_port = free_port(), free_port()
        env = {**os.environ, 'REDIS_URL': f'redis://127.0.0.1:{redis_port}',
               'SOCIAL_DB_PATH': tmp + '/social.db', 'SITE_DOMAIN': 'example.test',
               'ADMIN_SECRET': secrets.token_urlsafe(32), 'SECURE_COOKIES': '0', 'CASHOUTS_ENABLED': '0'}
        base = f'http://127.0.0.1:{web_port}'
        with open(tmp + '/redis.log', 'w') as redis_log, open(tmp + '/web.log', 'w') as web_log:
            try:
                processes.append(subprocess.Popen(['redis-server', '--bind', '127.0.0.1', '--port', str(redis_port),
                    '--save', '', '--appendonly', 'no', '--dir', tmp], stdout=redis_log, stderr=subprocess.STDOUT))
                processes.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1',
                    '--port', str(web_port)], cwd=ROOT, env=env, stdout=web_log, stderr=subprocess.STDOUT))
                client = httpx.Client(base_url=base, timeout=15)
                for _ in range(100):
                    try:
                        if client.get('/').status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    if any(proc.poll() is not None for proc in processes):
                        raise RuntimeError('A temporary service failed to start; inspect its disposable log before cleanup.')
                    time.sleep(.1)
                else:
                    raise RuntimeError('Temporary web service did not start.')
                assert client.get('/?utm_source=tiktok').status_code == 200
                signup(client, 'fixture_creator')
                payload = {'display_name': 'Fixture creator', 'bio': 'Local integration fixture. Not a real member.',
                           'topic': 'Gaming', 'published': '1', 'link_twitch': 'https://www.twitch.tv/fixture_creator',
                           'link_youtube': 'https://www.youtube.com/@fixture_creator'}
                assert client.post('/account/profile', data=payload).status_code == 303
                assert 'Fixture creator' in client.get('/creators?platform=twitch').text
                assert 'Fixture creator' not in client.get('/platforms/tiktok').text
                assert client.get('/go/fixture_creator/twitch').headers['location'] == 'https://www.twitch.tv/fixture_creator'
                report['checks'].append('Real HTTP signup, publish, discovery, filtering and validated outbound redirect')
                with httpx.Client(base_url=base) as other:
                    assert other.post('/account/profile', data=payload).status_code == 401
                    assert other.get('/account/profile').status_code == 303
                assert client.post('/account/profile', data=payload, headers={'Origin':'https://evil.test'}).status_code == 403
                report['checks'].append('Anonymous writes and cross-origin writes refused over real HTTP')
                # Restart only our disposable HTTP process. Both profile data and the login
                # session must survive without a fixture reinsert or another signup.
                processes[-1].terminate();processes[-1].wait(timeout=10)
                processes.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1',
                    '--port', str(web_port)], cwd=ROOT, env=env, stdout=web_log, stderr=subprocess.STDOUT))
                for _ in range(100):
                    try:
                        if client.get('/creators/fixture_creator').status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.1)
                else:
                    raise RuntimeError('Disposable server did not recover after restart.')
                assert client.get('/account/profile').status_code == 200
                report['checks'].append('Real web-process restart preserves the SQLite profile and authenticated session')
                # Directly fixture Bigo proof and cached rider data; no claim about live bigo.tv scraping.
                fixture = '''
import json, os, time
import redis
from social import accounts
from social.db import transaction
with transaction() as conn:
    account_id=conn.execute("SELECT id FROM accounts WHERE username='fixture_creator'").fetchone()[0]
now=int(time.time())
claim=accounts.start_link_claim(account_id,'fixture_bigo',now)
assert accounts.complete_link(account_id,'fixture_bigo',claim['code'],now)
r=redis.Redis.from_url(os.environ['REDIS_URL'],decode_responses=True)
for uid in ('fixture_bigo','fixture_ref'):
    user={'bigo_id':uid,'platform':'bigo','nickname':uid,'avatar':'','points':3,'vip_until':0,'is_live':False,'last_active':now,'ripple_count':0,'streak':0,'family_tag':'','top8':[]}
    r.set('user:bigo:'+uid,json.dumps(user));r.zadd('train:queue:bigo',{uid:now})
'''
                subprocess.run([sys.executable, '-c', fixture], cwd=ROOT, env=env, check=True)
                assert client.get('/ripple/fixture_ref').status_code == 200
                assert 'fixture_ref' in client.cookies.get('x3_train_ref')
                train = client.get('/train')
                assert train.status_code == 200 and '"fixture_ref"' in train.text
                assert client.post('/join', data={'bigo_id':'fixture_bigo','platform':'bigo'}).status_code == 200
                assert client.post('/join', data={'bigo_id':'fixture_ref','platform':'bigo'}).status_code == 403
                assert client.get('/?app=poppo').headers['location'] == '/platforms/poppo'
                report['checks'].append('Real Redis cached Bigo boarding, wrong-owner refusal, referral cookie/template handoff; Bigo proof is fixture-only')
                browser_errors = []
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(viewport={'width':1440,'height':1000}, reduced_motion='reduce')
                    page = context.new_page()
                    page.on('pageerror', lambda error: browser_errors.append(str(error)))
                    page.goto(base, wait_until='networkidle')
                    page.screenshot(path=str(EVIDENCE / 'home-desktop.png'), full_page=True)
                    page.get_by_role('link', name='Create your profile').first.click()
                    assert page.url.endswith('/signup')
                    page.locator('#username').fill('browser_creator')
                    password = secrets.token_urlsafe(20)
                    page.locator('#password').fill(password)
                    page.locator('#password_confirm').fill(password)
                    page.get_by_role('button', name='Create account', exact=True).click()
                    page.get_by_role('link', name='Set up your creator profile').click()
                    page.locator('#display-name').fill('Browser creator')
                    page.locator('#bio').fill('Temporary browser fixture for creator onboarding.')
                    page.locator('#link-instagram').fill('https://www.instagram.com/browser_creator')
                    page.locator('#published').check()
                    page.get_by_role('button', name='Save profile').click()
                    assert page.get_by_role('status').inner_text().startswith('Profile saved.')
                    page.get_by_role('link', name='View your public profile').first.click()
                    assert page.get_by_role('heading', level=1).inner_text().startswith('Browser creator')
                    page.screenshot(path=str(EVIDENCE / 'profile-desktop.png'), full_page=True)
                    assert page.locator('[data-copy-share]').is_visible()
                    context.grant_permissions(['clipboard-read', 'clipboard-write'])
                    page.locator('[data-copy-share]').click()
                    expect(page.get_by_role('status')).to_have_text('Profile link copied.')
                    for width in (390, 320):
                        page.set_viewport_size({'width':width,'height':844})
                        for path in ('/','/creators','/platforms/twitch','/creators/browser_creator','/account/profile','/account','/train'):
                            page.goto(base + path, wait_until='networkidle')
                            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), (width, path)
                        page.goto(base, wait_until='networkidle')
                        page.screenshot(path=str(EVIDENCE / f'home-mobile-{width}.png'), full_page=True)
                    nojs = browser.new_context(java_script_enabled=False, viewport={'width':390,'height':844})
                    tab = nojs.new_page();tab.goto(base+'/creators/browser_creator')
                    assert tab.get_by_role('heading', level=1).inner_text().startswith('Browser creator')
                    assert tab.locator('a[href="/go/browser_creator/instagram"]').count() == 1
                    browser.close()
                assert not browser_errors, browser_errors
                report['checks'].append('Chromium desktop and 390/320px: signup → account → editor → publish → public profile, clipboard, responsive layouts, no-JS public profile')
                # Concurrent reads on one local worker: diagnostic only, not an overflow-capacity claim.
                async def measure():
                    semaphore=asyncio.Semaphore(12)
                    async with httpx.AsyncClient(base_url=base, timeout=20) as ac:
                        async def hit(i):
                            async with semaphore:
                                start=time.perf_counter();res=await ac.get(('/', '/creators', '/platforms/twitch')[i%3])
                                assert res.status_code==200
                                return (time.perf_counter()-start)*1000
                        start=time.perf_counter();times=await asyncio.gather(*(hit(i) for i in range(90)))
                        return times,time.perf_counter()-start
                times, elapsed=asyncio.run(measure());times.sort()
                report['local_read_probe']={'requests':90,'concurrency':12,'duration_seconds':round(elapsed,3),
                    'requests_per_second':round(90/elapsed,2),'p50_ms':round(statistics.median(times),2),
                    'p95_ms':round(times[math.ceil(len(times)*.95)-1],2),'p99_ms':round(times[-1],2),
                    'scope':'one local uvicorn worker; two fixture profiles; no external APIs or TLS; not production capacity'}
                metrics=client.get('/api/growth',headers={'Authorization':'Bearer '+env['ADMIN_SECRET']})
                assert metrics.status_code==200
                report['aggregate_counts']=metrics.json()
                assert client.post('/account/profile',data={**payload,'published':''}).status_code==303
                assert client.get('/creators/fixture_creator').status_code==404
                assert client.get('/go/fixture_creator/twitch').status_code==404
                report['checks'].append('Unpublish removes public page and outbound route')
                # Redis loss must not take down core profile/discovery routes.
                processes[0].terminate();processes[0].wait(timeout=5)
                assert client.get('/train').status_code==503
                assert client.get('/creators').status_code==200
                assert client.get('/sitemap.xml').status_code==200
                report['checks'].append('Redis outage: train 503; public directory and sitemap stay 200')
                client.close()
                report['result']='PASS'
            finally:
                for proc in reversed(processes):
                    if proc.poll() is None:
                        proc.terminate()
                        try: proc.wait(timeout=10)
                        except subprocess.TimeoutExpired: proc.kill();proc.wait()
    report['environment']={'python':sys.version.split()[0], 'redis':subprocess.check_output(['redis-server','--version'],text=True).strip()}
    report['git_base']=subprocess.check_output(['git','rev-parse','main'],cwd=ROOT,text=True).strip()
    report['working_state']=subprocess.check_output(['git','status','--short'],cwd=ROOT,text=True).splitlines()
    (EVIDENCE/'integration.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    run()
