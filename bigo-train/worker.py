import asyncio
import json
import os
import time
from datetime import datetime, timezone

import redis.asyncio as redis

from scraper import fetch_bigo_profile, check_bio_has_domain

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
DECAY_SECONDS = 48 * 3600
LIVE_BONUS_SCORE = 10_000_000_000
DAILY_SIGNIN_REWARDS = [2, 3, 4, 5, 6, 8, 15]


async def rank_user(user: dict, platform: str = "bigo"):
    now = int(time.time())
    score = now
    if user.get("is_live"):
        score += LIVE_BONUS_SCORE
    if int(user.get("vip_until", 0)) > now:
        score += (LIVE_BONUS_SCORE * 2)
    await r.zadd(f"train:queue:{platform}", {user["bigo_id"]: score})


async def maybe_send_flash_raid_alert(top_ids: list[str]) -> None:
    now = int(time.time())
    window_id = now // 1800
    if (now % 1800) >= 180 or await r.exists(f"raid_notified:{window_id}"):
        return
    await r.setex(f"raid_notified:{window_id}", 1800, "1")
    target_id = await r.get("raid:scheduled_target") or (top_ids[0] if top_ids else None)
    if not target_id:
        return
    for bid in top_ids:
        if bid == target_id:
            continue
        u_raw = await r.get(f"user:bigo:{bid}")
        if not u_raw:
            continue
        u = json.loads(u_raw)
        if u.get("tg_chat_id"):
            await r.rpush("tg:notifications", json.dumps({
                "chat_id": u["tg_chat_id"],
                "text": (
                    f"Flash raid active: join {target_id} now and claim +3 credits "
                    f"at https://{SITE_DOMAIN}/train"
                ),
            }))


async def refresh_rider(bid: str, raw: str, now: int) -> None:
    user = json.loads(raw)
    vip_until = int(user.get("vip_until", 0))
    is_vip = vip_until > now

    # 48-hour inactivity decay for non-VIPs
    if not is_vip and (now - int(user.get("last_active", now))) > DECAY_SECONDS:
        await r.zrem("train:queue:bigo", bid)
        return

    # 15-minute VIP expiration warning
    time_left = vip_until - now
    if 0 < time_left <= 900 and not user.get("vip_warned"):
        user["vip_warned"] = True
        if user.get("tg_chat_id"):
            await r.rpush("tg:notifications", json.dumps({
                "chat_id": user["tg_chat_id"],
                "text": (
                    f"VIP pin expiring in {max(1, time_left // 60)}m for {bid}. "
                    f"Extend at https://{SITE_DOMAIN}/train"
                ),
            }))

    # Re-verify the Bigo bio domain link every 2 hours
    if now - int(user.get("last_bio_check", 0)) > 7200:
        has_link = await check_bio_has_domain(bid, SITE_DOMAIN)
        user["last_bio_check"] = now
        user["bio_ambassador"] = has_link
        if has_link:
            await r.sadd("raffle:bio_pool", bid)
            user["ripple_2x_until"] = now + 86400
        else:
            await r.srem("raffle:bio_pool", bid)

    # Scrape LIVE status & avatar
    scraped = await fetch_bigo_profile(bid, force_refresh=True)
    if scraped.get("exists"):
        was_live = user.get("is_live", False)
        user["is_live"] = scraped["is_live"]
        user["avatar"] = scraped["avatar"]
        user["nickname"] = scraped["nickname"]
        if not was_live and user["is_live"] and user.get("tg_chat_id"):
            await r.rpush("tg:notifications", json.dumps({
                "chat_id": user["tg_chat_id"],
                "text": f"Live priority boost active for {bid} on X3·STAR.",
            }))

    await r.set(f"user:bigo:{bid}", json.dumps(user))
    await rank_user(user, "bigo")


async def draw_bio_ambassador_raffle(window_id: int, now: int) -> None:
    if await r.exists(f"raffle_drawn:{window_id}"):
        return
    await r.setex(f"raffle_drawn:{window_id}", 1800, "1")
    winner_id = await r.srandmember("raffle:bio_pool")
    if not winner_id:
        return
    w_raw = await r.get(f"user:bigo:{winner_id}")
    if not w_raw:
        return
    winner = json.loads(w_raw)
    winner["vip_until"] = max(now, int(winner.get("vip_until", 0))) + 86400
    winner["vip_warned"] = False
    await r.set(f"user:bigo:{winner_id}", json.dumps(winner))
    await rank_user(winner, "bigo")
    await r.rpush(
        "stream:chat_outbox",
        f"Raffle winner: {winner['nickname']} ({winner_id}) unlocked 24h VIP for linking {SITE_DOMAIN}.",
    )


async def send_daily_signin_reminders() -> None:
    utc_now = datetime.now(timezone.utc)
    if utc_now.hour < 14:
        return
    today_str = utc_now.strftime("%Y-%m-%d")
    if await r.exists(f"signin_batch_sent:{today_str}"):
        return
    await r.setex(f"signin_batch_sent:{today_str}", 86400, "1")
    for u_key in await r.keys("user:bigo:*"):
        u_raw = await r.get(u_key)
        if not u_raw:
            continue
        u = json.loads(u_raw)
        bid = u["bigo_id"]
        chat_id = u.get("tg_chat_id")
        if chat_id and not await r.exists(f"signin:{today_str}:{bid}"):
            day_idx = int(u.get("signin_streak", 0)) % 7
            await r.rpush("tg:notifications", json.dumps({
                "chat_id": chat_id,
                "text": (
                    f"Day {day_idx + 1}/7 check-in ready (+{DAILY_SIGNIN_REWARDS[day_idx]} credits): "
                    f"https://{SITE_DOMAIN}/train"
                ),
            }))
            await asyncio.sleep(0.05)


async def background_loop():
    while True:
        try:
            now = int(time.time())
            top_ids = await r.zrevrange("train:queue:bigo", 0, 49)

            await maybe_send_flash_raid_alert(top_ids)

            for bid in top_ids:
                raw = await r.get(f"user:bigo:{bid}")
                if raw:
                    await refresh_rider(bid, raw, now)
                    await asyncio.sleep(2)

            await draw_bio_ambassador_raffle(now // 1800, now)
            await send_daily_signin_reminders()
        except Exception as e:
            print(f"Worker error: {e}")
        await asyncio.sleep(120)


if __name__ == "__main__":
    asyncio.run(background_loop())
