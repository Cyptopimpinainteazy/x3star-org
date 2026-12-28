# X3·STAR Creator Network

The multi-app live-creator follow train, running inside the x3star design system.
Every page is styled strictly from [../project/tokens.css](../project/tokens.css):
deep-space `void`, the three star colours, Orbitron + JetBrains Mono, hard corners,
no shadows, no emoji.

## Unified creator journey

The homepage now explains the creator community. The existing visual city is at
`/city`, the Bigo promotion queue at `/train`, and account verification at
`/account`. All use the same navigation and design tokens.

1. Visit `/creators` or `/platforms` to discover published creators.
2. Create an account at `/signup` (no Bigo account needed).
3. Open `/account/profile`, write a bio, choose an interest, and add public HTTPS
   profile/channel URLs. Twenty platform destinations are configured in
   `social/catalog.py`, including TikTok, YouTube, Twitch, Instagram and the ten
   original live platforms. Links are self-reported, not API connections or proof
   of ownership. No feeds are imported.
4. Check Publish and save. Your public address is `/creators/your_username`.
   Copy it into your bios, share it through your device's share sheet, or use the
   X/Telegram share links. Uncheck Publish and save to remove the public page.
5. Bigo owners can optionally verify ownership on `/account` and use `/train`.
   Other legacy platform queue URLs now lead to their working discovery pages.

Only published community profiles count in the new directory. Existing Redis
seed/demo riders are separate and never presented as community signups. Profile
pages are server-rendered and work without JavaScript. Public links are HTTPS,
platform restricted and marked as member content. Signup and profile pages retain
plain HTML form submission and server-side ownership/origin checks.

## Measuring acquisition

Use a tagged landing URL such as
`https://YOUR_DOMAIN/platforms/tiktok?utm_source=tiktok&utm_medium=bio`.
Only an allowlisted source is stored in a seven-day HttpOnly attribution cookie;
raw query values, IP addresses, referrers and visitor IDs are not stored. Daily
counters are retained for 90 days. Recognised sources are platform slugs plus
`direct`, `search`, `creator_share` and `other`. Medium is not stored.

Arrivals on tagged links, successful signup requests, saves of published profiles,
and outbound profile-link requests are counted. These are **request counts, not
unique people, verified followers, revenue or conversion rates**. Repeated edits
increment publishing counts. Untagged copied addresses do not identify their
source. Crawlers and repeated requests can affect counts.

The existing admin dashboard shows these daily counters. `/api/growth` provides
the same aggregates with `Authorization: Bearer $ADMIN_SECRET` (minimum 16
characters), independent of Redis. Do not place secrets in shared links.
Private account/admin/API responses are no-store and noindex.

`/sitemap.xml` includes canonical public pages and published profiles, with
1,000-profile chunks once needed. `/robots.txt` points at it. Canonical and social
metadata use configured `SITE_DOMAIN`, never incoming Host headers. Set this to
the actual production domain before deployment. Changing local code does not
publish it or submit a sitemap to a search engine.

## Verify the integration

```bash
.venv/bin/python -m pytest -q
.venv/bin/python smoke_test.py
.venv/bin/python -m compileall -q main.py social scripts tests
node --check static/community.js
.venv/bin/python scripts/verify_community.py
```

The final script needs `redis-server` and Playwright Chromium. It starts isolated
loopback Redis and HTTP processes, uses a disposable real SQLite database,
exercises browser onboarding at desktop and 390/320px sizes, checks authorization,
referral handoff, unpublish and a real Redis outage, then removes the test services
and database. It records JSON and screenshots in `../audit-artifacts/`.
Bigo proof and cached riders in that script are fixtures; it does not verify a
real external Bigo account. Its concurrent read probe is a local diagnostic,
not a production capacity guarantee. Existing services/data are left alone.

Account, public-profile and aggregate data use the existing `SOCIAL_DB_PATH` /
Docker `social_data` volume. Back up SQLite in addition to Redis. Use
`SECURE_COOKIES=0` only for local HTTP; production HTTPS keeps the default `1`.
No self-service email password recovery is configured; the signup page says so.

## Existing train and optional tools

The following original tools are preserved. Some require credentials, operator
configuration or external service access; their presence does not establish a
live integration. No social posting or device automation was activated by the
community integration.



- **10 streaming orbits** (Bigo, Poppo, Tango, Mico, Chamet, Uplive, Clapper,
  Favorited, Yalla, LiveMe), with preserved Redis data and APIs. Active boarding requires verified Bigo ownership; other platform entry links lead to creator discovery.
- **Timed follow activity**: open a rider link, wait 5s, claim a train point. This does not prove an external follow. LIVE riders
  and VIP pins float to the top.
- **Ripple referrals** (`/ripple/<id>` + QR flyers), family wars, agency bounty,
  25% affiliate ledger, daily check-in and quests, mystery spin, 30-minute flash
  raids, PK prediction polls, OBS stream widget, Top 8 supporter cards, admin
  telemetry, and Stripe + NOWPayments VIP checkout (disabled until keys are set).
- **City page** at `/city`: the preserved three.js chrome-logo city flyover, linked to the creator network.

## Layout

```
bigo-train/
  main.py            FastAPI app: all routes in one file
  scraper.py         Playwright Bigo profile / bulletin / bio verifiers
  worker.py          LIVE refresher, 48h decay, bio-link raffle, raid alerts
  tg_bot.py          Telegram companion bot (optional)
  auto_seed.py       Day-1 seeder (works offline with generated riders)
  static/tokens.css  Copied from ../project/tokens.css — the design system
  static/site.css  Shared components: buttons, tags, panels, fields, eyebrows, cursor
  static/community.css  Layout for the community pages
  static/x3-terminal.css  Layout for the secondary pages
  templates/         landing, index (train), profile, scouts, bounty,
                     affiliate, admin, contact, pk_poll, widget
```

## Run locally

```bash
cd bigo-train
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

export REDIS_URL=redis://localhost:6379   # or start one: docker run -p 6379:6379 redis:7-alpine
uvicorn main:app --reload
python auto_seed.py                       # optional demo data

# open http://localhost:8000
```

`/` renders the creator network. `/city` opens the 3D map. `http://localhost:8000/train` is the Bigo terminal;
`/?app=poppo` leads to Poppo creator discovery. Boarding a *new* Bigo ID scrapes bigo.tv once
(cached 15m); other platforms create profiles directly, so they work offline.

## Legacy offline test suite

`smoke_test.py` runs 76 checks against an in-process fake Redis — no server
needed: `pip install fakeredis && python smoke_test.py`

## Run with Docker

```bash
cp .env.example .env   # fill in what you need
docker compose up -d --build
docker compose exec -T worker python auto_seed.py
```

`setup.sh` does the same interactively (generates `ADMIN_SECRET`, syncs
`tokens.css` from `../project/`, builds, seeds). Caddy serves 80/443 with
automatic TLS for `SITE_DOMAIN` and `*.SITE_DOMAIN`, and rate-limits the
board/follow endpoints.

## Admin

- `GET /admin/stats?key=$ADMIN_SECRET` — admin page with telemetry and every control:
  broadcast, voucher, tournament room and code drop, agency bounty, agency banner,
  scout pass and family wars reset.
- `POST /admin/broadcast` — one message (up to 280 characters) to every configured
  channel: Telegram channel and groups, Discord webhooks, X, Bluesky, Mastodon and
  a Facebook Page. It takes `secret=$ADMIN_SECRET` and `text`. Missing credentials
  skip that channel and show the needed env keys. Facebook groups and Bigo Bar
  stay in their own cron scripts. See `.env.example` for the keys.
- Official social media pages — `/social` lists the site's own pages for X,
  Telegram, Discord, Bluesky, Mastodon, Facebook, Instagram, TikTok and YouTube.
  The channel list is in `social/site_social.py`. Each page URL comes from its
  `SITE_*_URL` env key in `.env.example`; an empty or invalid URL shows as "Page
  not open yet". Telegram defaults to the operations account `@x3star_ops`.
  `/social` is linked in the header and footer menus and the admin page shows
  which links are ready.
- `POST /admin/voucher/create`, `/admin/banner`, `/admin/bounty/configure`,
  `/admin/scout-pass/create`, `/admin/family-wars/reset` — all take `secret=$ADMIN_SECRET`.

## Notes

- `static/tokens.css` is a copy of the design system source of truth
  (`../project/tokens.css`). `setup.sh` refreshes it; re-copy if you change tokens.
- Payments, the Telegram bot, and Playwright scraping all no-op safely when their
  env keys are unset.
- The Redroid device-fleet automation and social auto-posters from the original
  build conversation are intentionally out of scope here; this repo ships the web
  product only.

## Getting the credentials the automation needs

Nothing here requires giving anyone your passwords — only exported cookies and
bot tokens, all of which live in `.env` or cookie files that are gitignored.
Never paste these into chats.

| What | How to get it | Where it goes |
|---|---|---|
| `bigo_cookies.json` (scout bot) | Install the "Cookie-Editor" browser extension. Log in to bigo.tv on a **secondary** account, open the extension, Export → "JSON". | `bigo-train/bigo_cookies.json` |
| `main_bigo_cookies.json` (Bar clipper) | Same flow, logged in to your **main** Bigo account. | `bigo-train/main_bigo_cookies.json` |
| `fb_cookies.json` (FB poster) | Same flow on facebook.com with a **secondary** account. | `bigo-train/fb_cookies.json` |
| `TG_BOT_TOKEN` | Telegram → message **@BotFather** → `/newbot` → copy the token. | `.env` |
| `ADMIN_TG_CHAT_ID` | Message **@userinfobot**; it replies with your numeric chat ID. | `.env` |
| `TG_PUBLIC_CHANNEL` | Create a public channel, add your bot as an **admin**. Use the `@name`. | `.env` |
| `TG_PROMO_GROUPS` | Add the bot to promo groups; list their IDs/usernames, comma separated. | `.env` |
| `DISCORD_WEBHOOKS` | Server → channel settings → Integrations → Webhooks → New → Copy URL. | `.env` |
| X (Twitter) keys | developer.x.com → your app → "Keys and tokens": generate API key+secret and Access token+secret (4 values). | `.env` |
| `FB_GROUP_URLS` | Join follow-train groups, copy their URLs, comma separated. | `.env` |
| `MAIN_BIGO_ID` | Your Bigo profile → the numeric ID in your profile link. | `.env` |
| `PROXY_LIST` (optional) | Any residential proxy provider; comma-separated `host:port` list. | `.env` |
| `ffmpeg`, `tesseract-ocr` | `sudo apt-get install -y ffmpeg tesseract-ocr` (reels, clipper, OCR co-host). | host |

Link your Telegram to your rider by messaging your bot `/link YOUR_ID` after
boarding the train. Fleet-only extras (ADB/OpenCV/pytesseract) go in
`requirements-fleet.txt`; icon crops are made with `make_templates_cv.py`.

## Automation suite

All of these ship in this folder and no-op safely until their credentials exist:

| Script | What it does | Gate |
|---|---|---|
| `scout_bot.py` | Greets small live Bigo rooms with spintax invites (18/hr ceiling, 14-day cooldown) | `bigo_cookies.json` |
| `daily_social_poster.py` | Builds the daily leaders PNG and posts it to Telegram + X | `TG_PUBLIC_CHANNEL` / `X_*` |
| `promo_broadcaster.py` | Pushes the same card to Discord webhooks + Telegram promo groups | `DISCORD_WEBHOOKS` / `TG_PROMO_GROUPS` |
| `fb_group_poster.py` | Posts the card to Facebook follow-train groups | `fb_cookies.json` + `FB_GROUP_URLS` |
| `make_promo_reel.py` | Renders a 10s 1080x1920 reel from the daily card | `ffmpeg` |
| `auto_clipper.py` | Cuts a 15s highlight from `./videos/` and posts to Bigo Bar | `main_bigo_cookies.json` |
| `bigo_app_bot.py` | Redroid fleet: daily check-in, Dino feeding, box farming, gift dumps | fleet compose |
| `stream_cohost.py` | 24/7 stream co-host: live overlay ticker + OCR chat greeter | fleet compose |
| `stream_loop.sh` | Standalone ffmpeg loop into a v4l2loopback virtual camera | `/dev/video10` |

Suggested crontab (after `docker compose up -d`):

```cron
# Daily midnight Redis backup
0 0 * * * /path/to/bigo-train/backup_redis.sh >> /path/to/bigo-train/backups/cron.log 2>&1
# Daily 8pm leaderboard card to Telegram + X
0 20 * * * cd /path/to/bigo-train && docker compose exec -T web python daily_social_poster.py >> backups/social.log 2>&1
# Twice-daily community broadcasts
0 12,20 * * * cd /path/to/bigo-train && docker compose exec -T web python promo_broadcaster.py >> backups/promo.log 2>&1
# Daily 6pm vertical reel, 7pm Facebook groups
0 18 * * * cd /path/to/bigo-train && docker compose exec -T web python make_promo_reel.py >> backups/reels.log 2>&1
0 19 * * * cd /path/to/bigo-train && docker compose exec -T worker python fb_group_poster.py >> backups/fb.log 2>&1
# Bigo Bar highlight clips 3x daily
0 11,16,21 * * * cd /path/to/bigo-train && docker compose exec -T worker python auto_clipper.py >> backups/clips.log 2>&1
```

### Device fleet (opt-in, needs a Linux host with binder/v4l2loopback)

`docker-compose.fleet.yml` adds three Redroid Android nodes plus a 24/7 stream
node, an ffmpeg virtual-camera streamer, and the co-host. Load the kernel
modules once, then run:

```bash
sudo modprobe binder_linux devices="binder,hwbinder,vndbinder"
sudo modprobe v4l2loopback devices=4 video_nr=10,11,12,13 card_label="CamBigo,CamPoppo,CamTango,CamChamet" exclusive_caps=1
docker compose -f docker-compose.yml -f docker-compose.fleet.yml up -d
```

First-time setup per node: SSH-forward port 555x, `scrcpy` in, install the Bigo
APK, log in to one secondary account, then crop the 15 UI icons listed in
`bigo_app_bot.py` into `templates_cv/`. Fleet-only Python extras live in
`requirements-fleet.txt`. Bigo actively monitors automated tapping — run the
fleet on secondary accounts, never your primary.
