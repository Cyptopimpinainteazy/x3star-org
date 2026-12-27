import asyncio

import scraper


def test_marker_match_is_case_insensitive_and_never_matches_empty():
    assert scraper.page_contains_marker("<p>x3-abcd2345</p>", "X3-ABCD2345") is True
    assert scraper.page_contains_marker("<p>hello</p>", "X3-ABCD2345") is False
    assert scraper.page_contains_marker("<p>anything</p>", "") is False


def test_empty_marker_never_opens_a_browser():
    assert asyncio.run(scraper.find_marker_on_bigo_page("bigo.ada", "")) is False
