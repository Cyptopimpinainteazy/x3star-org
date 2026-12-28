"""Public discovery and account-owned publishing, independent of the train's Redis."""
import hmac
import logging
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from starlette.concurrency import run_in_threadpool

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from social import community, site_social
from social.catalog import PLATFORMS, TOPICS
from social.guard import require_account
from social.routes import SECURE_COOKIES, current_account

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / 'templates'))
SITE_DOMAIN = os.getenv('SITE_DOMAIN', 'x3star.net')
SITE_URL = 'https://' + SITE_DOMAIN
logger = logging.getLogger(__name__)


def request_source(request: Request) -> str:
    return community.source_name(request.query_params.get('utm_source') or request.cookies.get('x3_source'))


def count_event(request: Request, event: str, platform: str = '') -> None:
    # Acquisition telemetry cannot prevent a signup, redirect or publication.
    try:
        community.record_event(event, request_source(request), platform)
    except sqlite3.Error:
        logger.warning('Acquisition counter unavailable')


def render(request: Request, template: str, title: str, description: str, *, path: str | None = None,
           status: int = 200, **context):
    response = templates.TemplateResponse(request, template, {
        'page_title': title + ' | X3·STAR', 'description': description,
        'canonical': SITE_URL + (path or request.url.path), 'site_url': SITE_URL,
        'platforms': PLATFORMS, 'topics': TOPICS, 'account': current_account(request),
        **context,
    }, status_code=status)
    response.headers['Cache-Control'] = 'private, no-cache'
    return response


def home(request: Request):
    creators, total = community.discover()
    return render(request, 'home.html', 'A home for creators across platforms',
                  'Discover creators, bring your channels together, and share one public profile across your communities.',
                  path='/', featured=creators[:6], total=total)


@router.get('/creators', response_class=HTMLResponse)
def directory(request: Request, platform: str = '', q: str = Query('', max_length=80),
              topic: str = '', page: int = Query(1, ge=1, le=10000)):
    if platform and platform not in PLATFORMS:
        raise HTTPException(400, 'Choose a supported platform.')
    if topic and topic not in TOPICS:
        raise HTTPException(400, 'Choose a topic from the list.')
    creators, total = community.discover(platform=platform, q=q.strip(), topic=topic, page=page)
    # Platform directories have their own useful canonical page; search results do not need indexing.
    canonical = '/platforms/' + platform if platform else '/creators'
    if page > 1:
        canonical += '?' + urlencode({'page': page})
    return render(request, 'creators.html', 'Discover creators',
                  'Find creators by platform, topic or name. Explore their work and choose where to connect.',
                  path=canonical, creators=creators, total=total, platform=platform, q=q, topic=topic,
                  page=page, has_next=page * community.PAGE_SIZE < total, platform_meta=None,
                  mode='directory', noindex=bool(q or topic))


@router.get('/platforms', response_class=HTMLResponse)
def platforms_page(request: Request):
    return render(request, 'creators.html', 'Explore creator platforms',
                  'Find creators across live streaming, video, social and community platforms.',
                  creators=[], total=0, platform='', q='', topic='', page=1, has_next=False,
                  platform_meta=None, mode='platforms')


@router.get('/social', response_class=HTMLResponse)
def social_page(request: Request):
    return render(request, 'social.html', 'Follow X3·STAR on social media',
                  'Official X3·STAR social media pages: X, Telegram, Discord, Bluesky, Mastodon, '
                  'Facebook, Instagram, TikTok and YouTube.', channels=site_social.channels())


@router.get('/platforms/{platform}', response_class=HTMLResponse)
def platform_page(request: Request, platform: str, page: int = Query(1, ge=1, le=10000),
                  q: str = Query('', max_length=80), topic: str = ''):
    if platform not in PLATFORMS:
        raise HTTPException(404, 'Platform not found.')
    if topic and topic not in TOPICS:
        raise HTTPException(400, 'Choose a topic from the list.')
    creators, total = community.discover(platform=platform, q=q.strip(), topic=topic, page=page)
    meta = PLATFORMS[platform]
    return render(request, 'creators.html', meta['name'] + ' creators', meta['prompt'],
                  path=f'/platforms/{platform}' + (f'?page={page}' if page > 1 else ''),
                  creators=creators, total=total, platform=platform, q=q, topic=topic, page=page,
                  has_next=page * community.PAGE_SIZE < total, platform_meta=meta, mode='directory',
                  noindex=bool(q or topic))


@router.get('/creators/{username}', response_class=HTMLResponse)
def creator_page(request: Request, username: str):
    creator = community.get_profile(username)
    if not creator:
        raise HTTPException(404, 'This creator profile is not published.')
    share_url = SITE_URL + '/creators/' + creator['username']
    tracked_share = share_url + '?utm_source=creator_share&utm_medium=profile'
    viewer = current_account(request)
    return render(request, 'creator.html', creator['display_name'] + ' — creator profile', creator['bio'],
                  creator=creator, is_owner=bool(viewer and viewer['id'] == creator['account_id']),
                  share_url=share_url,
                  share_x='https://twitter.com/intent/tweet?' + urlencode({'text': 'Find my channels on X3·STAR', 'url': tracked_share}),
                  share_telegram='https://t.me/share/url?' + urlencode({'url': tracked_share, 'text': creator['display_name'] + ' on X3·STAR'}))


@router.get('/account/profile', response_class=HTMLResponse)
def edit_profile(request: Request, saved: bool = False):
    account = current_account(request)
    if not account:
        return RedirectResponse('/login', status_code=303)
    profile = community.get_profile(account['username'], include_draft=True) or community.empty_profile(account['username'])
    return render(request, 'edit_creator.html', 'Your creator profile', 'Edit your public creator profile.',
                  profile=profile, error=None, saved=saved, noindex=True)


@router.post('/account/profile')
async def update_profile(request: Request, account: dict = Depends(require_account)):
    form = await request.form(max_fields=40, max_files=0)
    # Bound values before processing or reflecting them. FastAPI also limits each form part.
    profile = {
        'username': account['username'], 'display_name': str(form.get('display_name', ''))[:1000],
        'bio': str(form.get('bio', ''))[:2000], 'topic': str(form.get('topic', ''))[:80],
        'published': form.get('published') == '1',
        'link_values': {p: str(form.get('link_' + p, ''))[:1000] for p in PLATFORMS},
    }
    try:
        await run_in_threadpool(community.save_profile, account, profile, profile['link_values'])
    except ValueError as exc:
        return await run_in_threadpool(render, request, 'edit_creator.html', 'Your creator profile',
                                       'Edit your public creator profile.', profile=profile, error=str(exc),
                                       saved=False, noindex=True, status=400)
    if profile['published']:
        await run_in_threadpool(count_event, request, 'publish')
    return RedirectResponse('/account/profile?saved=1', status_code=303)


@router.get('/go/{username}/{platform}')
def outbound(request: Request, username: str, platform: str):
    profile = community.get_profile(username)
    if not profile:
        raise HTTPException(404, 'Creator not found.')
    link = next((link for link in profile['links'] if link['platform'] == platform), None)
    if not link:
        raise HTTPException(404, 'Platform link not found.')
    # Revalidate stored data before redirecting, including records from older builds.
    try:
        url = community.validate_link(platform, link['url'])
    except ValueError:
        raise HTTPException(404, 'Platform link unavailable.')
    count_event(request, 'outbound', platform)
    return RedirectResponse(url, status_code=303, headers={'X-Robots-Tag': 'noindex', 'Cache-Control': 'no-store'})


@router.get('/api/growth')
def growth(request: Request):
    secret = os.getenv('ADMIN_SECRET', '')
    supplied = request.headers.get('authorization', '')
    if len(secret) < 16 or secret == 'change_me_admin' or not hmac.compare_digest(
            supplied.encode(), ('Bearer ' + secret).encode()):
        raise HTTPException(403, 'Admin authorization required.')
    from fastapi.responses import JSONResponse
    return JSONResponse({'measurement': 'Daily request counts, not unique users; 90-day retention.',
                         'counters': community.growth_report()}, headers={'Cache-Control': 'no-store'})


@router.get('/robots.txt')
def robots():
    return Response('User-agent: *\nAllow: /\nDisallow: /account\nDisallow: /admin\n'
                    'Disallow: /api/\nDisallow: /go/\nDisallow: /login\nDisallow: /signup\n'
                    f'Sitemap: {SITE_URL}/sitemap.xml\n', media_type='text/plain')


@router.get('/sitemap.xml')
def sitemap(page: int = Query(0, ge=0, le=10000)):
    # Chunk creator profiles into sitemaps of <=1,000 URLs. No Redis KEYS/full scans.
    if page:
        paths = ['/creators/' + name for name in community.sitemap_profiles(page)]
        tag = 'urlset'
        body = ''.join('<url><loc>' + escape(SITE_URL + path) + '</loc></url>' for path in paths)
    else:
        _, total = community.discover()
        paths = ['/', '/creators', '/platforms', '/social', '/city', '/scouts', '/contact']
        paths += ['/platforms/' + platform for platform in PLATFORMS]
        # A sitemap index points to the static sitemap plus profile chunks.
        if total > 1000:
            tag = 'sitemapindex'
            body = ''.join('<sitemap><loc>' + escape(SITE_URL + '/sitemap.xml?page=' + str(i))
                           + '</loc></sitemap>' for i in range(1, (total + 999) // 1000 + 1))
            body += '<sitemap><loc>' + SITE_URL + '/sitemap-static.xml</loc></sitemap>'
        else:
            tag = 'urlset'
            paths += ['/creators/' + name for name in community.sitemap_profiles()]
            body = ''.join('<url><loc>' + escape(SITE_URL + path) + '</loc></url>' for path in paths)
    return Response('<?xml version="1.0" encoding="UTF-8"?><' + tag
                    + ' xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + body + '</' + tag + '>',
                    media_type='application/xml')


@router.get('/sitemap-static.xml')
def static_sitemap():
    paths = ['/', '/creators', '/platforms', '/social', '/city', '/scouts', '/contact']
    paths += ['/platforms/' + p for p in PLATFORMS]
    body = ''.join('<url><loc>' + escape(SITE_URL + path) + '</loc></url>' for path in paths)
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    + body + '</urlset>', media_type='application/xml')


async def acquisition_middleware(request: Request, call_next):
    # Lets the shared menu show the signed-in account name on every page.
    request.state.account = current_account(request)
    response = await call_next(request)
    if request.method == 'GET' and response.status_code == 200 and 'utm_source' in request.query_params:
        if request.url.path == '/' or request.url.path.startswith(('/platforms/', '/creators/')):
            await run_in_threadpool(count_event, request, 'arrival')
            response.set_cookie('x3_source', request_source(request), max_age=7*86400,
                                httponly=True, samesite='lax', secure=SECURE_COOKIES)
    if request.method == 'POST' and request.url.path == '/signup' and response.status_code == 303:
        await run_in_threadpool(count_event, request, 'signup')
    # Private pages must not appear in search or shared caches, including old templates.
    if request.url.path.startswith(('/account', '/admin', '/api/', '/workspace')) or request.url.path in ('/login', '/signup'):
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        response.headers['Cache-Control'] = 'no-store'
    return response


def train_unavailable(request: Request):
    response = render(request, 'train_unavailable.html', 'Bigo train temporarily unavailable',
                      'The Bigo queue is temporarily unavailable. Creator profiles and discovery are still open.',
                      status=503, noindex=True)
    response.headers['Retry-After'] = '60'
    return response
