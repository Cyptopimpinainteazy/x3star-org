"""The city page lists the riders in orbit in its own HTML and escapes every rider name.

Written before the change: on the code as it stood, these fail because the page never
read the rider feed.
"""
import asyncio
import json
import re

import pytest

fakeredis_aioredis = pytest.importorskip("fakeredis.aioredis")

LIVE_RIDER = {
    "nickname": "Rider One",
    "avatar": "",
    "is_live": True,
    "points": 40,
    "vip_until": 0,
    "ripple_count": 2,
}
HOSTILE_RIDER = {
    "nickname": "<img src=x onerror=alert(1)>",
    "avatar": "",
    "is_live": False,
    "points": 10,
    "vip_until": 0,
    "ripple_count": 0,
}


async def seed_queue(fake):
    await fake.set("user:bigo:rider1", json.dumps(LIVE_RIDER))
    await fake.zadd("train:queue:bigo", {"rider1": 40})
    await fake.set("user:bigo:evil1", json.dumps(HOSTILE_RIDER))
    await fake.zadd("train:queue:bigo", {"evil1": 10})


@pytest.fixture()
def fake_redis(db_path, monkeypatch):
    import main

    fake = fakeredis_aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(main, "r", fake)
    return fake


@pytest.fixture()
def city(fake_redis):
    from fastapi.testclient import TestClient

    import main

    return TestClient(main.app, raise_server_exceptions=False)


def rider_list(html):
    """The riders list, from its opening tag to the end of its list."""
    start = html.index('id="riderList"')
    return html[start : html.index("</ol>", start)]


def test_city_page_lists_the_riders_in_orbit(city, fake_redis):
    asyncio.run(seed_queue(fake_redis))
    listed = rider_list(city.get("/city").text)
    assert "Rider One" in listed
    assert 'href="/u/bigo/rider1"' in listed


def test_city_page_escapes_rider_names_everywhere(city, fake_redis):
    asyncio.run(seed_queue(fake_redis))
    html = city.get("/city").text
    assert "<img" not in rider_list(html)
    assert "&lt;img" in rider_list(html)
    assert "<img src=x" not in html  # the embedded scene data is escaped too


def test_city_page_says_so_when_nobody_rides(city):
    html = city.get("/city").text
    assert 'id="riderEmpty"' in html
    assert "No riders in orbit yet" in html
    assert 'href="/u/bigo/' not in rider_list(html)


def test_city_page_embeds_the_scene_data_in_rank_order(city, fake_redis):
    asyncio.run(seed_queue(fake_redis))
    match = re.search(
        r'<script type="application/json" id="cityData">(.*?)</script>',
        city.get("/city").text,
        re.S,
    )
    assert match, "the scene's rider data is missing from the page"
    buildings = json.loads(match.group(1))["buildings"]
    assert [b["id"] for b in buildings] == ["rider1", "evil1"]


def test_city_page_still_renders_when_the_feed_fails(city, monkeypatch):
    import main

    async def broken_feed(app="bigo"):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(main, "get_city_map_data", broken_feed)
    response = city.get("/city")
    assert response.status_code == 200
    assert 'id="riderEmpty"' in response.text
