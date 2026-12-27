"""Facebook follow-train group auto-poster. Cookie-based login (fb_cookies.json
from a dedicated secondary account) + spintax captions. Run daily via cron:

0 19 * * * cd /path/to/bigo-train && docker compose exec -T worker python fb_group_poster.py >> backups/fb.log 2>&1
"""
import asyncio
import json
import os
import random
import re

from playwright.async_api import async_playwright

from daily_social_poster import build_daily_leaderboard_image

SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
FB_COOKIES_FILE = "fb_cookies.json"
FB_GROUP_URLS = [u.strip() for u in os.getenv("FB_GROUP_URLS", "").split(",") if u.strip()]
RAW_PROXIES = [p.strip() for p in os.getenv("PROXY_LIST", "").split(",") if p.strip()]

FB_SPINTAX = [
    "The X3·STAR creator train is live. Drop your Bigo ID in the comments and {hop on|board} the queue "
    "at https://{domain} for {real follow-backs|a Top 8 bio card|a free spotlight}.",
    "{Who is live on Bigo today?|Calling all Bigo streamers and gifters.} Ride the train free at "
    "https://{domain} and comment your ID below so everyone can follow back.",
    "Weekly family wars and the free creator spotlight are running at https://{domain}. "
    "{Join free|Get pinned} and comment your Bigo ID below for instant follow-backs.",
]

DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"


def render_fb_caption() -> str:
    msg = random.choice(FB_SPINTAX).replace("{domain}", SITE_DOMAIN)
    while "{" in msg and "}" in msg:
        msg = re.sub(r"\{([^{}]+)\}", lambda m: random.choice(m.group(1).split("|")), msg)
    return msg


async def post_to_fb_groups():
    if not os.path.exists(FB_COOKIES_FILE) or not FB_GROUP_URLS:
        print("Missing fb_cookies.json or FB_GROUP_URLS. Skipping Facebook post.")
        return

    img_bytes, _ = await build_daily_leaderboard_image()
    temp_img_path = "/tmp/x3star_fb_card.png"
    with open(temp_img_path, "wb") as f:
        f.write(img_bytes)

    proxy = {"server": random.choice(RAW_PROXIES)} if RAW_PROXIES else None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, proxy=proxy)
        context = await browser.new_context(user_agent=DESKTOP_UA, viewport={"width": 1280, "height": 900})

        with open(FB_COOKIES_FILE) as f:
            await context.add_cookies(json.load(f))

        page = await context.new_page()
        random.shuffle(FB_GROUP_URLS)

        for group_url in FB_GROUP_URLS:
            try:
                print(f"Visiting FB group: {group_url}")
                await page.goto(group_url, wait_until="domcontentloaded", timeout=25000)
                await page.wait_for_timeout(random.randint(4000, 7000))

                composer_trigger = page.locator(
                    'span:has-text("Write something"), div[role="button"]:has-text("Write something")'
                ).first
                if await composer_trigger.count() == 0:
                    print(f"Composer not found in {group_url} (check membership/cookies).")
                    continue

                await composer_trigger.click()
                await page.wait_for_timeout(random.randint(2000, 3500))

                file_input = page.locator('div[role="dialog"] input[type="file"]').first
                if await file_input.count() > 0:
                    await file_input.set_input_files(temp_img_path)
                    await page.wait_for_timeout(3000)

                textbox = page.locator('div[role="dialog"] div[contenteditable="true"]').first
                await textbox.click()
                caption = render_fb_caption()
                await page.keyboard.type(caption, delay=random.randint(25, 55))
                await page.wait_for_timeout(random.randint(2000, 4000))

                post_btn = page.locator(
                    'div[role="dialog"] div[aria-label="Post"], div[role="dialog"] span:has-text("Post")'
                ).last
                await post_btn.click()
                print(f"Posted to FB group: {group_url}")

                await asyncio.sleep(random.randint(60, 150))
            except Exception as e:
                print(f"FB group error ({group_url}): {e}")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(post_to_fb_groups())
