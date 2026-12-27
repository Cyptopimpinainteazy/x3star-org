"""Daily X3·STAR leaderboard card: builds a PNG from live Redis data and posts it
to a public Telegram channel and X (Twitter). Run once daily via cron:

0 20 * * * cd /path/to/bigo-train && docker compose exec -T web python daily_social_poster.py >> backups/social.log 2>&1
"""
import asyncio
import io
import json
import os
from datetime import datetime, timezone

import httpx
import redis.asyncio as redis
from PIL import Image, ImageDraw
import tweepy

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")

TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
TG_PUBLIC_CHANNEL = os.getenv("TG_PUBLIC_CHANNEL", "")  # e.g. "@x3star_ops"

X_API_KEY = os.getenv("X_API_KEY", "")
X_API_SECRET = os.getenv("X_API_SECRET", "")
X_ACCESS_TOKEN = os.getenv("X_ACCESS_TOKEN", "")
X_ACCESS_SECRET = os.getenv("X_ACCESS_SECRET", "")

# X3·STAR token colours (same values as static/tokens.css)
VOID = (5, 5, 13)
SURFACE = (14, 14, 28)
LINE_STRONG = (95, 95, 168)
INK = (238, 240, 255)
STAR_A = (127, 224, 255)
STAR_C = (255, 79, 216)


async def build_daily_leaderboard_image() -> tuple[bytes, str]:
    """Renders the top-3 bigo riders + #1 family into a 900x900 X3·STAR card."""
    top_ids = await r.zrevrange("train:queue:bigo", 0, 2)
    top_fams = await r.zrevrange("family:wars", 0, 0, withscores=True)

    img = Image.new("RGB", (900, 900), color=VOID)
    draw = ImageDraw.Draw(img)

    draw.rectangle([25, 25, 875, 875], outline=STAR_A, width=6)
    draw.rectangle([45, 45, 855, 150], fill=STAR_A)
    date_label = datetime.now(timezone.utc).strftime("%b %d, %Y")
    draw.text((150, 68), f"X3*STAR // ORBIT LEADERS", fill=VOID)
    draw.text((150, 100), date_label, fill=VOID)

    y_offset = 190
    top_names = []

    async with httpx.AsyncClient(timeout=5) as client:
        for idx, bid in enumerate(top_ids, start=1):
            raw = await r.get(f"user:bigo:{bid}")
            if not raw:
                continue
            u = json.loads(raw)
            top_names.append(f"#{idx} {u['nickname']} ({bid})")

            draw.rectangle([60, y_offset, 840, y_offset + 140], fill=SURFACE, outline=LINE_STRONG, width=2)
            try:
                resp = await client.get(u["avatar"])
                av = Image.open(io.BytesIO(resp.content)).convert("RGB").resize((100, 100))
                img.paste(av, (85, y_offset + 20))
            except Exception:
                draw.rectangle([85, y_offset + 20, 185, y_offset + 120], fill=LINE_STRONG)

            draw.text((215, y_offset + 35), f"RANK #{idx}: {u['nickname']} (ID: {bid})", fill=INK)
            draw.text((215, y_offset + 75),
                      f"RIPPLE WAVES: {u.get('ripple_count', 0)}  |  STREAK: {u.get('streak', 0)} DAYS",
                      fill=STAR_A)
            y_offset += 165

    fam_text = "No family crowned yet"
    if top_fams:
        fam_name, fam_pts = top_fams[0]
        fam_text = f"#1 FAMILY WARS: {fam_name} ({int(fam_pts)} PTS)"

    draw.rectangle([60, 700, 840, 775], fill=STAR_C)
    draw.text((150, 728), fam_text, fill=VOID)

    draw.text((175, 820), f"BOARD FREE AND TAKE THE CROWN: {SITE_DOMAIN.upper()}", fill=STAR_A)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    caption = (
        f"X3·STAR orbit leaders ({date_label}):\n"
        + "\n".join(top_names)
        + f"\n\n{fam_text}\n\nBoard free and claim your Top 8 card: https://{SITE_DOMAIN}\n"
        "#BigoLive #LiveStreaming #CreatorTrain"
    )
    return buf.getvalue(), caption


async def publish_daily_post():
    img_bytes, caption = await build_daily_leaderboard_image()

    if TG_BOT_TOKEN and TG_PUBLIC_CHANNEL:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                data={"chat_id": TG_PUBLIC_CHANNEL, "caption": caption},
                files={"photo": ("leaders.png", img_bytes, "image/png")},
            )
            print("Telegram channel post:", resp.status_code)

    if all([X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET]):
        temp_path = "/tmp/daily_leaders.png"
        with open(temp_path, "wb") as f:
            f.write(img_bytes)

        auth = tweepy.OAuth1UserHandler(X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET)
        api_v1 = tweepy.API(auth)
        client_v2 = tweepy.Client(
            consumer_key=X_API_KEY,
            consumer_secret=X_API_SECRET,
            access_token=X_ACCESS_TOKEN,
            access_token_secret=X_ACCESS_SECRET,
        )
        media = api_v1.media_upload(filename=temp_path)
        client_v2.create_tweet(text=caption[:275], media_ids=[media.media_id])
        print("X post published.")
    else:
        print("X keys not set; skipped X post.")


if __name__ == "__main__":
    asyncio.run(publish_daily_post())
