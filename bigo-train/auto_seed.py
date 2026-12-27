"""Day-1 seeder: fills every orbit queue with sample riders so the train looks alive.

Online, it discovers live Bigo IDs from the Bigo directory and scrapes them.
Offline (or if scraping fails), it falls back to generated riders with dicebear
avatars, then always seeds the multi-app rosters, PK polls, and launch vouchers.
"""
import asyncio
import json
import os
import random
import re
import time

import redis.asyncio as redis
from playwright.async_api import async_playwright

from scraper import fetch_bigo_profile

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)
LIVE_BONUS_SCORE = 10_000_000_000

SAMPLE_FAMILIES = ["ROYAL", "APEX", "ELITE", "NOVA", "VIBE"]
SAMPLE_BIGO_SEEDS = [
    ("8841209", "BellaVibes"),
    ("9920144", "KingMarco"),
    ("7731902", "LunaStar"),
    ("6120388", "NovaQueen"),
    ("5290173", "DJ_Rico"),
    ("4419283", "AceBroadcast"),
    ("3391022", "AngelLive"),
    ("2210764", "VibeHost"),
    ("1055547", "StarPilot"),
    ("6610294", "CarlosLive"),
]
MULTI_APP_SEEDS = [
    ("poppo", "8841209", "BellaVibes", "ROYAL"),
    ("poppo", "9920144", "KingMarco", "APEX"),
    ("poppo", "7731902", "LunaStar", "NOVA"),
    ("tango", "tango_mia", "MiaOfficial", "ELITE"),
    ("tango", "jay_pk", "JayBattle", "APEX"),
    ("tango", "sofia_vip", "SofiaVIP", "ROYAL"),
    ("mico", "5510293", "MicoQueen", "VIBE"),
    ("mico", "4419283", "DJ_Rico", "NOVA"),
    ("chamet", "3391022", "ChametAngel", "ROYAL"),
    ("chamet", "6610294", "CarlosLive", "ELITE"),
]


def generated_avatar(platform: str, uid: str) -> str:
    return f"https://api.dicebear.com/9.x/bottts-neutral/svg?seed={platform}-{uid}"


async def discover_live_bigo_ids(limit: int = 25) -> list[str]:
    found_ids = set()
    browser = None
    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "Chrome/128.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()
            await page.goto("https://www.bigo.tv/", wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(3000)
            hrefs = await page.locator('a[href^="/"]').evaluate_all(
                "els => els.map(e => e.getAttribute('href'))"
            )
            for h in hrefs:
                if h and re.match(r"^/\d{5,15}$", h):
                    found_ids.add(h.strip("/"))
                if len(found_ids) >= limit:
                    break
        except Exception as e:
            print(f"Discovery warning: {e}")
        finally:
            if browser:
                await browser.close()
    return list(found_ids)


async def seed_bigo_orbit(now: int) -> list[str]:
    discovered = await discover_live_bigo_ids(limit=25)
    seeded: list[str] = []

    for idx, bid in enumerate(discovered):
        scraped = await fetch_bigo_profile(bid)
        if not scraped.get("exists"):
            continue
        fam = random.choice(SAMPLE_FAMILIES)
        ripples = random.randint(2, 28)
        is_vip = idx < 2
        profile = {
            "bigo_id": bid,
            "platform": "bigo",
            "nickname": scraped["nickname"],
            "avatar": scraped["avatar"],
            "is_live": True,
            "points": random.randint(8, 35),
            "vip_until": (now + 86400) if is_vip else 0,
            "last_active": now,
            "family_tag": fam,
            "ripple_count": ripples,
            "streak": random.randint(1, 9),
            "is_verified": ripples >= 5,
            "theme": "x3star",
            "bio_headline": "Live orbit active. Follow back verified.",
            "top8": random.sample(discovered, min(4, len(discovered))),
        }
        await r.set(f"user:bigo:{bid}", json.dumps(profile))
        score = now + LIVE_BONUS_SCORE + ((LIVE_BONUS_SCORE * 2) if is_vip else 0) - (idx * 15)
        await r.zadd("train:queue:bigo", {bid: score})
        await r.zincrby("family:wars", random.randint(15, 65), fam)
        await r.zadd("ripple:leaders", {bid: ripples})
        seeded.append(bid)
        if len(seeded) >= 12:
            break

    if not seeded:
        # Offline fallback: generated riders so every page has data locally.
        for idx, (bid, nick) in enumerate(SAMPLE_BIGO_SEEDS):
            fam = random.choice(SAMPLE_FAMILIES)
            ripples = random.randint(2, 28)
            is_vip = idx < 2
            profile = {
                "bigo_id": bid,
                "platform": "bigo",
                "nickname": nick,
                "avatar": generated_avatar("bigo", bid),
                "is_live": idx % 3 == 0,
                "points": random.randint(8, 35),
                "vip_until": (now + 86400) if is_vip else 0,
                "last_active": now,
                "family_tag": fam,
                "ripple_count": ripples,
                "streak": random.randint(1, 9),
                "is_verified": ripples >= 5,
                "theme": "x3star",
                "bio_headline": "Live orbit active. Follow back verified.",
                "top8": [s[0] for s in SAMPLE_BIGO_SEEDS[:4]],
            }
            await r.set(f"user:bigo:{bid}", json.dumps(profile))
            score = now + (LIVE_BONUS_SCORE if profile["is_live"] else 0) \
                + ((LIVE_BONUS_SCORE * 2) if is_vip else 0) - (idx * 15)
            await r.zadd("train:queue:bigo", {bid: score})
            await r.zincrby("family:wars", random.randint(15, 65), fam)
            await r.zadd("ripple:leaders", {bid: ripples})
            seeded.append(bid)

    return seeded


async def seed_multi_app_orbits(now: int) -> None:
    for plat, uid, nick, fam in MULTI_APP_SEEDS:
        profile = {
            "bigo_id": uid,
            "platform": plat,
            "nickname": nick,
            "avatar": generated_avatar(plat, uid),
            "is_live": True,
            "points": random.randint(10, 30),
            "vip_until": 0,
            "last_active": now,
            "family_tag": fam,
            "ripple_count": random.randint(3, 19),
            "streak": random.randint(1, 7),
            "linked_apps": {plat: uid},
            "theme": "x3star",
            "bio_headline": f"Follow on {plat.capitalize()}.",
            "top8": [],
        }
        await r.set(f"user:{plat}:{uid}", json.dumps(profile))
        await r.zadd(f"train:queue:{plat}", {uid: now + LIVE_BONUS_SCORE})
        await r.zincrby("family:wars", random.randint(10, 40), fam)
        await r.zadd("cross_app:leaders", {f"{plat}:{uid}": random.randint(2, 5)})


async def seed_extras(seeded_bigo: list[str]) -> None:
    if len(seeded_bigo) >= 4:
        for h1, h2 in [(seeded_bigo[0], seeded_bigo[1]), (seeded_bigo[2], seeded_bigo[3])]:
            await r.hset(f"pk_poll:{h1}:{h2}", mapping={
                "v1": random.randint(18, 55),
                "v2": random.randint(18, 55),
            })

    for code, data in {
        "LAUNCHVIP": {"hours": 24, "uses_left": 25},
        "FAMILY50": {"hours": 24, "uses_left": 50},
        "RAIDVIP": {"hours": 12, "uses_left": 15},
    }.items():
        await r.set(f"voucher:{code}", json.dumps(data))


async def seed_database():
    now = int(time.time())
    seeded_bigo = await seed_bigo_orbit(now)
    await seed_multi_app_orbits(now)
    await seed_extras(seeded_bigo)
    print(f"Seeding complete. {len(seeded_bigo)} bigo riders + {len(MULTI_APP_SEEDS)} multi-app riders.")


if __name__ == "__main__":
    asyncio.run(seed_database())
