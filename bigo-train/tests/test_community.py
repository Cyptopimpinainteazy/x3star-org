"""Universal creator onboarding through HTTP, backed by a real disposable SQLite DB."""
import xml.etree.ElementTree as ET

from test_routes import signup


def publish(client, **changes):
    data = {
        "display_name": "Ada on air", "bio": "Games, art and good conversations.",
        "topic": "Gaming", "link_twitch": "https://www.twitch.tv/ada",
        "link_youtube": "https://www.youtube.com/@ada", "published": "1",
    }
    data.update(changes)
    return client.post("/account/profile", data=data, follow_redirects=False)


def test_non_bigo_creator_can_publish_discover_share_and_unpublish(client):
    signup(client)
    assert client.get("/account/profile").status_code == 200
    assert publish(client).status_code == 303
    profile = client.get("/creators/ada_01")
    assert profile.status_code == 200
    assert "Ada on air" in profile.text and "Games, art" in profile.text
    assert '/go/ada_01/twitch' in profile.text
    assert 'https://example.test/creators/ada_01' in profile.text
    assert 'rel="canonical"' in profile.text and 'property="og:title"' in profile.text
    assert "Ada on air" in client.get("/creators?platform=twitch&q=Ada&topic=Gaming").text
    assert "Ada on air" not in client.get("/creators?platform=tiktok").text
    go = client.get("/go/ada_01/twitch", follow_redirects=False)
    assert go.status_code == 303 and go.headers['location'] == 'https://www.twitch.tv/ada'
    assert publish(client, published="").status_code == 303
    assert client.get("/creators/ada_01").status_code == 404
    assert client.get("/go/ada_01/twitch", follow_redirects=False).status_code == 404
    assert "Ada on air" not in client.get("/creators").text


def test_profile_writes_require_session_and_same_origin(client):
    assert publish(client).status_code == 401
    signup(client)
    assert client.post('/account/profile', data={}, headers={'Origin': 'https://evil.test'}).status_code == 403
    publish(client)
    client.post('/logout')
    signup(client, username='other_user')
    publish(client, display_name='Other creator')
    assert 'Ada on air' in client.get('/creators/ada_01').text
    assert 'Other creator' in client.get('/creators/other_user').text


def test_profile_validates_links_and_requires_content_before_publishing(client):
    signup(client)
    for url in ('javascript:alert(1)', 'http://twitch.tv/ada', 'https://twitch.tv.evil.test/ada',
                'https://evil.test', 'https://u:p@twitch.tv/ada', 'https://twitch.tv:444/ada'):
        result = publish(client, link_twitch=url)
        assert result.status_code == 400, url
        assert client.get('/creators/ada_01').status_code == 404
    assert publish(client, link_twitch='', link_youtube='').status_code == 400
    assert publish(client, display_name='x' * 61).status_code == 400
    assert publish(client, bio='x' * 321).status_code == 400
    assert publish(client, topic='Invented topic').status_code == 400


def test_profile_escapes_user_content_and_draft_is_private(client):
    signup(client)
    assert publish(client, display_name='<script>alert(1)</script>', published='').status_code == 303
    assert client.get('/creators/ada_01').status_code == 404
    assert client.get('/go/ada_01/twitch', follow_redirects=False).status_code == 404
    publish(client, display_name='<script>alert(1)</script>')
    html = client.get('/creators/ada_01').text
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html


def test_public_discovery_does_not_need_redis(client):
    for path in ('/', '/creators', '/platforms', '/platforms/tiktok', '/robots.txt', '/sitemap.xml'):
        assert client.get(path).status_code == 200, path
    assert client.get('/platforms/unknown').status_code == 404
    assert client.get('/creators?platform=unknown').status_code == 400
    assert client.get('/creators?page=0').status_code == 422
    assert client.get('/creators?page=10001').status_code == 422
    assert 'Your people.' in client.get('/').text


def test_sitemap_only_includes_published_profiles_and_trusted_origin(client):
    signup(client)
    publish(client)
    result = client.get('/sitemap.xml', headers={'Host': 'evil.test'})
    root = ET.fromstring(result.text)
    locations = [x.text for x in root.findall('{*}url/{*}loc')]
    assert 'https://example.test/creators/ada_01' in locations
    assert 'https://example.test/platforms/tiktok' in locations
    assert not any('evil.test' in x or '/account' in x or '/u/bigo:' in x for x in locations)
    publish(client, published='')
    assert '/creators/ada_01' not in client.get('/sitemap.xml').text


def test_growth_counts_actual_signup_publish_and_outbound_requests(client):
    client.get('/?utm_source=tiktok')
    signup(client)
    publish(client)
    client.get('/go/ada_01/twitch', follow_redirects=False)
    assert client.get('/api/growth').status_code == 403
    result = client.get('/api/growth', headers={'Authorization': 'Bearer test-admin-secret-0123456789'})
    assert result.status_code == 200
    rows = result.json()['counters']
    for event in ('arrival', 'signup', 'publish', 'outbound'):
        assert any(row['event'] == event and row['source'] == 'tiktok' and row['count'] == 1 for row in rows)
    assert all('ip' not in row and 'username' not in row for row in rows)


def test_platform_landing_filters_and_empty_results(client):
    signup(client)
    publish(client)
    assert 'Ada on air' in client.get('/platforms/twitch?q=Ada&topic=Gaming').text
    assert 'Ada on air' not in client.get('/platforms/twitch?q=unrelated').text
    assert 'Ada on air' not in client.get('/platforms/twitch?topic=Education').text
    assert 'noindex' in client.get('/platforms/twitch?q=Ada').text
    assert client.get('/platforms/twitch?topic=madeup').status_code == 400


def test_bad_update_preserves_previous_public_profile(client):
    signup(client)
    publish(client)
    assert publish(client, display_name='Changed', link_twitch='https://evil.test/a').status_code == 400
    assert 'Ada on air' in client.get('/creators/ada_01').text
    assert 'Changed' not in client.get('/creators/ada_01').text
    # SQLite LIKE wildcards in user input must be treated literally.
    assert 'Ada on air' not in client.get('/creators?q=%25').text
    assert 'Ada on air' in client.get('/creators?q=_').text  # username contains one underscore
    assert 'Ada on air' not in client.get('/creators?q=__').text


def test_directory_pagination_and_redis_failure_are_useful(client):
    from social import accounts, community
    for i in range(13):
        account = {'id': accounts.create_account(f'creator_{i}', 'password-for-tests', 1)}
        community.save_profile(account, {'display_name': f'Creator {i}', 'bio': 'Hello there',
            'topic': 'Gaming', 'published': True}, {'twitch': f'https://twitch.tv/creator{i}'})
    page1 = client.get('/creators').text
    assert 'Next' in page1 and 'Creator 12' in page1 and 'Creator 0<' not in page1
    assert 'Creator 0' in client.get('/creators?page=2').text
    train = client.get('/train')
    assert train.status_code == 503 and 'Creator profiles and discovery are still open.' in train.text
    assert client.get('/?app=poppo', follow_redirects=False).headers['location'] == '/platforms/poppo'
