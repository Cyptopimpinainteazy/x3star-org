import io
import json
import os
import time
import hmac
import hashlib
import random
from datetime import datetime, timezone

import httpx
import qrcode
import stripe
from PIL import Image, ImageDraw
from starlette.concurrency import run_in_threadpool
from fastapi import Depends, FastAPI, Request, Form, HTTPException, Header
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import redis.asyncio as redis

from scraper import fetch_bigo_profile, verify_bigo_bulletin_post

app = FastAPI(title="X3·STAR Creator Network")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

from social.community import growth_report
from social.routes import current_account, router as social_router  # noqa: E402  account pages
from social.guard import require_account, require_linked_owner, viewer_state  # noqa: E402

app.include_router(social_router)
from social.community_routes import router as community_router, home, acquisition_middleware, train_unavailable  # noqa: E402
app.include_router(community_router)
app.middleware("http")(acquisition_middleware)

r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)

# Environment configuration
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "change_me_admin")
MAIN_BIGO_ID = os.getenv("MAIN_BIGO_ID", "")
AGENCY_BRAND_NAME = os.getenv("AGENCY_BRAND_NAME", "X3·STAR Creator Network")

NOWPAYMENTS_API_KEY = os.getenv("NOWPAYMENTS_API_KEY", "")
NOWPAYMENTS_IPN_SECRET = os.getenv("NOWPAYMENTS_IPN_SECRET", "")
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
stripe.api_key = STRIPE_SECRET_KEY

# Economy and platform constants
POINTS_PER_FOLLOW = 1
VIP_PIN_COST = 15
VIP_POINTS_DURATION = 1800
BULLETIN_BONUS_POINTS = 10
LIVE_BONUS_SCORE = 10_000_000_000
AFFILIATE_COMMISSION_RATE = 0.25
RAID_DROP_POINTS = 3
PK_VOTE_BONUS = 2
AFFILIATE_VIP_CONVERT_USD = 1.50
AFFILIATE_PAYOUT_MIN_USD = 20.00

# Cash-outs (affiliate payouts and convert-to-VIP) stay paused until accounts exist.
# Set CASHOUTS_ENABLED=1 only once those routes require a logged-in, linked account.
CASHOUTS_ENABLED = os.getenv("CASHOUTS_ENABLED", "0") == "1"
CASHOUTS_PAUSED_DETAIL = "Cash-outs are paused while accounts are being built. Nothing was changed."

VIP_TIERS = {
    "vip24":       {"price": 2.99,  "seconds": 86400,  "label": "24-Hour VIP Pin"},
    "spotlight72": {"price": 9.99,  "seconds": 259200, "label": "72-Hour Mega Spotlight"},
    "raid19":      {"price": 19.99, "seconds": 86400,  "label": "Scheduled Live Raid + 24h VIP"},
}

DAILY_SIGNIN_REWARDS = [2, 3, 4, 5, 6, 8, 15]
DAILY_QUESTS = {
    "follow_3": {"title": "Follow 3 nodes on the orbit", "target": 3, "reward": 3},
    "raid_1":   {"title": "Join 1 live flash raid drop", "target": 1, "reward": 4},
    "post_1":   {"title": "Verify 1 bulletin QR post",   "target": 1, "reward": 5},
    "invite_1": {"title": "Recruit 1 new ripple node",  "target": 1, "reward": 10},
}

# Deep-link templates: {id} is replaced with the rider's app ID.
PLATFORMS = {
    "bigo":      {"name": "Bigo Live",   "url_tpl": "https://bigo.tv/{id}"},
    "poppo":     {"name": "Poppo Live",  "url_tpl": "https://poppolive.com/{id}"},
    "tango":     {"name": "Tango Live",  "url_tpl": "https://tango.me/{id}"},
    "mico":      {"name": "Mico Live",   "url_tpl": "https://micous.com/{id}"},
    "chamet":    {"name": "Chamet",      "url_tpl": "https://chametw.com/{id}"},
    "uplive":    {"name": "Uplive",      "url_tpl": "https://up.live/{id}"},
    "clapper":   {"name": "Clapper",     "url_tpl": "https://clapperapp.com/{id}"},
    "favorited": {"name": "Favorited",   "url_tpl": "https://favorited.com/@{id}"},
    "yalla":     {"name": "Yalla Live",  "url_tpl": "https://yalla.live/{id}"},
    "liveme":    {"name": "LiveMe",      "url_tpl": "https://liveme.com/{id}"},
}

MY_AGENCY_LINKS = {
    k: v.strip() for k, v in {
        "poppo":  os.getenv("AGENCY_INVITE_POPPO", ""),
        "chamet": os.getenv("AGENCY_INVITE_CHAMET", ""),
        "mico":   os.getenv("AGENCY_INVITE_MICO", ""),
        "tango":  os.getenv("AGENCY_INVITE_TANGO", ""),
        "bigo":   os.getenv("AGENCY_INVITE_BIGO", ""),
    }.items() if v.strip()
}

DICEBEAR_AVATAR = "https://api.dicebear.com/9.x/bottts-neutral/svg?seed={platform}-{user_id}"


ADMIN_SECRET_PLACEHOLDER = "change_me_admin"


def admin_authorized(supplied: str) -> bool:
    """Fails closed: an unset, empty, placeholder or short ADMIN_SECRET never authorises anything."""
    secret = ADMIN_SECRET or ""
    if len(secret) < 16 or secret == ADMIN_SECRET_PLACEHOLDER:
        return False
    return hmac.compare_digest((supplied or "").encode(), secret.encode())


def get_platform(p: str) -> str:
    p = (p or "bigo").lower().strip()
    return p if p in PLATFORMS else "bigo"


def generated_avatar(platform: str, user_id: str) -> str:
    return DICEBEAR_AVATAR.format(platform=platform, user_id=user_id)


async def load_user(user_id: str) -> dict | None:
    """Finds a rider on any orbit by ID, so cross-orbit features never 404."""
    for plat in PLATFORMS:
        raw = await r.get(f"user:{plat}:{user_id}")
        if raw:
            return json.loads(raw)
    return None


async def load_bigo_user(bigo_id: str) -> dict | None:
    """The Bigo record for this ID only. Routes that act for a linked Bigo ID use this,
    so the owner never reaches another platform's record that happens to share the string."""
    raw = await r.get(f"user:bigo:{bigo_id}")
    return json.loads(raw) if raw else None


async def save_user(user: dict) -> None:
    platform = get_platform(user.get("platform", "bigo"))
    await r.set(f"user:{platform}:{user['bigo_id']}", json.dumps(user))


async def update_queue_rank(user: dict, platform: str | None = None):
    platform = get_platform(platform or user.get("platform", "bigo"))
    now = int(time.time())
    score = now
    if user.get("is_live"):
        score += LIVE_BONUS_SCORE
    if int(user.get("vip_until", 0)) > now:
        score += (LIVE_BONUS_SCORE * 2)

    await r.zadd(f"train:queue:{platform}", {user["bigo_id"]: score})

    if platform == "bigo":
        top_one = await r.zrevrange("train:queue:bigo", 0, 0)
        if top_one:
            new_king_id = top_one[0]
            prev_king_id = await r.get("train:crown_holder")
            if prev_king_id != new_king_id:
                await r.set("train:crown_holder", new_king_id)
                if prev_king_id:
                    prev_raw = await r.get(f"user:bigo:{prev_king_id}")
                    if prev_raw:
                        prev_user = json.loads(prev_raw)
                        if prev_user.get("tg_chat_id"):
                            await r.rpush("tg:notifications", json.dumps({
                                "chat_id": prev_user["tg_chat_id"],
                                "text": (
                                    f"Crown overtaken: {user['nickname']} took #1 on X3·STAR. "
                                    f"Reclaim your spot: https://{SITE_DOMAIN}/train"
                                ),
                            }))


async def increment_daily_quest(bigo_id: str, quest_key: str, amount: int = 1):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    prog_key = f"quest_prog:{today}:{bigo_id}"
    await r.hincrby(prog_key, quest_key, amount)
    await r.expire(prog_key, 90000)


async def get_leaderboard_context():
    raw_families = await r.zrevrange("family:wars", 0, 4, withscores=True)
    top_families = [{"name": n, "score": int(s)} for n, s in raw_families]

    raw_ripplers = await r.zrevrange("ripple:leaders", 0, 4, withscores=True)
    top_ripplers = []
    for bid, count in raw_ripplers:
        u = await load_user(bid)
        if u:
            top_ripplers.append({
                "bigo_id": bid,
                "nickname": u["nickname"],
                "avatar": u["avatar"],
                "count": int(count),
            })
    return top_families, top_ripplers


async def render_train_terminal(request: Request, platform: str, ripple_host: dict = None):
    try:
        return await _render_train_terminal(request, platform, ripple_host)
    except (redis.ConnectionError, redis.TimeoutError):
        return await run_in_threadpool(train_unavailable, request)


async def _render_train_terminal(request: Request, platform: str, ripple_host: dict = None):
    platform = get_platform(platform)
    p_meta = PLATFORMS[platform]
    top_ids = await r.zrevrange(f"train:queue:{platform}", 0, 29)
    riders = []
    now = int(time.time())

    for idx, uid in enumerate(top_ids, start=1):
        raw = await r.get(f"user:{platform}:{uid}")
        if raw:
            user = json.loads(raw)
            user["is_vip"] = int(user.get("vip_until", 0)) > now
            user["rank"] = idx
            user["profile_link"] = p_meta["url_tpl"].format(id=uid)
            riders.append(user)

    if platform == "bigo" and MAIN_BIGO_ID:
        f_raw = await r.get(f"user:bigo:{MAIN_BIGO_ID}")
        if f_raw:
            founder = json.loads(f_raw)
            founder["is_vip"] = True
            founder["rank"] = "00"
            founder["profile_link"] = p_meta["url_tpl"].format(id=MAIN_BIGO_ID)
            riders = [x for x in riders if x["bigo_id"] != MAIN_BIGO_ID]
            riders.insert(0, founder)

    banner_raw = await r.get("site:agency_banner")
    banner = json.loads(banner_raw) if banner_raw else None
    top_families, top_ripplers = await get_leaderboard_context()

    return templates.TemplateResponse(request, "index.html", {
        "request": request,
        "platform": platform,
        "p_meta": p_meta,
        "platforms": PLATFORMS,
        "riders": riders,
        "domain": SITE_DOMAIN,
        "banner": banner,
        "top_families": top_families,
        "top_ripplers": top_ripplers,
        "ripple_host": ripple_host,
        "referral_id": (ripple_host or {}).get("bigo_id") or request.cookies.get("x3_train_ref", ""),
        "agency_brand": AGENCY_BRAND_NAME,
        "my_agency_links": MY_AGENCY_LINKS,
    })


async def fulfill_vip_purchase(bigo_id: str, tier_key: str):
    """Shared fulfillment for Stripe and crypto VIP purchases, with affiliate ledger."""
    if tier_key not in VIP_TIERS:
        return
    user = await load_bigo_user(bigo_id)
    if not user:
        return

    plan = VIP_TIERS[tier_key]
    now = int(time.time())
    user["vip_until"] = max(now, int(user.get("vip_until", 0))) + plan["seconds"]
    user["vip_warned"] = False
    await save_user(user)
    await update_queue_rank(user)

    if tier_key == "raid19":
        await r.set("raid:scheduled_target", bigo_id)

    await r.incr("stats:vip_sales_count")
    await r.incrbyfloat("stats:gross_revenue_usd", plan["price"])

    if user.get("tg_chat_id"):
        await r.rpush("tg:notifications", json.dumps({
            "chat_id": user["tg_chat_id"],
            "text": f"{plan['label']} activated. {bigo_id} is now pinned at the top of the train.",
        }))

    referrer_id = user.get("referred_by")
    if referrer_id and referrer_id != bigo_id:
        ref_user = await load_user(referrer_id)
        if ref_user:
            commission = round(plan["price"] * AFFILIATE_COMMISSION_RATE, 2)
            ref_user["affiliate_balance"] = round(float(ref_user.get("affiliate_balance", 0.0)) + commission, 2)
            ref_user["affiliate_total_earned"] = round(float(ref_user.get("affiliate_total_earned", 0.0)) + commission, 2)
            await save_user(ref_user)
            await r.zincrby("affiliate:top_earners", commission, referrer_id)

            if ref_user.get("tg_chat_id"):
                await r.rpush("tg:notifications", json.dumps({
                    "chat_id": ref_user["tg_chat_id"],
                    "text": (
                        f"Affiliate commission earned: +${commission:.2f}. "
                        f"Your referral {bigo_id} upgraded to {plan['label']}. "
                        f"Balance: ${ref_user['affiliate_balance']:.2f} at https://{SITE_DOMAIN}/affiliate"
                    ),
                }))


# ==============================================================================
# Landing and train terminal
# ==============================================================================
@app.get("/", response_class=HTMLResponse)
async def root_entry(request: Request, app: str = ""):
    host = request.headers.get("x-forwarded-host", request.headers.get("host", ""))
    sub = host.split(".")[0].lower()
    if app or sub in PLATFORMS:
        platform = get_platform(app or sub)
        if platform != "bigo":
            return RedirectResponse(f"/platforms/{platform}", status_code=303)
        return await render_train_terminal(request, platform)
    return await run_in_threadpool(home, request)


@app.get("/city", response_class=HTMLResponse)
async def city_page(request: Request):
    return templates.TemplateResponse(request, "landing.html", {"request": request, "domain": SITE_DOMAIN})


@app.get("/train", response_class=HTMLResponse)
async def train_terminal(request: Request, app: str = "bigo"):
    platform = get_platform(app)
    if platform != "bigo":
        return RedirectResponse(f"/platforms/{platform}", status_code=303)
    return await render_train_terminal(request, platform)


@app.get("/ripple/{ref_id}", response_class=HTMLResponse)
async def ripple_landing(request: Request, ref_id: str):
    try:
        ref_raw = await r.get(f"user:bigo:{ref_id}")
    except (redis.ConnectionError, redis.TimeoutError):
        return await run_in_threadpool(train_unavailable, request)
    ref_user = json.loads(ref_raw) if ref_raw else None
    response = await render_train_terminal(request, "bigo", ripple_host=ref_user)
    if ref_user:
        from social.routes import SECURE_COOKIES
        response.set_cookie("x3_train_ref", ref_id, max_age=7*86400,
                            httponly=True, secure=SECURE_COOKIES, samesite="lax")
    return response


@app.get("/contact", response_class=HTMLResponse)
async def contact_page(request: Request):
    return templates.TemplateResponse(request, "contact.html", {"request": request, "domain": SITE_DOMAIN})


# ==============================================================================
# Boarding and follow queue
# ==============================================================================
@app.post("/join")
async def join_train(
    bigo_id: str = Form(...),
    platform: str = Form("bigo"),
    ref: str = Form(None),
    family_tag: str = Form(""),
    account: dict = Depends(require_account),
):
    bigo_id = bigo_id.strip()
    platform = get_platform(platform)
    require_linked_owner(account, bigo_id, platform)
    family_tag = family_tag.strip().upper()[:16]
    now = int(time.time())
    user_key = f"user:{platform}:{bigo_id}"
    cached = await r.get(user_key)

    if cached:
        profile = json.loads(cached)
        profile["last_active"] = now
        if family_tag:
            profile["family_tag"] = family_tag
    else:
        if platform == "bigo":
            scraped = await fetch_bigo_profile(bigo_id)
            if not scraped.get("exists"):
                await r.incr("stats:scrape_errors")
                raise HTTPException(status_code=400, detail="Bigo ID not found or profile is private.")
            await r.incr("stats:scrape_success")
            nickname = scraped["nickname"]
            avatar = scraped["avatar"]
            is_live = scraped["is_live"]
        else:
            nickname = bigo_id
            avatar = generated_avatar(platform, bigo_id)
            is_live = False

        profile = {
            "bigo_id": bigo_id,
            "platform": platform,
            "nickname": nickname,
            "avatar": avatar,
            "is_live": is_live,
            "points": 3,
            "vip_until": 0,
            "last_active": now,
            "family_tag": family_tag,
            "ripple_count": 0,
            "streak": 0,
            "theme": "x3star",
            "bio_headline": f"Follow on {PLATFORMS[platform]['name']}.",
            "top8": [],
        }

        if ref and ref != bigo_id:
            ref_data = await load_user(ref)
            if ref_data:
                mult = 2 if int(ref_data.get("ripple_2x_until", 0)) > now else 1
                ref_data["points"] += 5 * mult
                ref_data["ripple_count"] = int(ref_data.get("ripple_count", 0)) + 1
                if ref_data["ripple_count"] >= 3:
                    ref_data["is_verified"] = True
                profile["referred_by"] = ref
                await save_user(ref_data)
                await update_queue_rank(ref_data)
                await r.zincrby("ripple:leaders", 1, ref)
                await increment_daily_quest(ref, "invite_1")

                if ref_data.get("family_tag"):
                    await r.zincrby("family:wars", 10, ref_data["family_tag"])
                await r.zincrby("bounty:agency_board", 1, ref)

                grand_ref = ref_data.get("referred_by")
                if grand_ref and grand_ref != bigo_id:
                    g_data = await load_user(grand_ref)
                    if g_data:
                        g_data["points"] += 2
                        g_data["ripple_count"] = int(g_data.get("ripple_count", 0)) + 1
                        await save_user(g_data)
                        await update_queue_rank(g_data)
                        await r.zincrby("ripple:leaders", 1, grand_ref)

    await r.set(user_key, json.dumps(profile))
    await update_queue_rank(profile)
    return JSONResponse({"status": "joined", "user": profile})


@app.post("/join/all")
async def join_all_trains(
    accounts_json: str = Form(...),
    family_tag: str = Form(""),
    ref: str = Form(None),
    account: dict = Depends(require_account),
):
    """Boards a creator onto several orbit queues at once and cross-links their IDs."""
    try:
        raw_accounts = json.loads(accounts_json)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid accounts payload.")

    valid_accounts = {
        get_platform(k): str(v).strip()
        for k, v in raw_accounts.items()
        if k in PLATFORMS and str(v).strip()
    }
    if not valid_accounts:
        raise HTTPException(status_code=400, detail="Enter at least one streaming ID.")
    for plat, uid in valid_accounts.items():
        require_linked_owner(account, uid, plat)

    now = int(time.time())
    family_tag = family_tag.strip().upper()[:16]
    multi_bonus = 5 if len(valid_accounts) >= 3 else 0
    boarded = []

    shared_avatar = generated_avatar("x3", "rider")
    shared_nickname = None
    if "bigo" in valid_accounts:
        scraped = await fetch_bigo_profile(valid_accounts["bigo"])
        if scraped.get("exists"):
            shared_avatar = scraped["avatar"]
            shared_nickname = scraped["nickname"]

    for plat, uid in valid_accounts.items():
        user_key = f"user:{plat}:{uid}"
        cached = await r.get(user_key)

        if cached:
            profile = json.loads(cached)
            profile["last_active"] = now
            profile["linked_apps"] = valid_accounts
            if family_tag:
                profile["family_tag"] = family_tag
        else:
            profile = {
                "bigo_id": uid,
                "platform": plat,
                "nickname": shared_nickname or uid,
                "avatar": shared_avatar,
                "is_live": False,
                "points": 3 + multi_bonus,
                "vip_until": 0,
                "last_active": now,
                "family_tag": family_tag,
                "ripple_count": 0,
                "streak": 0,
                "linked_apps": valid_accounts,
                "theme": "x3star",
                "bio_headline": f"Follow on {PLATFORMS[plat]['name']}.",
                "top8": [],
            }

        await r.set(user_key, json.dumps(profile))
        score = now + (LIVE_BONUS_SCORE * 2 if int(profile.get("vip_until", 0)) > now else 0)
        await r.zadd(f"train:queue:{plat}", {uid: score})

        if family_tag:
            await r.zincrby("family:wars", 2, family_tag)

        boarded.append({
            "platform": plat,
            "name": PLATFORMS[plat]["name"],
            "id": uid,
            "profile_url": f"/u/{plat}/{uid}",
        })

    if ref:
        ref_data = await load_user(ref)
        if ref_data:
            ref_data["points"] += 5
            await save_user(ref_data)
            await update_queue_rank(ref_data)

    return {
        "status": "boarded_all",
        "count": len(boarded),
        "multi_bonus_awarded": multi_bonus > 0,
        "boarded": boarded,
    }


@app.post("/follow/start")
async def start_follow_timer(
    follower_id: str = Form(...),
    target_id: str = Form(...),
    platform: str = Form("bigo"),
    account: dict = Depends(require_account),
):
    platform = get_platform(platform)
    require_linked_owner(account, follower_id, platform)
    if await r.sismember(f"followed:{platform}:{follower_id}", target_id):
        raise HTTPException(status_code=400, detail="Already followed this user.")
    await r.setex(f"pending:{platform}:{follower_id}:{target_id}", 300, int(time.time()))
    return {"status": "timer_started"}


@app.post("/follow/verify")
async def verify_follow(
    follower_id: str = Form(...),
    target_id: str = Form(...),
    platform: str = Form("bigo"),
    account: dict = Depends(require_account),
):
    platform = get_platform(platform)
    require_linked_owner(account, follower_id, platform)
    start_ts = await r.get(f"pending:{platform}:{follower_id}:{target_id}")
    if not start_ts:
        raise HTTPException(status_code=400, detail="Click Follow first.")

    elapsed = int(time.time()) - int(start_ts)
    if elapsed < 5:
        raise HTTPException(status_code=400, detail=f"Too fast ({elapsed}s). Actually hit Follow in the app.")

    await r.delete(f"pending:{platform}:{follower_id}:{target_id}")
    await r.sadd(f"followed:{platform}:{follower_id}", target_id)
    now = int(time.time())

    follower = await load_bigo_user(follower_id)
    if follower:
        follower["points"] += POINTS_PER_FOLLOW
        follower["last_active"] = now
        await save_user(follower)
        await update_queue_rank(follower)

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        await r.incr(f"daily_follows:{today}:{follower_id}")
        await r.expire(f"daily_follows:{today}:{follower_id}", 90000)
        await increment_daily_quest(follower_id, "follow_3")

    target_raw = await r.get(f"user:{platform}:{target_id}")
    if target_raw:
        target = json.loads(target_raw)
        target["points"] = max(0, target["points"] - 1)
        await r.set(f"user:{platform}:{target_id}", json.dumps(target))
        if target["points"] == 0 and int(target.get("vip_until", 0)) < now:
            await r.zrem(f"train:queue:{platform}", target_id)

        if target.get("tg_chat_id"):
            await r.rpush("tg:notifications", json.dumps({
                "chat_id": target["tg_chat_id"],
                "text": f"{follower_id} just followed you from the X3·STAR train. Jump back on to stay at #1.",
            }))

    return {"status": "verified", "points_earned": POINTS_PER_FOLLOW}


@app.post("/boost/vip")
async def activate_vip_boost(
    bigo_id: str = Form(...),
    platform: str = Form("bigo"),
    account: dict = Depends(require_account),
):
    platform = get_platform(platform)
    require_linked_owner(account, bigo_id, platform)
    raw = await r.get(f"user:{platform}:{bigo_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="User not found.")
    user = json.loads(raw)
    if user["points"] < VIP_PIN_COST:
        raise HTTPException(status_code=400, detail=f"Need {VIP_PIN_COST} points for the VIP pin.")

    user["points"] -= VIP_PIN_COST
    user["vip_until"] = int(time.time()) + VIP_POINTS_DURATION
    user["vip_warned"] = False
    await r.set(f"user:{platform}:{bigo_id}", json.dumps(user))
    await update_queue_rank(user, platform)
    return {"status": "vip_activated", "vip_until": user["vip_until"]}


# ==============================================================================
# Daily check-in, quests, streaks
# ==============================================================================
@app.get("/api/daily/status/{bigo_id}")
async def get_daily_status(bigo_id: str, account: dict = Depends(require_account)):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    signed_in_today = await r.exists(f"signin:{today}:{bigo_id}")
    signin_day = int(user.get("signin_streak", 0))

    prog_map = await r.hgetall(f"quest_prog:{today}:{bigo_id}")
    claimed_set = await r.smembers(f"quest_claimed:{today}:{bigo_id}")

    quests_out = []
    for q_key, meta in DAILY_QUESTS.items():
        current_val = int(prog_map.get(q_key, 0))
        quests_out.append({
            "key": q_key,
            "title": meta["title"],
            "progress": min(current_val, meta["target"]),
            "target": meta["target"],
            "reward": meta["reward"],
            "completed": current_val >= meta["target"],
            "claimed": q_key in claimed_set,
        })

    return {
        "signed_in_today": bool(signed_in_today),
        "signin_day": signin_day,
        "next_reward": DAILY_SIGNIN_REWARDS[signin_day % 7],
        "quests": quests_out,
    }


@app.post("/daily/signin")
async def claim_daily_signin(bigo_id: str = Form(...), account: dict = Depends(require_account)):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    signin_key = f"signin:{today}:{bigo_id}"

    if await r.exists(signin_key):
        raise HTTPException(status_code=400, detail="Already signed in today. Come back tomorrow.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="Board the train first.")

    day_idx = int(user.get("signin_streak", 0)) % 7
    reward_pts = DAILY_SIGNIN_REWARDS[day_idx]

    await r.setex(signin_key, 90000, "1")
    user["signin_streak"] = int(user.get("signin_streak", 0)) + 1
    user["points"] += reward_pts
    user["last_active"] = int(time.time())

    bonus_msg = f"+{reward_pts} points"
    if day_idx == 6:
        now = int(time.time())
        user["vip_until"] = max(now, int(user.get("vip_until", 0))) + 3600
        user["vip_warned"] = False
        bonus_msg += " plus a free 1-hour VIP pin"

    await save_user(user)
    await update_queue_rank(user)

    return {"status": "signed_in", "day": day_idx + 1, "reward_msg": bonus_msg, "new_points": user["points"]}


@app.post("/daily/quest/claim")
async def claim_daily_quest(
    bigo_id: str = Form(...),
    quest_key: str = Form(...),
    account: dict = Depends(require_account),
):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    if quest_key not in DAILY_QUESTS:
        raise HTTPException(status_code=400, detail="Invalid quest.")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    claimed_key = f"quest_claimed:{today}:{bigo_id}"
    if await r.sismember(claimed_key, quest_key):
        raise HTTPException(status_code=400, detail="Quest reward already claimed today.")

    meta = DAILY_QUESTS[quest_key]
    current_val = int(await r.hget(f"quest_prog:{today}:{bigo_id}", quest_key) or 0)
    if current_val < meta["target"]:
        raise HTTPException(status_code=400, detail="Quest not completed yet.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    await r.sadd(claimed_key, quest_key)
    await r.expire(claimed_key, 90000)

    user["points"] += meta["reward"]
    await save_user(user)
    await update_queue_rank(user)

    return {"status": "claimed", "reward": meta["reward"], "new_points": user["points"]}


@app.post("/spin/daily")
async def daily_mystery_spin(bigo_id: str = Form(...), account: dict = Depends(require_account)):
    """Unlocks after 3 daily follows. Awards a random prize and grows the streak."""
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    spin_lock = f"spun:{today}:{bigo_id}"
    if await r.exists(spin_lock):
        raise HTTPException(status_code=400, detail="You already used today's mystery spin.")

    daily_follows = int(await r.get(f"daily_follows:{today}:{bigo_id}") or 0)
    if daily_follows < 3:
        raise HTTPException(status_code=400, detail=f"Follow {3 - daily_follows} more rider(s) to unlock the spin.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    await r.setex(spin_lock, 86400, "1")
    user["streak"] = int(user.get("streak", 0)) + 1

    prize_roll = random.choices(["points_5", "vip_1h", "ripple_2x"], weights=[60, 25, 15], k=1)[0]
    now = int(time.time())
    if prize_roll == "points_5":
        user["points"] += 5
        prize_label = "+5 bonus train points"
    elif prize_roll == "vip_1h":
        user["vip_until"] = max(now, int(user.get("vip_until", 0))) + 3600
        user["vip_warned"] = False
        prize_label = "1-hour free VIP pin"
    else:
        user["ripple_2x_until"] = now + 86400
        prize_label = "2x ripple multiplier for 24 hours"

    await save_user(user)
    await update_queue_rank(user)
    return {"status": "won", "prize": prize_label, "streak": user["streak"], "points": user["points"]}


# ==============================================================================
# Flash raids
# ==============================================================================
@app.get("/api/raid/status")
async def get_raid_status():
    now = int(time.time())
    seconds_into_half_hour = now % 1800
    seconds_remaining = 1800 - seconds_into_half_hour
    is_raiding_now = seconds_into_half_hour < 180

    target_id = await r.get("raid:scheduled_target")
    if not target_id:
        top_ids = await r.zrevrange("train:queue:bigo", 0, 19)
        for bid in top_ids:
            raw = await r.get(f"user:bigo:{bid}")
            if raw:
                u = json.loads(raw)
                if u.get("is_live"):
                    target_id = bid
                    break
        if not target_id and top_ids:
            target_id = top_ids[0]

    target_user = None
    if target_id:
        target_user = await load_user(target_id)

    return {
        "is_raiding_now": is_raiding_now,
        "seconds_remaining": seconds_remaining,
        "target": target_user,
    }


@app.post("/raid/join-drop")
async def claim_raid_drop_points(bigo_id: str = Form(...), account: dict = Depends(require_account)):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    window_id = int(time.time()) // 1800
    claim_key = f"raid_claimed:{window_id}:{bigo_id}"
    if await r.exists(claim_key):
        raise HTTPException(status_code=400, detail="Already claimed points for this raid wave.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="Board the train first.")

    await r.setex(claim_key, 3600, "1")
    user["points"] += RAID_DROP_POINTS
    await save_user(user)
    await update_queue_rank(user)
    await increment_daily_quest(bigo_id, "raid_1")
    return {"status": "ok", "new_points": user["points"]}


@app.get("/api/raffle/status")
async def get_raffle_status():
    """Bio-ambassador raffle: pool size, next draw countdown, and the bio code."""
    now = int(time.time())
    seconds_remaining = 1800 - (now % 1800)
    return {
        "pool_size": await r.scard("raffle:bio_pool"),
        "seconds_remaining": seconds_remaining,
        "bio_code": SITE_DOMAIN,
        "prize": "24h VIP pin + 24h 2x ripple multiplier",
    }


# ==============================================================================
# Bulletin verification and flyers
# ==============================================================================
@app.post("/bulletin/verify")
async def verify_bulletin(bigo_id: str = Form(...), account: dict = Depends(require_account)):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    cooldown_key = f"bulletin_claimed:{bigo_id}"

    if await r.exists(cooldown_key):
        ttl_hours = max(1, (await r.ttl(cooldown_key)) // 3600)
        raise HTTPException(status_code=400, detail=f"Daily bulletin bonus claimed. Try again in ~{ttl_hours}h.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="Board the train first.")

    found = await verify_bigo_bulletin_post(bigo_id, SITE_DOMAIN)
    if not found:
        raise HTTPException(
            status_code=400,
            detail="Post not detected yet. Make sure your post includes #BigoFollowTrain and is public.",
        )

    await r.setex(cooldown_key, 86400, "1")
    user["points"] += BULLETIN_BONUS_POINTS
    user["last_active"] = int(time.time())
    user["is_verified"] = True
    await save_user(user)
    await update_queue_rank(user)
    await increment_daily_quest(bigo_id, "post_1")

    if user.get("family_tag"):
        await r.zincrby("family:wars", 5, user["family_tag"])

    return {
        "status": "verified",
        "points_earned": BULLETIN_BONUS_POINTS,
        "new_total": user["points"],
    }


async def find_rank(user_id: str) -> tuple[int | None, str]:
    """Locates a rider's rank and orbit across all platform queues."""
    for plat in PLATFORMS:
        rank = await r.zrevrank(f"train:queue:{plat}", user_id)
        if rank is not None:
            return rank, plat
    return None, "bigo"


@app.get("/flyer/{bigo_id}.png")
async def generate_bulletin_flyer(bigo_id: str):
    user = await load_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    rank, _ = await find_rank(bigo_id)
    rank_str = f"#{rank + 1}" if rank is not None else "ACTIVE"
    ripple_count = int(user.get("ripple_count", 0))

    void, surface, line, star_a, ink = (5, 5, 13), (14, 14, 28), (95, 95, 168), (127, 224, 255), (238, 240, 255)
    img = Image.new("RGB", (800, 920), color=void)
    draw = ImageDraw.Draw(img)

    draw.rectangle([20, 20, 780, 900], outline=star_a, width=8)
    draw.rectangle([40, 40, 760, 140], fill=star_a)
    draw.text((210, 78), "X3*STAR // RIPPLE TRAIN", fill=(5, 5, 13))

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(user["avatar"])
            av = Image.open(io.BytesIO(resp.content)).convert("RGB").resize((190, 190))
            img.paste(av, (305, 165))
    except Exception:
        draw.rectangle([305, 165, 495, 355], fill=surface)

    draw.text((210, 380), f"HOST: {user['nickname']} ({bigo_id})", fill=ink)
    draw.text((200, 420), f"RANK: {rank_str}  |  RIPPLE WAVE: {ripple_count} RIDERS", fill=star_a)

    ripple_url = f"https://{SITE_DOMAIN}/ripple/{bigo_id}"
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(ripple_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((260, 260))
    img.paste(qr_img, (270, 470))

    draw.text((150, 755), "HOLD THE QR CODE TO RIDE THIS WAVE", fill=star_a)
    draw.text((160, 795), f"OR VISIT: {SITE_DOMAIN}/ripple/{bigo_id}", fill=ink)
    draw.text((170, 835), "FOLLOW + POST YOUR FLYER = TOP SLOT", fill=ink)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")


@app.get("/receipt/{host_id}.png")
async def generate_gifter_receipt(host_id: str, gifter_name: str = "TOP VIP SUPPORTER", rank_title: str = "#1 WEEKLY MVP"):
    user = await load_user(host_id)
    if not user:
        raise HTTPException(status_code=404, detail="Host not found.")
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    ink_bg, paper, muted = (5, 5, 13), (238, 240, 255), (163, 166, 204)
    img = Image.new("RGB", (640, 960), color=paper)
    draw = ImageDraw.Draw(img)

    draw.rectangle([20, 20, 620, 940], outline=ink_bg, width=4)
    draw.rectangle([20, 20, 620, 130], fill=ink_bg)
    draw.text((150, 55), "X3*STAR VIP GIFTER RECEIPT", fill=(250, 204, 21))
    draw.text((215, 85), f"ISSUED: {date_str}", fill=muted)

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(user["avatar"])
            av = Image.open(io.BytesIO(resp.content)).convert("RGB").resize((150, 150))
            img.paste(av, (245, 155))
    except Exception:
        draw.rectangle([245, 155, 395, 305], fill=(203, 213, 225))

    draw.text((60, 335), "--------------------------------------------------------", fill=muted)
    draw.text((60, 365), f"CREATOR / HOST:      {user['nickname']} ({host_id})", fill=ink_bg)
    draw.text((60, 405), f"HONORED SUPPORTER:   {gifter_name.upper()[:24]}", fill=(219, 39, 119))
    draw.text((60, 445), f"OFFICIAL STATUS:     {rank_title.upper()[:24]}", fill=(6, 182, 212))
    draw.text((60, 485), "TOP 8 WALL STATUS:   VERIFIED AND PINNED", fill=(22, 163, 74))
    draw.text((60, 520), "--------------------------------------------------------", fill=muted)

    profile_url = f"https://{SITE_DOMAIN}/u/bigo/{host_id}"
    qr = qrcode.QRCode(box_size=7, border=2)
    qr.add_data(profile_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((230, 230))
    img.paste(qr_img, (205, 565))

    draw.text((135, 815), "SCAN TO VIEW THE OFFICIAL TOP 8 SUPPORTER WALL", fill=ink_bg)
    draw.text((195, 855), f"VERIFIED BY {SITE_DOMAIN.upper()}", fill=muted)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")


@app.get("/pk/flyer.png")
async def generate_pk_flyer(host1: str, host2: str, battle_time: str = "TONIGHT 9PM"):
    h1 = await load_user(host1) or {"nickname": host1, "avatar": generated_avatar("pk", host1)}
    h2 = await load_user(host2) or {"nickname": host2, "avatar": generated_avatar("pk", host2)}

    void, star_a, star_c, ink = (5, 5, 13), (127, 224, 255), (255, 79, 216), (238, 240, 255)
    img = Image.new("RGB", (900, 600), color=void)
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 884, 584], outline=star_c, width=6)
    draw.text((330, 40), "X3*STAR // PK BATTLE", fill=ink)
    draw.text((250, 80), battle_time.upper(), fill=star_a)

    async with httpx.AsyncClient(timeout=5) as client:
        for base_x, host in ((60, h1), (560, h2)):
            try:
                resp = await client.get(host["avatar"])
                av = Image.open(io.BytesIO(resp.content)).convert("RGB").resize((280, 280))
                img.paste(av, (base_x, 140))
            except Exception:
                draw.rectangle([base_x, 140, base_x + 280, 420], fill=(14, 14, 28))
    draw.text((430, 250), "VS", fill=star_c)
    draw.text((190, 445), h1["nickname"][:24], fill=star_a)
    draw.text((600, 445), h2["nickname"][:24], fill=star_c)
    draw.text((250, 520), f"POWERED BY {SITE_DOMAIN.upper()}", fill=ink)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")


# ==============================================================================
# PK battle prediction polls
# ==============================================================================
@app.get("/pk/match/{host1}-vs-{host2}", response_class=HTMLResponse)
async def pk_prediction_page(request: Request, host1: str, host2: str):
    h1 = await load_user(host1) or {
        "bigo_id": host1, "nickname": host1, "avatar": generated_avatar("pk", host1),
    }
    h2 = await load_user(host2) or {
        "bigo_id": host2, "nickname": host2, "avatar": generated_avatar("pk", host2),
    }

    match_key = f"pk_poll:{host1}:{host2}"
    v1 = int(await r.hget(match_key, "v1") or 1)
    v2 = int(await r.hget(match_key, "v2") or 1)
    total = v1 + v2
    pct1 = round((v1 / total) * 100)
    pct2 = 100 - pct1

    return templates.TemplateResponse(request, "pk_poll.html", {
        "request": request,
        "h1": h1,
        "h2": h2,
        "v1": v1,
        "v2": v2,
        "pct1": pct1,
        "pct2": pct2,
        "domain": SITE_DOMAIN,
    })


@app.post("/pk/match/{host1}-vs-{host2}/vote")
async def vote_pk_match(
    request: Request,
    host1: str,
    host2: str,
    side: str = Form(...),
    voter_id: str = Form(""),
):
    if side not in ("v1", "v2"):
        raise HTTPException(status_code=400, detail="Invalid side.")

    voter_id = voter_id.strip()
    if voter_id:
        # Anyone may vote. A vote that claims a bonus for an ID must come from that ID's owner.
        require_linked_owner(require_account(request), voter_id)

    match_key = f"pk_poll:{host1}:{host2}"
    await r.hincrby(match_key, side, 1)

    bonus_awarded = False
    if voter_id:
        vote_lock = f"pk_voted:{host1}:{host2}:{voter_id}"
        if not await r.exists(vote_lock):
            user = await load_bigo_user(voter_id)
            if user:
                await r.setex(vote_lock, 86400, "1")
                user["points"] += PK_VOTE_BONUS
                await save_user(user)
                await update_queue_rank(user)
                bonus_awarded = True

    return {"status": "voted", "bonus_awarded": bonus_awarded}


# ==============================================================================
# Profiles, Top 8 cards, and the multi-app link hub
# ==============================================================================
async def render_profile(request: Request, platform: str, user_id: str):
    platform = get_platform(platform)
    raw = await r.get(f"user:{platform}:{user_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="Creator profile not found.")
    user = json.loads(raw)
    rank, rank_platform = await find_rank(user_id)
    rank_num = (rank + 1) if rank is not None else None
    p_meta = PLATFORMS.get(rank_platform or platform, PLATFORMS[platform])
    return templates.TemplateResponse(request, "profile.html", {
        "request": request,
        "user": user,
        "platform": platform,
        "p_meta": p_meta,
        "platforms": PLATFORMS,
        "rank": rank_num or "--",
        "domain": SITE_DOMAIN,
        # Decides which edit tools the page renders at all. Non-owners never receive them.
        "viewer": viewer_state(current_account(request), user_id, platform),
    })


@app.get("/u/{bigo_id}", response_class=HTMLResponse)
async def custom_profile(request: Request, bigo_id: str):
    return await render_profile(request, "bigo", bigo_id)


@app.get("/u/{platform}/{user_id}", response_class=HTMLResponse)
async def universal_profile(request: Request, platform: str, user_id: str):
    return await render_profile(request, platform, user_id)


@app.post("/u/{bigo_id}/customize")
async def save_customization(
    bigo_id: str,
    bio_headline: str = Form(""),
    top8_ids: str = Form(""),
    account: dict = Depends(require_account),
):
    require_linked_owner(account, bigo_id)
    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user["theme"] = "x3star"
    user["bio_headline"] = bio_headline[:120]
    user["top8"] = [x.strip() for x in top8_ids.split(",") if x.strip()][:8]
    await save_user(user)
    return {"status": "saved"}


@app.post("/u/{platform}/{user_id}/links")
async def save_multi_app_links(
    platform: str,
    user_id: str,
    linked_apps_json: str = Form("{}"),
    account: dict = Depends(require_account),
):
    platform = get_platform(platform)
    require_linked_owner(account, user_id, platform)
    raw = await r.get(f"user:{platform}:{user_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="User not found.")
    user = json.loads(raw)
    try:
        parsed = json.loads(linked_apps_json)
        clean_links = {k: str(v).strip()[:40] for k, v in parsed.items() if k in PLATFORMS and str(v).strip()}
    except Exception:
        clean_links = {}

    user["linked_apps"] = clean_links
    await r.set(f"user:{platform}:{user_id}", json.dumps(user))
    return {"status": "saved", "linked_apps": clean_links}


@app.post("/u/{bigo_id}/scout-toggle")
async def toggle_agency_scout(
    bigo_id: str,
    open_to_agency: int = Form(...),
    contact_handle: str = Form(""),
    account: dict = Depends(require_account),
):
    require_linked_owner(account, bigo_id)
    raw = await r.get(f"user:bigo:{bigo_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="User not found.")
    user = json.loads(raw)
    user["open_to_agency"] = bool(open_to_agency)
    user["agency_contact"] = contact_handle.strip()[:64]
    await r.set(f"user:bigo:{bigo_id}", json.dumps(user))

    if user["open_to_agency"]:
        await r.sadd("scouts:available", bigo_id)
    else:
        await r.srem("scouts:available", bigo_id)
    return {"status": "updated", "open_to_agency": user["open_to_agency"]}


# ==============================================================================
# Agency network: scouts, bounty, affiliate
# ==============================================================================
@app.get("/scouts", response_class=HTMLResponse)
async def talent_scouts_directory(request: Request, pass_key: str = ""):
    valid_pass = False
    if pass_key and (admin_authorized(pass_key) or await r.exists(f"scout_pass:{pass_key}")):
        valid_pass = True

    talent_ids = await r.smembers("scouts:available")
    talents = []
    for bid in talent_ids:
        raw = await r.get(f"user:bigo:{bid}")
        if raw:
            talents.append(json.loads(raw))

    return templates.TemplateResponse(request, "scouts.html", {
        "request": request,
        "talents": talents,
        "unlocked": valid_pass,
        "domain": SITE_DOMAIN,
        "agency_brand": AGENCY_BRAND_NAME,
        "my_agency_links": MY_AGENCY_LINKS,
        "platforms": PLATFORMS,
    })


@app.post("/admin/scout-pass/create")
async def create_scout_pass(secret: str = Form(...), agency_name: str = Form(...), days: int = Form(30)):
    if not admin_authorized(secret):
        raise HTTPException(status_code=403, detail="Unauthorized")
    token = f"SCOUT-{os.urandom(4).hex().upper()}"
    await r.setex(f"scout_pass:{token}", days * 86400, agency_name)
    return {"scout_pass_key": token, "agency": agency_name, "valid_days": days}


@app.get("/bounty", response_class=HTMLResponse)
async def agency_bounty_board(request: Request):
    raw_leaders = await r.zrevrange("bounty:agency_board", 0, 19, withscores=True)
    prize_pool = await r.get("bounty:prize_text") or "$100 USDT + 30-Day Agency Banner"
    leaders = []

    for idx, (bid, count) in enumerate(raw_leaders, start=1):
        u = await load_user(bid) or {"nickname": bid, "avatar": generated_avatar("bounty", bid)}
        leaders.append({
            "rank": idx,
            "bigo_id": bid,
            "nickname": u["nickname"],
            "avatar": u["avatar"],
            "family": u.get("family_tag", "INDEPENDENT"),
            "recruits": int(count),
        })

    return templates.TemplateResponse(request, "bounty.html", {
        "request": request,
        "leaders": leaders,
        "prize_pool": prize_pool,
        "domain": SITE_DOMAIN,
    })


@app.post("/admin/bounty/configure")
async def configure_bounty(
    secret: str = Form(...),
    prize_text: str = Form("$100 USDT + 30-Day Agency Banner"),
    reset_scores: int = Form(0),
):
    if not admin_authorized(secret):
        raise HTTPException(status_code=403, detail="Unauthorized")
    await r.set("bounty:prize_text", prize_text)
    if reset_scores:
        await r.delete("bounty:agency_board")
    return {"status": "updated", "prize_pool": prize_text, "reset": bool(reset_scores)}


@app.post("/agency/claim-bonus")
async def claim_agency_signup_bonus(
    bigo_id: str = Form(...),
    target_app: str = Form(...),
    new_app_id: str = Form(...),
    account: dict = Depends(require_account),
):
    """Awards +50 points and a 48-hour VIP pin for joining our official agency."""
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    target_app = get_platform(target_app)
    new_app_id = new_app_id.strip()

    if not new_app_id:
        raise HTTPException(status_code=400, detail="Enter your new ID from that app first.")

    lock_key = f"agency_bonus_claimed:{target_app}:{bigo_id}"
    if await r.exists(lock_key):
        raise HTTPException(status_code=400, detail="Agency signup bonus already claimed for this app.")

    raw = await r.get(f"user:bigo:{bigo_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="Board the train with your primary ID first.")

    await r.set(lock_key, new_app_id)
    user = json.loads(raw)
    now = int(time.time())

    user["points"] = int(user.get("points", 0)) + 50
    user["vip_until"] = max(now, int(user.get("vip_until", 0))) + (48 * 3600)
    user["vip_warned"] = False
    user["is_verified"] = True

    linked = user.get("linked_apps", {})
    linked[target_app] = new_app_id
    user["linked_apps"] = linked

    await r.set(f"user:bigo:{bigo_id}", json.dumps(user))
    await update_queue_rank(user, "bigo")

    ticket = {
        "primary_id": bigo_id,
        "app": target_app,
        "new_app_id": new_app_id,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }
    await r.lpush("admin:agency_recruits", json.dumps(ticket))

    admin_chat = os.getenv("ADMIN_TG_CHAT_ID", "")
    if admin_chat:
        await r.rpush("tg:notifications", json.dumps({
            "chat_id": int(admin_chat),
            "text": (
                f"New agency host recruit. App: {PLATFORMS[target_app]['name']}. "
                f"New host ID: {new_app_id} (primary: {bigo_id})."
            ),
        }))

    return {
        "status": "bonus_awarded",
        "points": user["points"],
        "message": f"+50 points and a 48-hour VIP pin activated for joining {PLATFORMS[target_app]['name']}.",
    }


@app.get("/affiliate", response_class=HTMLResponse)
async def affiliate_dashboard(request: Request):
    raw_earners = await r.zrevrange("affiliate:top_earners", 0, 9, withscores=True)
    top_affiliates = []
    for bid, total in raw_earners:
        u = await load_user(bid) or {"nickname": bid, "avatar": generated_avatar("affiliate", bid)}
        top_affiliates.append({
            "bigo_id": bid,
            "nickname": u["nickname"],
            "avatar": u["avatar"],
            "earned": f"{total:.2f}",
        })

    return templates.TemplateResponse(request, "affiliate.html", {
        "request": request,
        "domain": SITE_DOMAIN,
        "top_affiliates": top_affiliates,
    })


@app.get("/api/affiliate/me")
async def get_affiliate_stats(account: dict = Depends(require_account)):
    """Balances for the signed-in account's linked Bigo ID. There is no lookup by ID."""
    bigo_id = account.get("bigo_id") or ""
    require_linked_owner(account, bigo_id)
    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="Board the train first.")
    return {
        "balance": float(user.get("affiliate_balance", 0.0)),
        "total_earned": float(user.get("affiliate_total_earned", 0.0)),
        "referrals": int(user.get("ripple_count", 0)),
    }


@app.post("/affiliate/convert-vip")
async def convert_affiliate_to_vip(request: Request, bigo_id: str = Form(...)):
    """Converts $1.50 of affiliate balance into a 24-hour VIP pin."""
    if not CASHOUTS_ENABLED:
        raise HTTPException(status_code=503, detail=CASHOUTS_PAUSED_DETAIL)
    account = require_account(request)
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    bal = float(user.get("affiliate_balance", 0.0))
    if bal < AFFILIATE_VIP_CONVERT_USD:
        raise HTTPException(status_code=400, detail=f"Need at least ${AFFILIATE_VIP_CONVERT_USD:.2f} in affiliate balance.")

    user["affiliate_balance"] = round(bal - AFFILIATE_VIP_CONVERT_USD, 2)
    now = int(time.time())
    user["vip_until"] = max(now, int(user.get("vip_until", 0))) + 86400
    user["vip_warned"] = False
    await save_user(user)
    await update_queue_rank(user)
    return {"status": "converted", "new_balance": user["affiliate_balance"]}


@app.post("/affiliate/payout")
async def request_affiliate_payout(
    request: Request,
    bigo_id: str = Form(...),
    method: str = Form(...),
    destination: str = Form(...),
):
    if not CASHOUTS_ENABLED:
        raise HTTPException(status_code=503, detail=CASHOUTS_PAUSED_DETAIL)
    account = require_account(request)
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    bal = float(user.get("affiliate_balance", 0.0))
    if bal < AFFILIATE_PAYOUT_MIN_USD:
        raise HTTPException(
            status_code=400,
            detail=f"Minimum cashout is ${AFFILIATE_PAYOUT_MIN_USD:.2f}, or convert ${AFFILIATE_VIP_CONVERT_USD:.2f} to a 24h VIP pin anytime.",
        )

    user["affiliate_balance"] = 0.0
    await save_user(user)

    payout_ticket = {
        "bigo_id": bigo_id,
        "amount_usd": round(bal, 2),
        "method": method.strip()[:30],
        "destination": destination.strip()[:100],
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }
    await r.rpush("admin:payout_requests", json.dumps(payout_ticket))
    return {"status": "payout_queued", "amount": payout_ticket["amount_usd"]}


# ==============================================================================
# Live multi-guest tournament room
# ==============================================================================
@app.get("/tournament", response_class=HTMLResponse)
async def tournament_page(request: Request):
    """Live board for the multi-guest Train & PK Tournament room."""
    t_raw = await r.get("tournament:config")
    tournament = json.loads(t_raw) if t_raw else None

    riders = []
    now = int(time.time())
    for idx, uid in enumerate(await r.zrevrange("train:queue:bigo", 0, 4), start=1):
        raw = await r.get(f"user:bigo:{uid}")
        if raw:
            u = json.loads(raw)
            u["rank"] = idx
            u["is_vip"] = int(u.get("vip_until", 0)) > now
            riders.append(u)

    drops = []
    for d_raw in await r.lrange("tournament:code_drops", 0, 9):
        drop = json.loads(d_raw)
        drop["active"] = await r.exists(f"voucher:{drop['code']}")
        drops.append(drop)

    return templates.TemplateResponse(request, "tournament.html", {
        "request": request,
        "tournament": tournament,
        "riders": riders,
        "drops": drops,
        "domain": SITE_DOMAIN,
    })


@app.post("/admin/tournament/configure")
async def configure_tournament(
    secret: str = Form(...),
    title: str = Form("Train & PK Tournament"),
    live_note: str = Form(""),
    active: int = Form(1),
):
    """Announces (or ends) the live multi-guest tournament room."""
    if secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Unauthorized")
    if not active:
        await r.delete("tournament:config")
        return {"status": "tournament_ended"}
    config = {"title": title[:80], "live_note": live_note[:160]}
    await r.set("tournament:config", json.dumps(config))
    return {"status": "tournament_updated", "config": config}


@app.post("/admin/tournament/drop-code")
async def drop_tournament_code(
    secret: str = Form(...),
    code: str = Form(...),
    hours: int = Form(24),
    max_uses: int = Form(5),
):
    """Mints a VIP voucher and announces it as a live room code drop."""
    if secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Unauthorized")
    clean_code = code.strip().upper()[:24]
    await r.set(f"voucher:{clean_code}", json.dumps({"hours": hours, "uses_left": max_uses}))
    drop = {
        "code": clean_code,
        "hours": hours,
        "max_uses": max_uses,
        "dropped_at": datetime.now(timezone.utc).isoformat(),
    }
    await r.lpush("tournament:code_drops", json.dumps(drop))
    await r.ltrim("tournament:code_drops", 0, 19)
    return {"status": "code_dropped", "drop": drop}


# ==============================================================================
# Payments: crypto (NOWPayments) and card (Stripe)
# ==============================================================================
@app.post("/checkout/crypto")
async def create_crypto_invoice(
    bigo_id: str = Form(...),
    tier: str = Form("vip24"),
    account: dict = Depends(require_account),
):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    if not NOWPAYMENTS_API_KEY:
        raise HTTPException(status_code=503, detail="Crypto payments are not configured yet.")
    if tier not in VIP_TIERS:
        raise HTTPException(status_code=400, detail="Invalid VIP tier.")
    if not await load_bigo_user(bigo_id):
        raise HTTPException(status_code=404, detail="Board the train with your creator ID first.")

    plan = VIP_TIERS[tier]
    payload = {
        "price_amount": plan["price"],
        "price_currency": "usd",
        "order_id": f"{tier}_{bigo_id}_{int(time.time())}",
        "order_description": f"{plan['label']} for creator ID {bigo_id}",
        "ipn_callback_url": f"https://{SITE_DOMAIN}/webhook/crypto",
        "success_url": f"https://{SITE_DOMAIN}/?vip_success=1",
        "cancel_url": f"https://{SITE_DOMAIN}/",
    }

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://api.nowpayments.io/v1/invoice",
            headers={"x-api-key": NOWPAYMENTS_API_KEY, "Content-Type": "application/json"},
            json=payload,
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Payment gateway error. Try again.")
        data = resp.json()
        return {"invoice_url": data.get("invoice_url")}


@app.post("/webhook/crypto")
async def crypto_payment_webhook(request: Request, x_nowpayments_sig: str = Header(None)):
    if not NOWPAYMENTS_IPN_SECRET:
        raise HTTPException(status_code=503, detail="Crypto webhooks are not configured yet.")
    body = await request.body()
    expected_sig = hmac.new(NOWPAYMENTS_IPN_SECRET.encode(), body, hashlib.sha512).hexdigest()
    if not x_nowpayments_sig or not hmac.compare_digest(expected_sig, x_nowpayments_sig):
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(body)
    if payload.get("payment_status") in ("finished", "confirmed"):
        parts = payload.get("order_id", "").split("_")  # format: tier_bigoid_timestamp
        if len(parts) >= 2 and parts[0] in VIP_TIERS:
            await fulfill_vip_purchase(parts[1], parts[0])
    return {"status": "ok"}


@app.post("/checkout/stripe")
async def create_stripe_checkout(
    bigo_id: str = Form(...),
    tier: str = Form("vip24"),
    account: dict = Depends(require_account),
):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    if not STRIPE_SECRET_KEY:
        raise HTTPException(status_code=503, detail="Card payments are not configured yet.")
    if tier not in VIP_TIERS:
        raise HTTPException(status_code=400, detail="Invalid VIP tier.")
    if not await load_bigo_user(bigo_id):
        raise HTTPException(status_code=404, detail="Board the train with your creator ID first.")

    plan = VIP_TIERS[tier]
    try:
        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            mode="payment",
            line_items=[{
                "price_data": {
                    "currency": "usd",
                    "unit_amount": int(round(plan["price"] * 100)),
                    "product_data": {
                        "name": f"X3·STAR Creator Spotlight — {plan['label']}",
                        "description": f"Priority directory pin for creator ID: {bigo_id}",
                    },
                },
                "quantity": 1,
            }],
            metadata={"bigo_id": bigo_id, "tier": tier},
            success_url=f"https://{SITE_DOMAIN}/?vip_success=1",
            cancel_url=f"https://{SITE_DOMAIN}/",
        )
        return {"checkout_url": session.url}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Stripe error: {str(e)}")


@app.post("/webhook/stripe")
async def stripe_webhook(request: Request, stripe_signature: str = Header(None)):
    if not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Stripe webhooks are not configured yet.")
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, stripe_signature, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        meta = session.get("metadata", {})
        bigo_id = meta.get("bigo_id")
        tier_key = meta.get("tier")
        if bigo_id and tier_key:
            await fulfill_vip_purchase(bigo_id, tier_key)

    return {"status": "ok"}


# ==============================================================================
# Vouchers, banner, admin telemetry
# ==============================================================================
@app.post("/voucher/redeem")
async def redeem_voucher(
    bigo_id: str = Form(...),
    code: str = Form(...),
    account: dict = Depends(require_account),
):
    bigo_id = bigo_id.strip()
    require_linked_owner(account, bigo_id)
    clean_code = code.strip().upper()

    if await r.sismember(f"voucher_used:{clean_code}", bigo_id):
        raise HTTPException(status_code=400, detail="You already redeemed this promo code.")

    v_raw = await r.get(f"voucher:{clean_code}")
    if not v_raw:
        raise HTTPException(status_code=404, detail="Invalid or expired promo code.")

    voucher = json.loads(v_raw)
    if voucher["uses_left"] <= 0:
        await r.delete(f"voucher:{clean_code}")
        raise HTTPException(status_code=400, detail="This promo code has reached its max uses.")

    user = await load_bigo_user(bigo_id)
    if not user:
        raise HTTPException(status_code=404, detail="Board the train first.")

    voucher["uses_left"] -= 1
    if voucher["uses_left"] <= 0:
        await r.delete(f"voucher:{clean_code}")
    else:
        await r.set(f"voucher:{clean_code}", json.dumps(voucher))

    await r.sadd(f"voucher_used:{clean_code}", bigo_id)

    now = int(time.time())
    user["vip_until"] = max(now, int(user.get("vip_until", 0))) + int(voucher["hours"]) * 3600
    user["vip_warned"] = False
    await save_user(user)
    await update_queue_rank(user)

    return {"status": "redeemed", "hours_added": voucher["hours"]}


@app.post("/admin/voucher/create")
async def create_voucher(
    secret: str = Form(...),
    code: str = Form(...),
    hours: int = Form(24),
    max_uses: int = Form(1),
):
    if not admin_authorized(secret):
        raise HTTPException(status_code=403, detail="Unauthorized")
    clean_code = code.strip().upper()
    voucher_data = {"hours": hours, "uses_left": max_uses}
    await r.set(f"voucher:{clean_code}", json.dumps(voucher_data))
    return {"status": "voucher_created", "code": clean_code, "details": voucher_data}


@app.post("/admin/banner")
async def set_agency_banner(
    secret: str = Form(...),
    title: str = Form(...),
    subtitle: str = Form(...),
    link_url: str = Form(...),
    active: int = Form(1),
):
    if not admin_authorized(secret):
        raise HTTPException(status_code=403, detail="Unauthorized")
    if not active:
        await r.delete("site:agency_banner")
        return {"status": "banner_disabled"}

    banner = {"title": title, "subtitle": subtitle, "link_url": link_url}
    await r.set("site:agency_banner", json.dumps(banner))
    return {"status": "banner_updated", "banner": banner}


@app.post("/admin/family-wars/reset")
async def reset_family_wars(secret: str = Form(...)):
    if not admin_authorized(secret):
        raise HTTPException(status_code=403, detail="Unauthorized")
    await r.delete("family:wars")
    return {"status": "family_wars_reset"}


@app.get("/admin/stats", response_class=HTMLResponse)
async def admin_stats(request: Request, key: str = ""):
    if not admin_authorized(key):
        raise HTTPException(status_code=403, detail="Invalid admin key")

    now = int(time.time())
    queue_size = 0
    active_vips = 0
    live_now = 0
    for plat in PLATFORMS:
        queue_size += await r.zcard(f"train:queue:{plat}")
        for uid in await r.zrevrange(f"train:queue:{plat}", 0, 99):
            raw = await r.get(f"user:{plat}:{uid}")
            if raw:
                u = json.loads(raw)
                if int(u.get("vip_until", 0)) > now:
                    active_vips += 1
                if u.get("is_live"):
                    live_now += 1

    payouts = []
    for p_raw in await r.lrange("admin:payout_requests", 0, 49):
        payouts.append(json.loads(p_raw))

    recruits = []
    for rec_raw in await r.lrange("admin:agency_recruits", 0, 49):
        recruits.append(json.loads(rec_raw))

    return templates.TemplateResponse(request, "admin.html", {
        "request": request,
        "admin_key": key,
        "growth_counters": await run_in_threadpool(growth_report),
        "stats": {
            "total_users": len(await r.keys("user:*")),
            "queue_size": queue_size,
            "active_vips": active_vips,
            "live_now": live_now,
            "vip_sales": int(await r.get("stats:vip_sales_count") or 0),
            "gross_rev": f"{float(await r.get('stats:gross_revenue_usd') or 0.0):.2f}",
            "scrape_ok": int(await r.get("stats:scrape_success") or 0),
            "scrape_err": int(await r.get("stats:scrape_errors") or 0),
        },
        "payouts": payouts,
        "recruits": recruits,
    })


# ==============================================================================
# OBS widget, city feed, sitemap
# ==============================================================================
@app.get("/widget/{bigo_id}", response_class=HTMLResponse)
async def obs_stream_widget(request: Request, bigo_id: str):
    raw = await r.get(f"user:bigo:{bigo_id}")
    if not raw:
        raise HTTPException(status_code=404, detail="Rider not found.")
    user = json.loads(raw)
    rank = await r.zrevrank("train:queue:bigo", bigo_id)
    rank_num = (rank + 1) if rank is not None else "--"

    return templates.TemplateResponse(request, "widget.html", {
        "request": request,
        "user": user,
        "rank": rank_num,
        "domain": SITE_DOMAIN,
    })


@app.get("/api/city/data")
async def get_city_map_data(app: str = "bigo"):
    """Feeds live rider towers, VIP heights, and raid status to the Three.js city."""
    platform = get_platform(app)
    p_meta = PLATFORMS[platform]
    top_ids = await r.zrevrange(f"train:queue:{platform}", 0, 39)
    now = int(time.time())
    buildings = []

    for idx, uid in enumerate(top_ids, start=1):
        raw = await r.get(f"user:{platform}:{uid}")
        if not raw:
            continue
        u = json.loads(raw)
        is_vip = int(u.get("vip_until", 0)) > now
        buildings.append({
            "rank": idx,
            "id": uid,
            "nickname": u.get("nickname", uid),
            "avatar": u.get("avatar", ""),
            "is_live": bool(u.get("is_live", False)),
            "is_vip": is_vip,
            "points": int(u.get("points", 1)),
            "ripples": int(u.get("ripple_count", 0)),
            "profile_url": p_meta["url_tpl"].format(id=uid),
            "card_url": f"/u/{platform}/{uid}",
        })

    return {
        "platform": platform,
        "platform_name": p_meta["name"],
        "buildings": buildings,
    }
