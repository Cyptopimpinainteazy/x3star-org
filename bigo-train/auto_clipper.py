"""Cuts a random 15s vertical highlight clip from ./videos/ and posts it to the
Bigo Bar feed via saved cookies (main_bigo_cookies.json). Cron, 3x daily:

0 11,16,21 * * * cd /path/to/bigo-train && docker compose exec -T worker python auto_clipper.py >> backups/clips.log 2>&1
"""
import asyncio
import json
import os
import random
import subprocess
from datetime import datetime, timezone

from playwright.async_api import async_playwright

SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
MAIN_BIGO_ID = os.getenv("MAIN_BIGO_ID", "")
MAIN_COOKIES_FILE = "main_bigo_cookies.json"
VIDEO_DIR = "./videos"
CLIPS_DIR = "./clips_out"

BAR_CAPTIONS = [
    f"Drop your Bigo ID below for instant follow-backs. Ride the 24/7 creator train at {SITE_DOMAIN} #BigoLive",
    f"Who wants a PK battle or a free VIP spotlight today? Link in bio: {SITE_DOMAIN} #BigoLive #LiveStream",
    f"Free VIP pins drop every 30 minutes. Check my bio link: {SITE_DOMAIN} #BigoLive",
]

DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"


def create_highlight_clip() -> str | None:
    """Cuts a random 15-second vertical clip with a call-to-action banner."""
    os.makedirs(CLIPS_DIR, exist_ok=True)
    if not os.path.isdir(VIDEO_DIR):
        return None
    mp4s = [os.path.join(VIDEO_DIR, f) for f in os.listdir(VIDEO_DIR) if f.endswith(".mp4")]
    if not mp4s:
        return None

    source_vid = random.choice(mp4s)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_clip = os.path.join(CLIPS_DIR, f"bigo_bar_clip_{ts}.mp4")

    start_sec = random.randint(5, 45)
    vf = (
        f"scale=1080:1920:force_original_aspect_ratio=decrease,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,"
        f"drawtext=text='FOLLOW FOR DAILY GIFTS AND RAIDS • {SITE_DOMAIN.upper()}':"
        f"fontcolor=white:fontsize=34:box=1:boxcolor=black@0.75:boxborderw=12:x=(w-text_w)/2:y=140"
    )

    cmd = [
        "ffmpeg", "-y", "-ss", str(start_sec), "-i", source_vid,
        "-t", "15", "-vf", vf,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", out_clip,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_clip


async def upload_clip_to_bigo_bar():
    if not os.path.exists(MAIN_COOKIES_FILE):
        print(f"{MAIN_COOKIES_FILE} not found. Export cookies from your main Bigo account first.")
        return

    clip_path = create_highlight_clip()
    if not clip_path:
        print(f"No source videos found in {VIDEO_DIR}/ to clip.")
        return

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(user_agent=DESKTOP_UA)
        with open(MAIN_COOKIES_FILE) as f:
            await context.add_cookies(json.load(f))

        page = await context.new_page()
        try:
            await page.goto(f"https://bigo.tv/{MAIN_BIGO_ID}", wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(3000)

            post_trigger = page.locator("text=/Post|Publish|Upload|Create/i").first
            if await post_trigger.count() > 0:
                await post_trigger.click()
                await page.wait_for_timeout(2000)

            file_input = page.locator('input[type="file"]').first
            if await file_input.count() > 0:
                await file_input.set_input_files(clip_path)
                await page.wait_for_timeout(8000)  # Wait for upload + transcode.

                caption_box = page.locator("textarea, div[contenteditable='true']").first
                if await caption_box.count() > 0:
                    await caption_box.fill(random.choice(BAR_CAPTIONS))
                    await page.wait_for_timeout(1500)

                submit_btn = page.locator(
                    'button:has-text("Post"), button:has-text("Publish"), button:has-text("Submit")'
                ).last
                await submit_btn.click()
                await page.wait_for_timeout(5000)
                print(f"Published highlight clip to Bigo Bar: {clip_path}")
        except Exception as e:
            print(f"Bigo Bar upload error: {e}")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(upload_clip_to_bigo_bar())
