"""Offline smoke test: boots the app against fakeredis and exercises every route.

Run:  .venv/bin/python smoke_test.py

Rider actions need a logged-in account that linked the Bigo ID. This script creates
two accounts, links test01 and test02 through the same code the site uses, and sends
each rider's requests with that account's session cookie.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ["ADMIN_SECRET"] = "test_admin_key_0123"  # 16+ characters: admin_authorized fails closed below that
os.environ["SITE_DOMAIN"] = "x3star.net"
os.environ["SECURE_COOKIES"] = "0"  # TestClient speaks plain http
os.environ["SOCIAL_DB_PATH"] = str(ROOT / "data" / "smoke-social.db")
for suffix in ("", "-wal", "-shm"):
    Path(os.environ["SOCIAL_DB_PATH"] + suffix).unlink(missing_ok=True)

import fakeredis.aioredis
from fastapi.testclient import TestClient

import main
from social import accounts
from social.routes import SESSION_COOKIE

fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
main.r = fake


async def offline_profile(bigo_id: str) -> dict:
    """Joining a new Bigo ID would scrape bigo.tv. The offline test never leaves the machine."""
    return {"exists": True, "nickname": bigo_id, "avatar": "", "is_live": False}


main.fetch_bigo_profile = offline_profile

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def form(**kw):
    return kw


def rider_client(username: str, linked_id: str | None) -> TestClient:
    """A client signed in as an account that linked linked_id through the real link code path."""
    now = int(time.time())
    account_id = accounts.create_account(username, "smoke-password-1", now)
    if linked_id is not None:
        claim = accounts.start_link_claim(account_id, linked_id, now)
        assert accounts.complete_link(account_id, linked_id, claim["code"], now) is True
    client = TestClient(main.app)
    client.cookies.set(SESSION_COOKIE, accounts.create_session(account_id, now))
    return client


client = TestClient(main.app)  # anonymous visitor
owner1 = rider_client("smoke_one", "test01")
owner2 = rider_client("smoke_two", "test02")
unlinked = rider_client("smoke_none", None)

# --- static + landing -------------------------------------------------------
res = client.get("/static/tokens.css")
check("static tokens.css", res.status_code == 200 and "--star-a" in res.text)
res = client.get("/static/account-link.js")
check("static account-link.js", res.status_code == 200 and "x3:account" in res.text)

res = client.get("/")
check("landing 200", res.status_code == 200)
check("landing copy", "Your people." in res.text)
check("landing nav", "/contact" in res.text and 'href="/account"' in res.text)
check("city importmap", "three@0.160.0" in client.get("/city").text)

# --- accounts ---------------------------------------------------------------------
res = client.get("/api/me")
check("api/me anonymous", res.json() == {"logged_in": False, "username": None, "bigo_id": None})
res = owner1.get("/api/me")
check("api/me linked", res.json()["bigo_id"] == "test01")
res = unlinked.get("/api/me")
check("api/me unlinked", res.json()["logged_in"] is True and res.json()["bigo_id"] is None)

# --- seed demo data via the offline fallback path ---------------------------
import scraper
import auto_seed
scraper.r = fake
auto_seed.r = fake
asyncio.run(auto_seed.seed_database())

res = client.get("/api/city/data?app=bigo")
city = res.json()
check("seeded bigo queue", res.status_code == 200 and len(city["buildings"]) >= 8)

# --- train terminal ----------------------------------------------------------
res = client.get("/train")
check("train 200", res.status_code == 200)
check("train shows riders", "RANK #" in res.text and res.text.count("rider-row") >= 8)
check("train tabs", "Poppo Live" in res.text)

res = client.get("/?app=poppo")
check("subdomain-style app switch", res.status_code == 200 and "POPPO LIVE" in res.text.upper())

res = client.get("/api/city/data?app=bigo")
city = res.json()
check("city data", res.status_code == 200 and len(city["buildings"]) >= 5)

# --- boarding: only linked Bigo IDs, and only by their owner -----------------------
check("anonymous join refused", client.post("/join", data=form(bigo_id="test01", platform="bigo")).status_code == 401)
check("unlinked join refused", unlinked.post("/join", data=form(bigo_id="test01", platform="bigo")).status_code == 403)
check("join someone else's ID refused", owner1.post("/join", data=form(bigo_id="test02", platform="bigo")).status_code == 403)
check("other platforms refused for now", owner1.post("/join", data=form(bigo_id="test01", platform="poppo")).status_code == 403)

r1 = owner1.post("/join", data=form(bigo_id="test01", platform="bigo")).json()
check("join bigo as owner", r1["status"] == "joined" and r1["user"]["points"] == 3)

r2 = owner2.post("/join", data=form(bigo_id="test02", platform="bigo", ref="test01")).json()
check("join with ref", r2["status"] == "joined")

ref_pts = owner1.post("/join", data=form(bigo_id="test01", platform="bigo")).json()["user"]["points"]
check("referrer credited", ref_pts >= 8, f"points={ref_pts}")

s = owner2.post("/follow/start", data=form(follower_id="test02", target_id="test01", platform="bigo"))
check("follow start", s.status_code == 200)
# Backdate the timer so the 5s guard passes instantly.
asyncio.run(fake.set("pending:bigo:test02:test01", str(int(time.time()) - 10)))
v = owner2.post("/follow/verify", data=form(follower_id="test02", target_id="test01", platform="bigo"))
check("follow verify", v.status_code == 200 and v.json()["points_earned"] == 1)
check("follow verify as someone else refused",
      owner1.post("/follow/verify", data=form(follower_id="test02", target_id="test01", platform="bigo")).status_code == 403)

dup = owner2.post("/follow/start", data=form(follower_id="test02", target_id="test01", platform="bigo"))
check("duplicate follow blocked", dup.status_code == 400)

# --- daily loop ---------------------------------------------------------------
d = owner2.get("/api/daily/status/test02")
check("daily status", d.status_code == 200 and d.json()["quests"][0]["key"] == "follow_3")
check("daily status anonymous refused", client.get("/api/daily/status/test02").status_code == 401)
si = owner2.post("/daily/signin", data=form(bigo_id="test02"))
check("daily signin", si.status_code == 200 and si.json()["day"] == 1)
si2 = owner2.post("/daily/signin", data=form(bigo_id="test02"))
check("signin cooldown", si2.status_code == 400)
check("signin for someone else refused", owner1.post("/daily/signin", data=form(bigo_id="test02")).status_code == 403)
sp = owner2.post("/spin/daily", data=form(bigo_id="test02"))
check("spin gated on 3 follows", sp.status_code == 400)

# --- raid -----------------------------------------------------------------------
rs = client.get("/api/raid/status")
check("raid status", rs.status_code == 200 and "seconds_remaining" in rs.json())
rj = owner2.post("/raid/join-drop", data=form(bigo_id="test02"))
check("raid join", rj.status_code == 200 and rj.json()["new_points"] >= 4)

# --- vip + voucher ------------------------------------------------------------------
# Top up test02 so it can afford the 15-point pin.
_u = owner2.post("/join", data=form(bigo_id="test02", platform="bigo")).json()["user"]
_u["points"] = 20
asyncio.run(fake.set("user:bigo:test02", json.dumps(_u)))

bv = owner2.post("/boost/vip", data=form(bigo_id="test02", platform="bigo"))
check("vip boost (enough pts)", bv.status_code == 200, bv.text)
bv2 = owner2.post("/boost/vip", data=form(bigo_id="test02", platform="bigo"))
check("vip boost blocked when broke", bv2.status_code == 400)

asyncio.run(fake.set("voucher:TESTVIP", json.dumps({"hours": 24, "uses_left": 2})))
vr = owner2.post("/voucher/redeem", data=form(bigo_id="test02", code="testvip"))
check("voucher redeem", vr.status_code == 200 and vr.json()["hours_added"] == 24)
vr2 = owner2.post("/voucher/redeem", data=form(bigo_id="test02", code="TESTVIP"))
check("voucher double-redeem blocked", vr2.status_code == 400)
check("voucher for someone else refused",
      owner1.post("/voucher/redeem", data=form(bigo_id="test02", code="TESTVIP")).status_code == 403)

# --- payments disabled without keys --------------------------------------------------
c1 = owner2.post("/checkout/crypto", data=form(bigo_id="test02", tier="vip24"))
c2 = owner2.post("/checkout/stripe", data=form(bigo_id="test02", tier="vip24"))
check("crypto checkout gated", c1.status_code == 503)
check("stripe checkout gated", c2.status_code == 503)
check("crypto checkout for someone else refused",
      owner1.post("/checkout/crypto", data=form(bigo_id="test02", tier="vip24")).status_code == 403)

# --- affiliate: no lookup by ID, the account's own ledger only ---------------------------
check("affiliate by id is gone", client.get("/api/affiliate/test01").status_code == 404)
check("affiliate me anonymous refused", client.get("/api/affiliate/me").status_code == 401)
check("affiliate me as owner", owner1.get("/api/affiliate/me").status_code == 200)

# --- pages ---------------------------------------------------------------------------
for path in ["/scouts", "/bounty", "/affiliate", "/contact", "/sitemap.xml", "/ripple/test01", "/login", "/signup"]:
    res = client.get(path)
    check(f"GET {path}", res.status_code == 200)

res = client.get("/u/test01")
check("profile page", res.status_code == 200 and "test01" in res.text)
check("profile hides edit tools from visitors",
      'id="bioHeadline"' not in res.text and 'onclick="saveCard()"' not in res.text and "Log in</a> to edit" in res.text)
check("profile shows edit tools to owner", 'id="bioHeadline"' in owner1.get("/u/test01").text)
lk = owner1.post(
    "/u/bigo/test01/links",
    data=form(linked_apps_json='{"bigo": "9090909", "tango": "tango_test"}'),
)
check("save linked apps", lk.status_code == 200 and lk.json()["linked_apps"]["bigo"] == "9090909")
check("save linked apps as someone else refused",
      owner2.post("/u/bigo/test01/links", data=form(linked_apps_json="{}")).status_code == 403)
cu = owner1.post("/u/test01/customize", data=form(bio_headline="Riding the wave", top8_ids="a, b, c"))
check("customize card", cu.status_code == 200)
check("customize someone else's card refused",
      owner2.post("/u/test01/customize", data=form(bio_headline="x", top8_ids="")).status_code == 403)

res = client.get("/admin/stats?key=test_admin_key_0123")
check("admin stats", res.status_code == 200 and "Orbit control" in res.text)
res = client.get("/admin/stats?key=wrong")
check("admin stats gated", res.status_code == 403)

# --- tournament room --------------------------------------------------------------------
admin_key = os.environ["ADMIN_SECRET"]
res = client.get("/tournament")
check("tournament empty state", res.status_code == 200 and "No tournament running" in res.text)
tc = client.post("/admin/tournament/configure", data=form(
    secret=admin_key, title="Train & PK Tournament", live_note="Mic seats at 9PM", active=1))
check("tournament configure", tc.status_code == 200)
td = client.post("/admin/tournament/drop-code", data=form(
    secret=admin_key, code="CROWN", hours=24, max_uses=5))
check("tournament code drop", td.status_code == 200)
res = client.get("/tournament")
check("tournament live state", res.status_code == 200 and "CROWN" in res.text and "PK Tournament" in res.text)
tv = owner2.post("/voucher/redeem", data=form(bigo_id="test02", code="CROWN"))
check("tournament code redeem", tv.status_code == 200 and tv.json()["hours_added"] == 24)
bad = client.post("/admin/tournament/configure", data=form(secret="wrong", title="x", active=1))
check("tournament gated", bad.status_code == 403)

# --- png generators ----------------------------------------------------------------------
res = client.get("/flyer/test01.png")
check("flyer png", res.status_code == 200 and res.headers["content-type"] == "image/png")
res = client.get("/receipt/test01.png")
check("receipt generator closed", res.status_code == 404)
res = client.get("/pk/flyer.png?host1=test01&host2=test02")
check("pk flyer generator closed", res.status_code == 404)

res = client.get("/pk/match/test01-vs-test02")
check("pk poll page", res.status_code == 200 and "PREDICTION" in res.text.upper())
vt = owner1.post("/pk/match/test01-vs-test02/vote", data=form(side="v1", voter_id="test01"))
check("pk vote", vt.status_code == 200 and vt.json()["bonus_awarded"] is True)
check("pk vote anonymous still counts", client.post("/pk/match/test01-vs-test02/vote", data=form(side="v2")).status_code == 200)
check("pk vote bonus anonymous refused",
      client.post("/pk/match/test01-vs-test02/vote", data=form(side="v1", voter_id="test01")).status_code == 401)

# --- widget ------------------------------------------------------------------------------
seeded = asyncio.run(fake.zrevrange("train:queue:bigo", 0, 0))
res = client.get(f"/widget/{seeded[0]}")
check("obs widget", res.status_code == 200 and "RANK #" in res.text)

print()
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
