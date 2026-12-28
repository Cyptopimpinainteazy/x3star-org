"""Personal subscriptions and participant-scoped native X3 messaging."""
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import HTTPException
from social import db

SOURCE_LIMIT = 30
HANDLE = re.compile(r'(?=.{3,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z][a-zA-Z0-9-]*$')


def _not_found():
    raise HTTPException(404, 'Conversation not found.')


def _thread(conn, account_id: int, thread_id: int):
    row = conn.execute('SELECT * FROM inbox_threads WHERE id=? AND (account_low=? OR account_high=?)',
                       (thread_id, account_id, account_id)).fetchone()
    if row is None:
        _not_found()
    return row


def _blocked(conn, one: int, two: int) -> bool:
    return conn.execute('SELECT 1 FROM inbox_blocks WHERE (blocker_id=? AND blocked_id=?) '
                        'OR (blocker_id=? AND blocked_id=?)', (one, two, two, one)).fetchone() is not None


def start_thread(account_id: int, username: str) -> dict:
    username = username.strip().lower()
    with db.transaction() as conn:
        conn.execute('BEGIN IMMEDIATE')
        other = conn.execute('SELECT a.id FROM accounts a JOIN creator_profiles p ON p.account_id=a.id '
                             'WHERE a.username=? AND p.published=1', (username,)).fetchone()
        if other is None:
            raise HTTPException(404, 'Publish a creator profile to receive new conversations.')
        other_id = other['id']
        if account_id == other_id:
            raise HTTPException(400, 'Choose another creator.')
        if _blocked(conn, account_id, other_id):
            raise HTTPException(403, 'Messaging is unavailable for this conversation.')
        low, high = sorted((account_id, other_id))
        conn.execute('INSERT INTO inbox_threads(account_low,account_high,created_at) VALUES(?,?,?) '
                     'ON CONFLICT(account_low,account_high) DO NOTHING', (low, high, int(time.time())))
        row = conn.execute('SELECT id FROM inbox_threads WHERE account_low=? AND account_high=?', (low, high)).fetchone()
        return {'id': row['id'], 'username': username, 'provider': 'x3'}


def list_threads(account_id: int) -> list[dict]:
    with db.transaction() as conn:
        rows = conn.execute('''
            SELECT t.id, a.username, COALESCE(p.display_name,a.username) AS title,
              (SELECT body FROM inbox_messages WHERE thread_id=t.id ORDER BY id DESC LIMIT 1) AS last_message,
              (SELECT MAX(id) FROM inbox_messages WHERE thread_id=t.id) AS last_message_id,
              COALESCE((SELECT MAX(created_at) FROM inbox_messages WHERE thread_id=t.id),t.created_at) AS updated_at,
              (SELECT COUNT(*) FROM inbox_messages m WHERE m.thread_id=t.id AND m.sender_id != ?
                AND m.id>COALESCE(r.last_id,0)) AS unread_count,
              EXISTS(SELECT 1 FROM inbox_blocks b WHERE (b.blocker_id=? AND b.blocked_id=a.id)
                OR (b.blocker_id=a.id AND b.blocked_id=?)) AS blocked
            FROM inbox_threads t JOIN accounts a ON a.id=CASE WHEN t.account_low=? THEN t.account_high ELSE t.account_low END
            LEFT JOIN creator_profiles p ON p.account_id=a.id
            LEFT JOIN inbox_reads r ON r.thread_id=t.id AND r.account_id=?
            WHERE t.account_low=? OR t.account_high=?
            ORDER BY COALESCE(last_message_id,0) DESC,t.id DESC LIMIT 50
        ''', (account_id,)*7).fetchall()
        return [{**dict(row), 'provider': 'x3'} for row in rows]


def _message(row, account_id: int) -> dict:
    return {'id': row['id'], 'text': row['body'], 'author': row['username'],
            'created_at': row['created_at'], 'is_mine': row['sender_id'] == account_id}


def messages(account_id: int, thread_id: int, before: int = 0) -> dict:
    with db.transaction() as conn:
        thread = _thread(conn, account_id, thread_id)
        rows = conn.execute('SELECT m.*,a.username FROM inbox_messages m JOIN accounts a ON a.id=m.sender_id '
                            'WHERE m.thread_id=?' + (' AND m.id<?' if before else '') + ' ORDER BY m.id DESC LIMIT 51',
                            (thread_id, before) if before else (thread_id,)).fetchall()
        has_more = len(rows) > 50
        rows = rows[:50]
        other_id = thread['account_high'] if thread['account_low'] == account_id else thread['account_low']
        other = conn.execute('SELECT username FROM accounts WHERE id=?', (other_id,)).fetchone()
        return {'messages': [_message(row, account_id) for row in reversed(rows)],
                'next_before': rows[-1]['id'] if has_more else None,
                'blocked': _blocked(conn, account_id, other_id),
                'blocked_by_me': conn.execute('SELECT 1 FROM inbox_blocks WHERE blocker_id=? AND blocked_id=?', (account_id, other_id)).fetchone() is not None,
                'username': other['username']}


def send_message(account_id: int, thread_id: int, text: str, nonce: str) -> dict:
    text = text.strip()
    if not text or len(text) > 4000 or '\x00' in text:
        raise HTTPException(400, 'Write a message from 1 to 4,000 characters.')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}', nonce):
        raise HTTPException(400, 'A valid message request ID is required.')
    now = int(time.time())
    with db.transaction() as conn:
        conn.execute('BEGIN IMMEDIATE')
        thread = _thread(conn, account_id, thread_id)
        other = thread['account_high'] if thread['account_low'] == account_id else thread['account_low']
        if _blocked(conn, account_id, other):
            raise HTTPException(403, 'Messaging is unavailable for this conversation.')
        previous = conn.execute('SELECT m.*,a.username FROM inbox_messages m JOIN accounts a ON a.id=m.sender_id '
                                'WHERE thread_id=? AND sender_id=? AND nonce=?', (thread_id, account_id, nonce)).fetchone()
        if previous:
            if previous['body'] != text:
                raise HTTPException(409, 'This request ID was already used for a different message.')
            return _message(previous, account_id)
        recent = conn.execute('SELECT COUNT(*) FROM inbox_messages WHERE sender_id=? AND created_at>=?',
                              (account_id, now-60)).fetchone()[0]
        if recent >= 60:
            raise HTTPException(429, 'Too many messages. Please wait a minute.')
        cur = conn.execute('INSERT INTO inbox_messages(thread_id,sender_id,body,nonce,created_at) VALUES(?,?,?,?,?)',
                           (thread_id, account_id, text, nonce, now))
        row = conn.execute('SELECT m.*,a.username FROM inbox_messages m JOIN accounts a ON a.id=m.sender_id WHERE m.id=?',
                           (cur.lastrowid,)).fetchone()
        return _message(row, account_id)


def mark_read(account_id: int, thread_id: int, last_id: int) -> None:
    with db.transaction() as conn:
        conn.execute('BEGIN IMMEDIATE')
        _thread(conn, account_id, thread_id)
        last_id = max(0, min(last_id, conn.execute('SELECT COALESCE(MAX(id),0) FROM inbox_messages WHERE thread_id=?',
                                                 (thread_id,)).fetchone()[0]))
        conn.execute('INSERT INTO inbox_reads(thread_id,account_id,last_id) VALUES(?,?,?) '
                     'ON CONFLICT(thread_id,account_id) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)',
                     (thread_id, account_id, last_id))


def set_block(account_id: int, username: str, blocked: bool) -> None:
    with db.transaction() as conn:
        conn.execute('BEGIN IMMEDIATE')
        other = conn.execute('SELECT id FROM accounts WHERE username=?', (username.strip().lower(),)).fetchone()
        if other is None or other['id'] == account_id:
            raise HTTPException(404, 'Creator not found.')
        if blocked:
            conn.execute('INSERT OR IGNORE INTO inbox_blocks(blocker_id,blocked_id) VALUES(?,?)', (account_id, other['id']))
        else:
            conn.execute('DELETE FROM inbox_blocks WHERE blocker_id=? AND blocked_id=?', (account_id, other['id']))


def normalize_source(platform: str, value: str) -> tuple[str, str]:
    value = value.strip()
    if len(value) > 500 or any(ord(c) <= 32 for c in value) or '\\' in value:
        raise HTTPException(400, 'Use a public platform URL or handle, up to 500 characters.')
    if value.startswith('https://'):
        try:
            urlsplit(value)
        except ValueError as exc:
            raise HTTPException(400, 'Invalid platform URL.') from exc
    if platform == 'bluesky':
        if value.startswith('https://'):
            parts = urlsplit(value)
            if parts.netloc != 'bsky.app' or not parts.path.startswith('/profile/'):
                raise HTTPException(400, 'Use a Bluesky handle or a bsky.app profile URL.')
            value = parts.path.removeprefix('/profile/').strip('/')
        if not HANDLE.fullmatch(value):
            raise HTTPException(400, 'Use a public Bluesky handle such as yourname.bsky.social.')
        value = value.lower()
        return value, 'https://bsky.app/profile/' + value
    if platform == 'twitch':
        if value.startswith('https://'):
            parts = urlsplit(value)
            if parts.netloc not in ('twitch.tv','www.twitch.tv'):
                raise HTTPException(400, 'Use a twitch.tv channel URL.')
            value = parts.path.strip('/')
        if not re.fullmatch('[A-Za-z0-9_]{3,25}',value):
            raise HTTPException(400, 'Use a Twitch channel name.')
        return value.lower(), 'https://www.twitch.tv/' + value.lower()
    if platform == 'youtube':
        try:
            parts = urlsplit(value)
        except ValueError as exc:
            raise HTTPException(400, 'Invalid video URL.') from exc
        if parts.scheme != 'https' or parts.netloc not in ('youtube.com','www.youtube.com','youtu.be','www.youtu.be'):
            raise HTTPException(400, 'Use a public HTTPS YouTube video URL.')
        if parts.netloc.endswith('youtu.be'):
            video = parts.path.strip('/')
        elif parts.path == '/watch':
            video = parse_qs(parts.query).get('v',[''])[0]
        elif parts.path.startswith(('/shorts/','/live/')):
            video = parts.path.split('/')[-1]
        else:
            video = ''
        if not re.fullmatch('[A-Za-z0-9_-]{11}', video):
            raise HTTPException(400, 'Link directly to a YouTube video, Short or livestream.')
        return video, 'https://www.youtube.com/watch?' + urlencode({'v':video})
    raise HTTPException(400, 'Choose Bluesky, YouTube or Twitch for a web workspace source.')


def hydrate_source(row, hostname: str) -> dict:
    item = dict(row)
    platform, value = item['platform'], item['identifier']
    if platform == 'bluesky':
        item['url'] = 'https://bsky.app/profile/' + value
    elif platform == 'youtube':
        item['url'] = 'https://www.youtube.com/watch?' + urlencode({'v':value})
        item['embed_url'] = 'https://www.youtube-nocookie.com/embed/' + value + '?autoplay=0'
    elif platform == 'twitch':
        item['url'] = 'https://www.twitch.tv/' + value
        item['embed_url'] = 'https://player.twitch.tv/?' + urlencode({'channel':value,'parent':hostname,'autoplay':'false'})
        item['chat_url'] = 'https://www.twitch.tv/embed/' + value + '/chat?' + urlencode({'parent':hostname})
    item.pop('account_id',None)
    return item


def sources(account_id: int, hostname: str) -> list[dict]:
    with db.transaction() as conn:
        rows = conn.execute('SELECT * FROM workspace_sources WHERE account_id=? ORDER BY id DESC LIMIT ?',
                            (account_id, SOURCE_LIMIT)).fetchall()
        return [hydrate_source(row,hostname) for row in rows]


def add_source(account_id: int, platform: str, value: str, label: str, hostname: str) -> dict:
    identifier, _ = normalize_source(platform, value)
    label = label.strip() or identifier
    if len(label) > 80:
        raise HTTPException(400, 'Source names must be at most 80 characters.')
    with db.transaction() as conn:
        conn.execute('BEGIN IMMEDIATE')
        old = conn.execute('SELECT id FROM workspace_sources WHERE account_id=? AND platform=? AND identifier=?',
                           (account_id,platform,identifier)).fetchone()
        if old is None and conn.execute('SELECT COUNT(*) FROM workspace_sources WHERE account_id=?',(account_id,)).fetchone()[0]>=SOURCE_LIMIT:
            raise HTTPException(400, f'Your workspace holds up to {SOURCE_LIMIT} saved sources.')
        conn.execute('INSERT INTO workspace_sources(account_id,platform,identifier,label,created_at) VALUES(?,?,?,?,?) '
                     'ON CONFLICT(account_id,platform,identifier) DO UPDATE SET label=excluded.label',
                     (account_id,platform,identifier,label,int(time.time())))
        row = conn.execute('SELECT * FROM workspace_sources WHERE account_id=? AND platform=? AND identifier=?',
                           (account_id,platform,identifier)).fetchone()
        return hydrate_source(row,hostname)


def remove_source(account_id: int, source_id: int) -> None:
    with db.transaction() as conn:
        cur=conn.execute('DELETE FROM workspace_sources WHERE id=? AND account_id=?',(source_id,account_id))
        if cur.rowcount == 0:
            raise HTTPException(404,'Source not found.')
