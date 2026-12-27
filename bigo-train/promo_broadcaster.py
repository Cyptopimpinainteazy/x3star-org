"""Broadcasts the daily leaderboard card to Discord self-promo webhooks and
Telegram promo groups. Run twice daily via cron:

0 12,20 * * * cd /path/to/bigo-train && docker compose exec -T web python promo_broadcaster.py >> backups/promo.log 2>&1
"""
import asyncio
import os
import random

import httpx

from daily_social_poster import build_daily_leaderboard_image

SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")

TG_PROMO_GROUPS = [g.strip() for g in os.getenv("TG_PROMO_GROUPS", "").split(",") if g.strip()]
DISCORD_WEBHOOKS = [w.strip() for w in os.getenv("DISCORD_WEBHOOKS", "").split(",") if w.strip()]


async def broadcast_to_communities():
    img_bytes, caption = await build_daily_leaderboard_image()
    full_message = caption + f"\n\nWeekly agency bounty live: https://{SITE_DOMAIN}/bounty"

    async with httpx.AsyncClient(timeout=20) as client:
        for webhook_url in DISCORD_WEBHOOKS:
            try:
                resp = await client.post(
                    webhook_url,
                    data={"content": full_message},
                    files={"file": ("x3star_leaders.png", img_bytes, "image/png")},
                )
                print(f"Discord webhook status: {resp.status_code}")
                await asyncio.sleep(random.uniform(3, 8))
            except Exception as e:
                print(f"Discord broadcast error: {e}")

        if TG_BOT_TOKEN:
            for chat_id in TG_PROMO_GROUPS:
                try:
                    resp = await client.post(
                        f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                        data={"chat_id": chat_id, "caption": full_message},
                        files={"photo": ("x3star_leaders.png", img_bytes, "image/png")},
                    )
                    print(f"Telegram group {chat_id} status: {resp.status_code}")
                    await asyncio.sleep(random.uniform(10, 25))
                except Exception as e:
                    print(f"Telegram broadcast error ({chat_id}): {e}")


if __name__ == "__main__":
    asyncio.run(broadcast_to_communities())
