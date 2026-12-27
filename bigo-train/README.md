# X3·STAR Creator Train

The multi-app live-creator follow train, running inside the x3star design system.
Every page is styled strictly from [../project/tokens.css](../project/tokens.css):
deep-space `void`, the three star colours, Orbitron + JetBrains Mono, hard corners,
no shadows, no emoji.

## What it does

- **10 streaming orbits** (Bigo, Poppo, Tango, Mico, Chamet, Uplive, Clapper,
  Favorited, Yalla, LiveMe), each with its own Redis-ranked queue at `/train` and
  `/?app=<platform>` (or `<platform>.<domain>` subdomains).
- **Verified follow train**: follow a rider, wait 5s, claim the point. LIVE riders
  and VIP pins float to the top.
- **Ripple referrals** (`/ripple/<id>` + QR flyers), family wars, agency bounty,
  25% affiliate ledger, daily check-in and quests, mystery spin, 30-minute flash
  raids, PK prediction polls, OBS stream widget, Top 8 supporter cards, admin
  telemetry, and Stripe + NOWPayments VIP checkout (disabled until keys are set).
- **Landing page** at `/`: the three.js chrome-logo city flyover described by the
  design system, with markers for every feature.

## Layout

```
bigo-train/
  main.py            FastAPI app: all routes in one file
  scraper.py         Playwright Bigo profile / bulletin / bio verifiers
  worker.py          LIVE refresher, 48h decay, bio-link raffle, raid alerts
  tg_bot.py          Telegram companion bot (optional)
  auto_seed.py       Day-1 seeder (works offline with generated riders)
  static/tokens.css  Copied from ../project/tokens.css — the design system
  static/x3-terminal.css  Shared layout for secondary pages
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

`/` renders the 3D city. `http://localhost:8000/train` is the Bigo terminal,
`/?app=poppo` switches orbits. Boarding a *new* Bigo ID scrapes bigo.tv once
(cached 15m); other platforms create profiles directly, so they work offline.

## Offline test suite

`smoke_test.py` runs 46 checks against an in-process fake Redis — no server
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

- `GET /admin/stats?key=$ADMIN_SECRET` — telemetry dashboard.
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
