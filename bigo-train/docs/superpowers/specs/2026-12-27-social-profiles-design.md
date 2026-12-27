# Social profiles: design

Date: 2026-12-27
Project: `bigo-train/` (X3·STAR Creator Train)
Status: approach approved in conversation ("yes perfect"). One decision is still open: see **Open decision: who can act for a Bigo ID**.

## Intent

Give creators a MySpace-style home base on x3star. People customise a profile, pin a Top 8 of friends who have accepted them, leave comments on a wall, post bulletins, send private mail, share photos, play a profile song, and join groups. Later, posts, photos and comments from other platforms appear on the same profile.

Why accounts come first: the current profile and money routes trust whatever ID the request carries. Anyone can edit any rider card, pin links, switch on an agency listing with any contact handle, or queue an affiliate cash-out to a destination of their choice. Mail, friends and comments mean nothing until the server knows who is writing.

## Goals

1. No route writes to another person's profile, mail, points or money without a login that owns that identity.
2. Accounts with a username and password. A Bigo ID is optional on an account and is proven by a one-time code posted on bigo.tv.
3. Social core: Top 8 (accepted friends only), wall comments, bulletins, private mail, photo albums, profile-song embeds, skins built from the design tokens.
4. Groups and a friends feed.
5. Connectors to other platforms, open protocols first.

## Non-goals (for now)

- Outbound auto-posting to other platforms. `README.md` rules it out, and this design keeps that rule. Pulling content in is treated as a separate question.
- Hosting user audio. Profile songs are embeds.
- Scraping closed networks (Instagram, Facebook, X, TikTok). Their terms forbid it. Official APIs with the user's consent come later, once developer accounts exist.
- Email delivery. No mail provider is configured, so there are no email sign-ins and no self-service password reset in phase 1.
- Changes to the train: Redis rankings, queues, points, scraping and the landing page stay as they are.

## Anti-goals

- User-pasted HTML, CSS or JavaScript on profiles. MySpace allowed it, and the 2005 Samy worm spread through that channel. Profiles get skins chosen from the palette and fonts only.
- A "verified" badge that anyone can earn without proof.
- A Top 8 that lists people who never agreed.
- Any caller choosing where a cash-out goes.

## Constraints

- Design system (`project/README.md`, `bigo-train/static/tokens.css`): hard corners, no shadows, no emoji, sentence case, `// eyebrow` labels, JetBrains Mono plus Orbitron, star colours only for small marks, focus ring on every control.
- Stack: FastAPI, Jinja2 templates, Redis for the train. Social data uses SQLite from the Python standard library, so production gains no new runtime dependency. `pytest` is a dev-only requirement.
- Disk: `/` had 7.5 GB free on 2026-12-27. Photo and music storage needs its own volume with a size cap.
- The `web` service in `docker-compose.yml` has no volume. The social database needs one.
- Bigo verification uses Playwright against bigo.tv. It breaks whenever bigo.tv changes, so every use must fail with a clear message.
- The project is not under version control. The home-folder repo does not track it. Before editing, the source was backed up to `/home/lojak/backups/bigo-train-pre-social-20261227.tar.gz`.

## Approaches considered

**Logins**
- A. Username and password for everyone, with an optional Bigo link that earns a "verified" badge. **Chosen.** Works for every creator and does not depend on scraping. The cost is that password reset has no email path yet.
- B. Bigo-only sign-in: post a one-time code on bigo.tv to prove the ID. Rejected: only Bigo riders could join, and sign-in would depend on scraping.
- C. Email magic links. Rejected: needs a mail provider the project does not have.

**Storage**
- In-app SQLite file on its own volume; Redis unchanged. **Chosen.** One deploy, relational queries for inboxes and friend lists, stdlib only.
- Redis only. Rejected: inboxes, friend lists and feeds would be hand-built sorted sets.
- Separate social service with its own database. Rejected for now: cross-service login and a second deploy, with no benefit at this size.

**Connectors** (phase 4)
- Open protocols first: Bluesky's public feed, RSS and Atom, YouTube channel feeds. No keys needed. **Chosen.**
- Closed networks only once developer apps and user consent exist. Rejected as a first step: Meta App Review and paid X access are gates a builder cannot pass alone.

## Design: phase 0 (done in this change)

**Cash-outs paused.** `CASHOUTS_ENABLED` defaults to off. `/affiliate/payout` and `/affiliate/convert-vip` return `503` with a clear detail before any Redis read, so nothing changes. Re-enabling needs a logged-in account that owns the Bigo ID (see the open decision).

**Admin secrets fail closed.** `admin_authorized()` rejects an empty, placeholder (`change_me_admin`) or shorter-than-16-character secret. Comparison uses `hmac.compare_digest`. It covers the six admin checks and the scout-pass key. Before this, an empty `ADMIN_SECRET` let an empty `key` through on `/admin/stats`.

## Design: phase 1 (in progress)

### Accounts

Table `accounts`:
- `id` INTEGER PRIMARY KEY
- `username` TEXT UNIQUE, stored lowercase
- `password_hash` TEXT
- `created_at` INTEGER
- `bigo_id` TEXT UNIQUE, nullable (at most one Bigo ID per account, and each Bigo ID belongs to at most one account)
- `bigo_verified_at` INTEGER, nullable

Rules:
- Username: 3 to 24 characters, `a-z`, `0-9` and `_`. Checked case-insensitively.
- Password: 10 to 128 characters. No composition rules.
- Hashing: `hashlib.scrypt`, n=16384, r=8, p=1, 16-byte random salt, 32-byte key. Stored as `scrypt$16384$8$1$<salt hex>$<hash hex>`. Verified with `hmac.compare_digest`.

Table `sessions`:
- `token_hash` TEXT PRIMARY KEY (SHA-256 of the token)
- `account_id` INTEGER, cascades on delete
- `created_at`, `expires_at` INTEGER

Session cookie `x3_session`: value is `secrets.token_urlsafe(32)`. Attributes: HttpOnly, SameSite=Lax, Path=/, Secure unless `SECURE_COOKIES=0`, 14-day max age, host-only (no `Domain`). Logout deletes the session row and clears the cookie.

Login throttle, table `login_throttle`:
- 8 failures for a username within 15 minutes locks it for 15 minutes.
- Failures are counted for unknown usernames too, so the lock message cannot reveal which accounts exist.
- Login errors read "Username or password is wrong." Signup says when a username is taken. That leaks existence, which I accept for phase 1.

Origin check on every POST: if an `Origin` header is present, its host must equal the request host. Otherwise the request gets `403`. With no `Origin` header the request is allowed, because SameSite=Lax already blocks cross-site form posts in current browsers.

Routes:
- `GET /signup`, `POST /signup`: on success, sets the session cookie and redirects `303` to `/account`.
- `GET /login`, `POST /login`: same on success.
- `POST /logout`: revokes the session and redirects to `/login`.
- `GET /account`: requires a session. Redirects to `/login` otherwise.

### Bigo link (proof of ownership)

Why not the old bulletin check: `verify_bigo_bulletin_post` returns true if the shared hashtag or the site domain appears anywhere on the page. A bio link would pass, so it proves nothing about who posted. It stays in use for the daily bonus, and linking gets a new check.

Table `link_claims`:
- `account_id` INTEGER PRIMARY KEY (one active claim per account)
- `bigo_id` TEXT
- `code` TEXT (format `X3-` plus 8 Crockford base-32 characters)
- `expires_at` INTEGER (24 hours)

Flow:
1. `POST /account/link/start` with `bigo_id`. Rejects the request if another account already owns that Bigo ID. Otherwise replaces any earlier claim and shows the code with instructions: post it publicly on your Bigo profile, Posts tab, then press Verify.
2. `POST /account/link/verify`. Loads the claim, rejects it if expired, then calls the new `find_marker_on_bigo_page(bigo_id, code)` in `scraper.py`. The comparison is case-insensitive, and the function returns false on any scraper error.
3. On success: sets `accounts.bigo_id` and `bigo_verified_at`, then deletes the claim. A UNIQUE violation returns "That Bigo ID is already linked to another account."
4. `POST /account/link/remove` clears the link. Changing the linked ID means removing the link first.

### Pages

`signup.html`, `login.html` and `account.html`. They use the shared `x3-terminal.css` and the same nav as `affiliate.html`, plus `// Account`. Forms are plain HTML posts with server redirects. They need no JavaScript. Every control gets a `<label>`, and errors appear in a `role="alert"` paragraph.

### Storage and deployment

- `SOCIAL_DB_PATH` (default `data/social.db`). Connections set WAL journaling, `foreign_keys=ON` and a 5-second busy timeout. Schema uses `CREATE TABLE IF NOT EXISTS` on every connect, which is cheap and safe to repeat.
- `docker-compose.yml`: `web` gets `SOCIAL_DB_PATH=/data/social.db` and a `social_data:/data` volume.
- `Caddyfile`: add `/signup`, `/login` and `/account/link/*` to the heavy rate-limited path list.
- `.gitignore`: add `data/`.
- `requirements-dev.txt`: `pytest`. Production `requirements.txt` is unchanged.

### Tests

`tests/conftest.py` sets fixed configuration. Redis points at a closed port, so any accidental Redis call fails the test. Each test gets a fresh SQLite file under `data/`. Playwright is never exercised in tests; the scraper gets a live check instead, which is reported separately.

## Open decision: who can act for a Bigo ID

Phase 1 builds accounts and linking. Routes that write to a rider's points, profile, cash-out or purchase history still trust the ID in the request. Gating them depends on a decision the design does not settle, because the approved design makes the Bigo link optional. If the link is optional, nobody could earn points or change a rider card while unlinked, which is a change to the train.

Routes affected:
`/join`, `/join/all`, `/follow/start`, `/follow/verify`, `/boost/vip`, `/daily/signin`, `/daily/quest/claim`, `/spin/daily`, `/raid/join-drop`, `/bulletin/verify`, `/pk/match/{a}-vs-{b}/vote` (voter_id), `/u/{id}/customize`, `/u/{platform}/{id}/links`, `/u/{id}/scout-toggle`, `/agency/claim-bonus`, `/affiliate/convert-vip`, `/affiliate/payout`, `/voucher/redeem`, `/checkout/crypto`, `/checkout/stripe`, and the public read `/api/affiliate/{id}` (balances are visible by ID).

Options:
1. **Locked until linked.** Only the account that proved ownership can act for a Bigo ID. Trade-off: riders who want to check in or earn points post the code on bigo.tv first. Existing riders lose access until they link.
2. **First claim.** The first logged-in account to claim an unlinked ID controls it until a verified owner overrides. Trade-off: no extra step, but someone can claim a creator's ID before them and earn points on it in the meantime.
3. **Leave the train open.** Rider actions keep working without accounts. Trade-off: today's behaviour stays, and anyone can farm or spend another rider's points.

Recommendation: option 1. Until it is decided, the routes above stay as they are, and this is stated in the phase-1 report.

## Phase plan

- **Phase 0, done:** cash-outs paused; admin secrets fail closed.
- **Phase 1, in progress:** accounts, sessions, throttle, Origin check, Bigo link by code, account page, tests, compose, Caddy and gitignore. Gating the routes above waits for the open decision.
- **Phase 2:** profile core. Top 8 from accepted friend requests, wall comments, bulletins, private mail, photo albums (uploads on a volume with size caps and a review queue), profile-song embeds (YouTube, Spotify, SoundCloud), skins from tokens, report and block, admin moderation queue, and an admin-run password reset (no email sender exists).
- **Phase 3:** groups (boards, membership, roles) and a friends feed.
- **Phase 4:** connectors. Bluesky public feed, RSS and Atom, YouTube channel feeds first. Mastodon after its own check. Instagram, Facebook, X and TikTok only with developer apps and user consent.

## Done criteria for phase 1

- Every route in the open-decision list is either gated or named in the report as waiting on the decision. No silent holes.
- Full pytest suite passes, with the test count reported.
- Over HTTP: signup, login, logout, the link flow, the cross-origin rejection and the 503 cash-out each checked.
- Signup, login and account pages checked in a real browser with screenshots.
- No new runtime dependency.

## Scale check

- At 10x users, SQLite handles the write volume. The first thing to break is disk for photos, not the database, because 7.5 GB is free.
- At 100x: move social data to Postgres, move photos to object storage, and give bulletin fan-out its own feed table (phase 3).

## Risks

- bigo.tv changes or blocks scraping, so linking fails. The UI says so clearly, and the failure path is isolated in one function.
- The code must be visible on the public profile. A private profile cannot prove ownership.
- No email means no self-service password reset until phase 2.

## Left to the builder (decided here)

- Usernames are lowercased. Passwords have no composition rules.
- Session length 14 days. Logout revokes only the current session. "Log out everywhere" is not built.
- Throttle values: 8 failures in 15 minutes, then 15 minutes locked.
- Link code: `X3-` plus 8 Crockford base-32 characters, valid for 24 hours.
- The admin-secret minimum is 16 characters. `setup.sh` generates 32 hex characters, so the documented setup is unaffected.
- Linking does not touch the rider card's `is_verified` flag. That flag already means something else: the agency signup bonus sets it (`main.py`, `claim_agency_signup_bonus`), and seed data sets it from ripple count, and the card shows it as "A // VERIFIED". The account-level proof is called "Linked and verified" and shows the date it was checked.
- Bigo IDs are accepted if they are 3 to 32 characters of letters, digits, `_` or `.`. Existing riders may have IDs the code already accepts, so this avoids rejecting any of them.
- The Origin check compares the `Origin` header's host with the `Host` header. Caddy forwards `Host` unchanged, so this matches what the browser sees.
- The link instructions say "Posts tab". The scraper uses the same tab selector as the existing bulletin check. Whether the selector works on bigo.tv today is unverified until a live test with a real Bigo account.

## Builder check

Run inline. I read the document as the builder the check describes; I did not dispatch a subagent. Questions sorted by importance:

1. **Theirs:** who can act for a Bigo ID. Changes which routes can write, and changes riders' experience of the train. Answer options and my pick are in the open decision above.
2. **Minor, settled here:** what "verified" means on an account versus on a rider card (see the bullet above).
3. **Minor, settled here:** Bigo ID format and the Origin host comparison (see above).
4. **Minor, settled here:** whether the Posts-tab instruction matches bigo.tv. Not decidable from the repo, so it goes in the report as an open live check.

Nothing else would change the plan.
