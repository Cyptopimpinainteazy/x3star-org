"""Account-owned creator profiles, directory queries, and aggregate acquisition counts."""
import time
from urllib.parse import urlsplit, urlunsplit

from social import db
from social.catalog import PLATFORMS, TOPICS

PAGE_SIZE = 12
SOURCES = frozenset(PLATFORMS) | {'direct', 'search', 'creator_share', 'other'}
EVENTS = {'arrival', 'signup', 'publish', 'outbound'}


def source_name(value: str | None) -> str:
    value = (value or 'direct').lower()
    return value if value in SOURCES else 'other'


def validate_link(platform: str, value: str) -> str:
    value = value.strip()
    if len(value) > 500 or any(ord(c) <= 32 or ord(c) == 127 for c in value) or '\\' in value:
        raise ValueError('Use a public HTTPS profile URL, without spaces, up to 500 characters.')
    try:
        parts = urlsplit(value)
        host = parts.hostname or ''
        port = parts.port
    except ValueError as exc:
        raise ValueError('That profile URL is invalid.') from exc
    allowed = PLATFORMS[platform]['hosts']
    if (parts.scheme != 'https' or parts.username or parts.password or port not in (None, 443)
            or host not in allowed + tuple('www.' + h for h in allowed)):
        raise ValueError(f"Use a public HTTPS URL on {PLATFORMS[platform]['name']}: {', '.join(allowed)}.")
    if not parts.path.strip('/'):
        raise ValueError('Link directly to your public profile or channel, rather than the platform homepage.')
    # Discard tracking queries and fragments. Never fetch user-supplied URLs on the server.
    return urlunsplit(('https', host, parts.path, '', ''))


def empty_profile(username: str) -> dict:
    return {'username': username, 'display_name': username, 'bio': '', 'topic': TOPICS[0],
            'published': False, 'links': [], 'link_values': {}}


def _hydrate(conn, rows) -> list[dict]:
    profiles = [dict(row) for row in rows]
    if not profiles:
        return []
    ids = [p['account_id'] for p in profiles]
    links = conn.execute(
        'SELECT account_id, platform, url FROM creator_links WHERE account_id IN ('
        + ','.join('?' for _ in ids) + ') ORDER BY platform', ids,
    ).fetchall()
    grouped = {i: [] for i in ids}
    for link in links:
        if link['platform'] in PLATFORMS:
            grouped[link['account_id']].append({**dict(link), 'name': PLATFORMS[link['platform']]['name']})
    for profile in profiles:
        profile['links'] = grouped[profile['account_id']]
        profile['link_values'] = {link['platform']: link['url'] for link in profile['links']}
    return profiles


def get_profile(username: str, *, include_draft: bool = False) -> dict | None:
    with db.transaction() as conn:
        rows = conn.execute(
            'SELECT p.*, a.username FROM creator_profiles p JOIN accounts a ON a.id=p.account_id '
            'WHERE a.username=?' + ('' if include_draft else ' AND p.published=1'), (username,),
        ).fetchall()
        profiles = _hydrate(conn, rows)
    return profiles[0] if profiles else None


def save_profile(account: dict, values: dict, links: dict) -> None:
    display_name = values['display_name'].strip()
    bio = values['bio'].strip()
    topic = values['topic']
    published = values['published']
    if not 1 <= len(display_name) <= 60:
        raise ValueError('Display name must be 1 to 60 characters.')
    if len(bio) > 320:
        raise ValueError('Bio must be at most 320 characters.')
    if topic not in TOPICS:
        raise ValueError('Choose a topic from the list.')
    clean_links = {platform: validate_link(platform, value) for platform, value in links.items() if value.strip()}
    if published and (not clean_links or not bio):
        raise ValueError('Add a bio and at least one public platform link before publishing.')
    with db.transaction() as conn:
        conn.execute(
            'INSERT INTO creator_profiles (account_id, display_name, bio, topic, published, updated_at) '
            'VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(account_id) DO UPDATE SET '
            'display_name=excluded.display_name, bio=excluded.bio, topic=excluded.topic, '
            'published=excluded.published, updated_at=excluded.updated_at',
            (account['id'], display_name, bio, topic, int(published), int(time.time())),
        )
        conn.execute('DELETE FROM creator_links WHERE account_id=?', (account['id'],))
        conn.executemany('INSERT INTO creator_links (account_id, platform, url) VALUES (?, ?, ?)',
                         [(account['id'], platform, url) for platform, url in clean_links.items()])


def discover(*, platform: str = '', q: str = '', topic: str = '', page: int = 1) -> tuple[list, int]:
    conditions = ['p.published=1']
    params = []
    if platform:
        conditions.append('EXISTS (SELECT 1 FROM creator_links l WHERE l.account_id=p.account_id AND l.platform=?)')
        params.append(platform)
    if topic:
        conditions.append('p.topic=?')
        params.append(topic)
    if q:
        # Treat search as literal text, including SQLite LIKE wildcards.
        escaped = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        conditions.append("(p.display_name LIKE ? ESCAPE '\\' OR a.username LIKE ? ESCAPE '\\' OR p.bio LIKE ? ESCAPE '\\')")
        params.extend(['%' + escaped + '%'] * 3)
    where = ' WHERE ' + ' AND '.join(conditions)
    tables = ' FROM creator_profiles p JOIN accounts a ON a.id=p.account_id'
    with db.transaction() as conn:
        total = conn.execute('SELECT COUNT(*)' + tables + where, params).fetchone()[0]
        rows = conn.execute(
            'SELECT p.*, a.username' + tables + where + ' ORDER BY p.account_id DESC LIMIT ? OFFSET ?',
            params + [PAGE_SIZE, (page - 1) * PAGE_SIZE],
        ).fetchall()
        return _hydrate(conn, rows), total


def record_event(event: str, source: str, platform: str = '') -> None:
    if event not in EVENTS or (platform and platform not in PLATFORMS):
        raise ValueError('Unknown growth event.')
    day = time.strftime('%Y-%m-%d', time.gmtime())
    with db.transaction() as conn:
        conn.execute('INSERT INTO growth_daily (day, event, source, platform, count) VALUES (?, ?, ?, ?, 1) '
                     'ON CONFLICT(day, event, source, platform) DO UPDATE SET count=count+1',
                     (day, event, source_name(source), platform))
        conn.execute("DELETE FROM growth_daily WHERE day < date('now', '-90 days')")


def growth_report() -> list[dict]:
    with db.transaction() as conn:
        return [dict(row) for row in conn.execute('SELECT * FROM growth_daily ORDER BY day DESC, event, source, platform')]


def sitemap_profiles(page: int = 1) -> list[str]:
    with db.transaction() as conn:
        return [row[0] for row in conn.execute(
            'SELECT a.username FROM creator_profiles p JOIN accounts a ON a.id=p.account_id '
            'WHERE p.published=1 ORDER BY p.account_id LIMIT 1000 OFFSET ?', ((page-1)*1000,),
        )]
