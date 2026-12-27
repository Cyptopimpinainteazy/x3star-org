"""Bigo room scout: discovers small live rooms and drops X3·STAR invites.

Anti-spam guardrails: 18 rooms/hour ceiling, 14-day per-host cooldown, 45-110s
delays between rooms, and a 12-18s watch before each greeting. Requires
bigo_cookies.json (exported from a secondary Bigo account) to send chat.
"""
import asyncio
import json
import os
import random
import re

import redis.asyncio as redis
from playwright.async_api import async_playwright

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
RAW_PROXIES = [p.strip() for p in os.getenv("PROXY_LIST", "").split(",") if p.strip()]

MAX_ROOMS_PER_HOUR = 18
COOLDOWN_DAYS = 14
COOKIES_FILE = "bigo_cookies.json"

SPINTAX_TEMPLATES = [
    "{Nice|Awesome|Cool} stream. We listed your room on the free X3·STAR creator train at {domain} — hop on to grab follow-backs while live.",
    "{Love the vibe|Great stream} in here. Check out {domain} for free follow-backs and a custom Top 8 bio card.",
    "{W stream|Keep grinding}. Claim a free live spotlight slot on the X3·STAR train at {domain} to boost your followers.",
]

DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"


def render_spintax() -> str:
    msg = random.choice(SPINTAX_TEMPLATES).replace("{domain}", SITE_DOMAIN)
    while "{" in msg and "}" in msg:
        msg = re.sub(r"\{([^{}]+)\}", lambda m: random.choice(m.group(1).split("|")), msg)
    return msg


async def run_scout_cycle():
    if not os.path.exists(COOKIES_FILE):
        print(f"{COOKIES_FILE} not found. Export cookies from a secondary Bigo account first.")
        return

    proxy = {"server": random.choice(RAW_PROXIES)} if RAW_PROXIES else None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, proxy=proxy)
        context = await browser.new_context(user_agent=DESKTOP_UA)

        with open(COOKIES_FILE) as f:
            await context.add_cookies(json.load(f))

        page = await context.new_page()
        try:
            await page.goto("https://www.bigo.tv/", wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(3000)

            links = await page.locator('a[href^="/"]').evaluate_all(
                "els => els.map(e => ({ href: e.getAttribute('href'), text: e.innerText }))"
            )

            candidate_rooms = []
            for item in links:
                href = item.get("href", "") or ""
                text = item.get("text", "") or ""
                # Numeric Bigo room IDs with small viewer counts (1-15)
                if re.match(r"^/\d{5,15}$", href):
                    bigo_id = href.strip("/")
                    viewer_match = re.search(r"\b([1-9]|1[0-5])\b", text)
                    if viewer_match and not await r.exists(f"scouted:{bigo_id}"):
                        candidate_rooms.append(bigo_id)

            random.shuffle(candidate_rooms)
            sent_this_hour = int(await r.get("scout:hourly_count") or 0)

            for target_id in candidate_rooms:
                if sent_this_hour >= MAX_ROOMS_PER_HOUR:
                    print("Hourly scout limit reached. Resting.")
                    break

                await page.goto(f"https://bigo.tv/{target_id}", wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(random.randint(12000, 18000))

                chat_box = page.locator(
                    'input[placeholder*="Say"], textarea[placeholder*="Say"], input[class*="chat"]'
                ).first
                if await chat_box.count() > 0:
                    greeting = render_spintax()
                    await chat_box.fill(greeting)
                    await page.keyboard.press("Enter")

                    await r.setex(f"scouted:{target_id}", COOLDOWN_DAYS * 86400, "1")
                    pipe = r.pipeline()
                    pipe.incr("scout:hourly_count")
                    pipe.expire("scout:hourly_count", 3600)
                    await pipe.execute()

                    sent_this_hour += 1
                    print(f"Greeted {target_id}: {greeting}")

                await asyncio.sleep(random.randint(45, 110))
        except Exception as e:
            print(f"Scout cycle error: {e}")
        finally:
            await browser.close()


async def main():
    while True:
        await run_scout_cycle()
        await asyncio.sleep(600)  # Scan for fresh rooms every 10 minutes.


if __name__ == "__main__":
    asyncio.run(main())
