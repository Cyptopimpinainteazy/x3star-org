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
    assert "No creators on the Bigo train yet" in html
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


FOUNDER = {
    "nickname": "Star Account",
    "avatar": "",
    "is_live": False,
    "points": 5,
    "vip_until": 0,
    "ripple_count": 0,
}


async def seed_founder(fake, in_queue=False):
    await fake.set("user:bigo:founder1", json.dumps(FOUNDER))
    if in_queue:
        await fake.zadd("train:queue:bigo", {"founder1": 50})


def first_row(html):
    """The first row of the riders list."""
    listed = rider_list(html)
    return listed[: listed.index("</li>")]


def test_city_feed_pins_the_founder_first(city, fake_redis, monkeypatch):
    import main

    monkeypatch.setattr(main, "MAIN_BIGO_ID", "founder1")
    asyncio.run(seed_queue(fake_redis))
    asyncio.run(seed_founder(fake_redis))
    buildings = city.get("/api/city/data?app=bigo").json()["buildings"]
    assert [b["id"] for b in buildings] == ["founder1", "rider1", "evil1"]
    assert buildings[0]["rank"] == "00"
    assert buildings[0]["is_vip"] is True
    assert [b["rank"] for b in buildings[1:]] == [1, 2]


def test_city_page_lists_the_founder_first(city, fake_redis, monkeypatch):
    import main

    monkeypatch.setattr(main, "MAIN_BIGO_ID", "founder1")
    asyncio.run(seed_queue(fake_redis))
    asyncio.run(seed_founder(fake_redis))
    assert 'href="/u/bigo/founder1"' in first_row(city.get("/city").text)


def test_city_page_shows_the_founder_once_and_keeps_the_queue_ranks(
    city, fake_redis, monkeypatch
):
    import main

    monkeypatch.setattr(main, "MAIN_BIGO_ID", "founder1")
    asyncio.run(seed_queue(fake_redis))
    asyncio.run(seed_founder(fake_redis, in_queue=True))
    html = city.get("/city").text
    assert rider_list(html).count('href="/u/bigo/founder1"') == 1
    assert "#00" in first_row(html)  # the train's pinned rank, in the same column as the others
    assert "#2" in rider_list(html)


def test_city_page_puts_the_founder_first_in_the_scene_data(
    city, fake_redis, monkeypatch
):
    import main

    monkeypatch.setattr(main, "MAIN_BIGO_ID", "founder1")
    asyncio.run(seed_queue(fake_redis))
    asyncio.run(seed_founder(fake_redis))
    match = re.search(
        r'<script type="application/json" id="cityData">(.*?)</script>',
        city.get("/city").text,
        re.S,
    )
    buildings = json.loads(match.group(1))["buildings"]
    assert buildings[0]["id"] == "founder1"
    assert buildings[0]["rank"] == "00"


def test_city_feed_skips_the_founder_when_their_record_is_missing(
    city, fake_redis, monkeypatch
):
    import main

    monkeypatch.setattr(main, "MAIN_BIGO_ID", "founder1")
    asyncio.run(seed_queue(fake_redis))
    buildings = city.get("/api/city/data?app=bigo").json()["buildings"]
    assert [b["id"] for b in buildings] == ["rider1", "evil1"]


# ---- Plain-language city page: intro, kinds, places, home prompt, copy ----

PASSWORD = "correct horse battery"


def intro_block(html):
    """The first-visit intro, from its opening tag to its closing section."""
    start = html.index('id="cityIntro"')
    return html[start : html.index("</section>", start)]


def places_block(html):
    """The plain text list of places, from its opening tag to its closing list."""
    start = html.index('id="placeList"')
    return html[start : html.index("</ol>", start)]


def scene_data(html):
    match = re.search(r'<script type="application/json" id="cityData">(.*?)</script>', html, re.S)
    assert match, "the scene's data is missing from the page"
    return json.loads(match.group(1))


def test_city_intro_gives_three_plain_lines_and_a_way_out(city):
    intro = intro_block(city.get("/city").text)
    assert intro.count("<li") == 3
    assert "Each light is a place you can visit." in intro
    assert "Drag to look around." in intro
    assert "Click a tower to open that creator's card" in intro
    assert "Press Start the tour, below the heading, and you will visit each place in turn." in intro
    assert "Got it" in intro


def test_city_map_key_names_each_kind_with_its_letter(city):
    html = city.get("/city").text
    assert '<span class="kind-letter">C</span> Creators</li>' in html
    assert '<span class="kind-letter">D</span> Discover</li>' in html
    assert '<span class="kind-letter">P</span> Play</li>' in html
    assert "Chain" not in html
    assert "AI + Learn" not in html


def test_city_places_are_listed_as_plain_text(city):
    from city_places import CITY_PLACES

    listed = places_block(city.get("/city").text)
    for place in CITY_PLACES:
        assert place["name"] in listed
        assert place["purpose"] in listed
        assert f'href="{place["url"]}"' in listed


def test_city_says_that_positions_are_for_spacing(city):
    html = city.get("/city").text
    assert "Places other than Denver are spread out for spacing, not real locations." in html


def test_city_scene_data_holds_the_same_places_as_the_text_list(city):
    from city_places import CITY_PLACES

    places = scene_data(city.get("/city").text)["places"]
    assert [p["name"] for p in places] == [p["name"] for p in CITY_PLACES]
    assert all(p["letter"] and p["kind_name"] and p["purpose"] for p in places)


def test_every_place_has_a_known_kind_and_a_one_line_purpose():
    from city_places import CITY_KINDS, CITY_PLACES

    keys = {k["key"] for k in CITY_KINDS}
    letters = [k["letter"] for k in CITY_KINDS]
    assert len(set(letters)) == len(letters)
    for place in CITY_PLACES:
        assert place["kind"] in keys
        assert len(place["purpose"]) <= 72  # it has to fit on a label


def test_signed_out_home_asks_for_an_account(city):
    html = city.get("/city").text
    assert "Create an account to start your home" in html
    assert 'href="/login"' in html
    assert 'href="/signup"' in html
    assert 'id="homeTier"' not in html


def test_signed_in_home_keeps_the_tiers(city, db_path):
    import time

    from social import accounts
    from social.routes import SESSION_COOKIE

    now = int(time.time())
    account_id = accounts.create_account("ada_01", PASSWORD, now)
    city.cookies.set(SESSION_COOKIE, accounts.create_session(account_id, now))
    html = city.get("/city").text
    assert 'id="homeTier"' in html
    assert "Create an account to start your home" not in html


def test_first_screen_drops_the_bigo_jargon(city):
    html = city.get("/city").text
    assert "Riders in orbit" not in html
    assert "No riders in orbit yet" not in html
    assert "Enter orbit" not in html
    assert re.search(r"\bpts\b", html) is None
    assert "drag to look around" in html
    assert "drag to orbit" not in html
    assert "Top creators on the Bigo train" in html
    assert "No creators on the Bigo train yet. " in html
    assert "</a> to join." in html


def opening_tag(html, marker):
    """The opening tag around the first place the marker text appears."""
    end = html.index(marker)
    return html[html.rindex("<", 0, end) : html.index(">", end) + 1]


def test_city_marks_the_javascript_only_controls_for_no_js(city):
    """Without JavaScript there is no scene to fly over. The intro, the tour button and the
    eyebrow that tells you to drag carry a js-only class, and the no-js rules hide them."""
    html = city.get("/city").text
    assert "js-only" in opening_tag(html, 'id="cityIntro"')
    assert "js-only" in opening_tag(html, 'id="tourBtn"')
    assert "js-only" in opening_tag(html, "drag to look around")


def test_city_towers_are_built_once_the_buildings_arrive(city):
    """The rider list can arrive before the building slots that its towers stand on. The page
    applies the list at start, when there are no slots yet, so the building loader must apply
    the list it was last given. Otherwise the towers wait for the one-minute refresh."""
    html = city.get("/city").text
    loader = html[html.index('fetch("/static/geo/south-denver-buildings.json")'):]
    loader = loader[: loader.index(".catch(")]
    assert "applyRiders(latestRiders)" in loader
    assert "latestRiders = list" in html


def function_body(html, start_marker, end_marker):
    """The script between two markers, so a test can pin how one function is written."""
    body = html[html.index(start_marker):]
    return body[: body.index(end_marker)]


def test_city_card_is_brought_into_view_for_places_and_riders(city):
    """The card sits below the fold of the left column: at 1440 by 900 it starts at about y 990, so
    a click on a light or a tower opened a card nobody could see. Both paths reveal the card through
    one helper, which scrolls it into view."""
    html = city.get("/city").text
    reveal = function_body(html, "function revealCard() {", "function showCard(i) {")
    assert "placeCard.scrollIntoView(" in reveal
    assert "revealCard();" in function_body(html, "function showCard(i) {", "function hideCard()")
    assert "revealCard();" in function_body(html, "function showRiderCard(r) {", "function initWorld()")


def test_city_map_key_lets_clicks_through_except_on_its_chips(city):
    """On a wide screen the map key is a transparent box across the bottom right. It took clicks
    meant for the lights and labels behind it, so only its chips should take clicks."""
    html = city.get("/city").text
    assert re.search(r"\.filter-bar \{[^}]*pointer-events: none;[^}]*\}", html)
    assert re.search(r"\.filter-bar \.chip \{[^}]*pointer-events: auto;[^}]*\}", html)
