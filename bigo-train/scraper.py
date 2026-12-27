import json
import os
import random

import redis.asyncio as redis
from playwright.async_api import async_playwright

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)
RAW_PROXIES = [p.strip() for p in os.getenv("PROXY_LIST", "").split(",") if p.strip()]
CACHE_TTL_SEC = 900

BIGO_URL = "https://bigo.tv/{bigo_id}"
FALLBACK_AVATAR = "https://api.dicebear.com/9.x/bottts-neutral/svg?seed=bigo-{bigo_id}"
MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"


def fallback_avatar(bigo_id: str) -> str:
    return FALLBACK_AVATAR.format(bigo_id=bigo_id)


def get_random_proxy() -> dict | None:
    if not RAW_PROXIES:
        return None
    return {"server": random.choice(RAW_PROXIES)}


async def _new_bigo_page(p, bigo_id: str):
    """Launches a fresh browser page on a Bigo profile. Raises on any failure."""
    browser = await p.chromium.launch(headless=True, proxy=get_random_proxy())
    context = await browser.new_context(user_agent=MOBILE_UA)
    page = await context.new_page()
    await page.goto(BIGO_URL.format(bigo_id=bigo_id), wait_until="domcontentloaded", timeout=15000)
    return browser, page


async def fetch_bigo_profile(bigo_id: str, force_refresh: bool = False) -> dict:
    cache_key = f"scrape_cache:{bigo_id}"
    if not force_refresh:
        cached = await r.get(cache_key)
        if cached:
            return json.loads(cached)

    async with async_playwright() as p:
        browser = None
        try:
            browser, page = await _new_bigo_page(p, bigo_id)
            await page.wait_for_timeout(1500)

            title = await page.title()
            if "404" in title or not title:
                return {"exists": False}

            nickname = await page.locator('meta[property="og:title"]').get_attribute("content")
            avatar = await page.locator('meta[property="og:image"]').get_attribute("content")
            content = await page.content()
            is_live = "LIVE" in content or "living-icon" in content

            result = {
                "exists": True,
                "bigo_id": bigo_id,
                "nickname": nickname.split("-")[0].strip() if nickname else bigo_id,
                "avatar": avatar or fallback_avatar(bigo_id),
                "is_live": is_live,
            }
            await r.setex(cache_key, CACHE_TTL_SEC, json.dumps(result))
            return result
        except Exception as e:
            return {"exists": False, "error": str(e)}
        finally:
            if browser:
                await browser.close()


async def verify_bigo_bulletin_post(bigo_id: str, domain: str) -> bool:
    async with async_playwright() as p:
        browser = None
        try:
            browser, page = await _new_bigo_page(p, bigo_id)
            await page.wait_for_timeout(2000)

            posts_tab = page.locator("text=/Posts|Bar|Moments/i").first
            if await posts_tab.count() > 0:
                await posts_tab.click()
                await page.wait_for_timeout(1500)

            content = (await page.content()).lower()
            markers = ["bigofollowtrain", "bigorippletrain", domain.lower()]
            return any(m in content for m in markers)
        except Exception:
            return False
        finally:
            if browser:
                await browser.close()


def page_contains_marker(html: str, marker: str) -> bool:
    """Case-insensitive substring test. An empty marker never matches."""
    return bool(marker) and marker.lower() in html.lower()


async def find_marker_on_bigo_page(bigo_id: str, marker: str) -> bool:
    """True if `marker` (a one-time link code) appears on the public Bigo page.

    The Posts tab is opened first, as in verify_bigo_bulletin_post. Any error returns False.
    """
    if not marker:
        return False
    async with async_playwright() as p:
        browser = None
        try:
            browser, page = await _new_bigo_page(p, bigo_id)
            await page.wait_for_timeout(2000)

            posts_tab = page.locator("text=/Posts|Bar|Moments/i").first
            if await posts_tab.count() > 0:
                await posts_tab.click()
                await page.wait_for_timeout(1500)

            return page_contains_marker(await page.content(), marker)
        except Exception:
            return False
        finally:
            if browser:
                await browser.close()


async def check_bio_has_domain(bigo_id: str, domain: str) -> bool:
    async with async_playwright() as p:
        browser = None
        try:
            browser, page = await _new_bigo_page(p, bigo_id)
            await page.wait_for_timeout(1500)
            content = (await page.content()).lower()
            return domain.lower() in content
        except Exception:
            return False
        finally:
            if browser:
                await browser.close()
