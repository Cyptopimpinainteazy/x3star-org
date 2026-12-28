# Social profiles: phase 2 scope

Date: 2026-12-27
Status: scope only. Nothing in this document is built. Phase 1 is built and tested but uncommitted, and phase 2 builds on it.
Parent: [social-profiles design](2026-12-27-social-profiles-design.md)
Read for this scope: the design spec, `docs/unification.md`, `social/db.py`, `social/workspace.py`, `social/community.py`, `social/community_routes.py`, `social/routes.py`, `tests/test_route_closures.py`, `Caddyfile`, `requirements.txt`, and the base template of each page family.

Labels: **Spec** means the design spec says it. **Code** means I read it in the repository. **Proposal** means this document chooses it, and the owner can change it in section 7.

## 1. What phase 2 covers, and what already exists

| Item (spec, phase 2) | Already in the code | Phase 2 work |
|---|---|---|
| Profile core | Public creator page `/creators/{username}` and editor `/account/profile`. Tables `creator_profiles` and `creator_links`. | Extend the same page and editor. No second profile URL. |
| Top 8 | Nothing. | New tables, an editor, and the accepted-friends rule. |
| Friends (accepted requests) | Nothing. | New tables, pages and actions. |
| Wall comments | Nothing. | New table, form and moderation hook. |
| Bulletins | Nothing. | New table. Shown on the author's profile only. |
| Private mail | Built: the `/workspace` inbox with `inbox_threads`, `inbox_messages`, `inbox_reads`, `inbox_blocks` and the `/api/inbox/*` routes. | Reconcile and review. No second mail system. |
| Photo albums | Nothing. Pillow is already a dependency and `main.py` imports it. | New storage volume, uploads and a review queue. The largest item. |
| Profile song | Nothing. | Embed URLs built on the server from an allowlist. |
| Skins | Design tokens exist in `static/tokens.css`. No skin storage. | An allowlisted skin key. No user CSS. |
| Report and block | Block exists for mail only (`inbox_blocks`, `/api/inbox/block`). No reports. | Extend block to friends, wall and albums. New `reports` table. |
| Admin moderation queue | Nothing. Admin is a shared key checked by `admin_authorized`. | New queue page. |
| Admin-run password reset | Nothing. No email sender exists. | The admin issues a one-time code. |

## 2. Reconciliation: where the spec, the docs and the code disagree

- **R1. Profile URL.** The spec says "profile". The public creator page is `/creators/{username}`, from the community work. `/u/{bigo_id}` is the train's rider card and stays separate. Phase 2 extends the creator page and does not add a second social profile.
- **R2. Mail is already built.** The inbox in `social/workspace.py` limits messages to 1 to 4,000 characters, gives each send an idempotency nonce, and allows 60 messages a minute per sender. A thread can start only with a published creator. A block stops messages in both directions. Phase 2 reviews this against the spec. It also fixes the dormant `#message-form` in `workspace.html`, which posts to `/workspace`, a route with no POST handler. An earlier check found that form. Then it updates `docs/unification.md`, which still says messaging is a future phase.
- **R3. One block list.** `inbox_blocks` is the only block table. Phase 2 uses it for friends, wall comments and albums, through one helper, `is_blocked(a, b)`. The block is two-way, as it is for mail.
- **R4. Bulletins and the friends feed.** The spec puts fan-out in phase 3: "give bulletin fan-out its own feed table (phase 3)". Phase 2 bulletins show only on the author's profile.
- **R5. The Bluesky connector is ahead of phase 4.** Another workflow has built `social/bluesky.py`, `social/connector_routes.py`, the `external_connections` table, and `cryptography` in requirements. Phase 2 does not depend on it. Bluesky conversations stay on their own routes and are not merged into the x3 inbox.
- **R6. The admin key is in a URL.** `/admin/stats` reads `key` from the query string (`main.py`, `admin_stats`), so the key can end up in logs and history. Every phase 2 admin page takes the key in a POST body. `/admin/stats` is outside this scope, and it is flagged here.
- **R7. Schema changes.** `social/db.py` runs `CREATE TABLE IF NOT EXISTS` on every connect, with no migrations. Phase 2 adds new tables and does not add columns to `creator_profiles`. The song and skin go in a new `profile_style` table.
- **R8. Route inventory.** `tests/test_route_closures.py` fails on any unsafe route that is not classified in `UNSAFE_ROUTES`. Every new POST needs a row. The reset-redemption route needs a new guard kind, `TOKEN`, beside the existing `OWNER`, `ACCOUNT`, `ADMIN`, `SIGNED` and `PUBLIC`.
- **R9. Caddy and compose.** The `Caddyfile` has a rate-limited path list, and it already includes `/signup`. Every new POST path goes on that list. The photos need their own volume in `docker-compose.yml`. The spec's `social_data` volume holds the database only.
- **R10. Template families.** Community pages (`creator.html`, `workspace.html`, `edit_creator.html`) extend `community_base.html`, which loads `community.css`. Account and admin pages (`account.html`, `admin.html`) use the terminal family, `x3-terminal.css`. Each new page uses one family, and its shared components come from `site.css`.

## 3. Pages and routes

Every page has one display headline with the blinking star-a cursor, sentence case, no exclamation marks, no emoji, and a `//` eyebrow. Every form has labels, errors go in a `role="alert"` paragraph, and no page needs JavaScript. Guard kinds are the ones in `tests/test_route_closures.py`.

### 3.1 Profile core (P1)

- **Page:** `GET /creators/{username}`. It exists, in the community family. It gains a Top 8 strip, the wall, the bulletins, the profile song, the skin, and a link to albums.
- **Editor:** `GET` and `POST /account/profile`. Both exist. The POST gains a song URL field and a skin select.
- **Data:** `profile_style(account_id INTEGER PRIMARY KEY, skin TEXT, song_provider TEXT, song_ref TEXT, updated_at INTEGER)`.
- **States:** a draft profile returns 404 to the public, as now. A blocked pair sees each other's profile as not found (Q4). With no song set, the player is omitted.
- **Rules:**
  - Skin keys come from a fixed list drawn from the palette and fonts. Any other value is refused.
  - Song URLs must come from YouTube, Spotify or SoundCloud (Q9). The server parses the URL and builds the embed `src` from the parsed ID. The user's raw URL is never placed in the page.
  - YouTube: the 11-character video ID. Spotify: the `track`, `album` or `playlist` type with its ID. SoundCloud: the validated track URL, passed as the player's `url` parameter.
  - The iframe has a `title`, `loading="lazy"` and a `sandbox` attribute.

### 3.2 Friends and Top 8 (P2)

- **Page:** `GET /account/friends`, in the terminal family. Eyebrow `// Friends`, headline `Friends`. Four blocks: incoming requests, outgoing requests, friends, and the Top 8 editor. The block list (R3) sits here too.
- **Routes** (all ACCOUNT):
  - `POST /account/friends/request`, with a `username` field.
  - `POST /account/friends/{username}/accept`.
  - `POST /account/friends/{username}/decline`.
  - `POST /account/friends/{username}/cancel`. The sender withdraws a pending request.
  - `POST /account/friends/{username}/remove`. Unfriends.
  - `POST /account/top8`. Takes slots 1 to 8, each either an accepted friend or empty.
- **Data:**
  - `friend_requests(id INTEGER PRIMARY KEY, from_account INTEGER, to_account INTEGER, created_at INTEGER, UNIQUE(from_account, to_account))`. Pending rows only. Accepting or declining deletes the row.
  - `friendships(account_low INTEGER, account_high INTEGER, created_at INTEGER, PRIMARY KEY(account_low, account_high), CHECK(account_low < account_high))`. This follows the `inbox_threads` pattern.
  - `top8(owner_id INTEGER, slot INTEGER CHECK(slot BETWEEN 1 AND 8), friend_id INTEGER, PRIMARY KEY(owner_id, slot), UNIQUE(owner_id, friend_id))`.
- **Rules:**
  - Only published creators can receive a request (Q2).
  - A blocked pair cannot send a request.
  - If the other account already has a pending request to you, your request accepts it.
  - Accepting deletes the request and writes the friendship in one transaction.
  - Removing a friendship deletes its Top 8 slot in the same transaction.
- **Editor:** one `<select>` per slot, each with a label such as "Top 8, slot 1 of 8", listing only accepted friends. No drag and drop, so the editor works from the keyboard.
- **States:** no friends: "No friends yet. Send a request from a creator's page." Pending requests show their state. Errors show in a `role="alert"` paragraph.
- **Acceptance:**
  - A non-friend in a slot is refused with 400, and nothing is written.
  - Unfriending clears the slot.
  - A second request while one is pending is refused.
  - The Top 8 never lists an account that has not accepted.

### 3.3 Wall and bulletins (P3)

- **Wall:** a form on `/creators/{username}` for logged-in visitors. Comments show newest first, 20 per page.
  - `POST /creators/{username}/wall` (ACCOUNT). Body: 1 to 500 characters, plain text.
  - `POST /wall/{comment_id}/delete` (ACCOUNT). Allowed for the author and for the profile owner.
  - Data: `wall_comments(id INTEGER PRIMARY KEY, profile_id INTEGER, author_id INTEGER, body TEXT, created_at INTEGER, hidden_at INTEGER NULL)`.
- **Bulletins:** shown on the author's profile, newest first.
  - `POST /account/bulletins` (ACCOUNT). Body: 1 to 1,000 characters.
  - `POST /account/bulletins/{bulletin_id}/delete` (ACCOUNT). Author only.
  - Data: `bulletins(id INTEGER PRIMARY KEY, author_id INTEGER, body TEXT, created_at INTEGER, hidden_at INTEGER NULL)`.
- **Rules:**
  - A blocked pair cannot comment, in either direction.
  - Each comment and bulletin has a Report button that posts to `/report` (P4).
  - Rate limit: 10 comments per 10 minutes per account (proposal).
  - Bodies render as plain text with `white-space: pre-wrap`. Nothing is parsed as markup.
- **States:** a hidden item shows "This was removed." to visitors. The author still sees their own hidden item, marked as hidden.
- **Acceptance:**
  - `<script>` in a comment renders as text.
  - Hidden items vanish for everyone except their author, and the author is shown the hidden marker.
  - The Report button posts to `/report` with the right target.

### 3.4 Report and block (P4)

- **Report:** `POST /report` (ACCOUNT). Fields: `target_type` (one of `wall_comment`, `bulletin`, `photo`, `profile`), `target_id`, and `reason` from a fixed list (spam, harassment, sexual content, impersonation, other).
  - One report per reporter per target.
  - Data: `reports(id INTEGER PRIMARY KEY, reporter_id INTEGER, target_type TEXT, target_id INTEGER, reason TEXT, status TEXT CHECK(status IN ('open', 'dismissed', 'actioned')), created_at INTEGER, resolved_at INTEGER NULL, UNIQUE(reporter_id, target_type, target_id))`.
- **Block:** `POST /account/blocks/{username}` and `POST /account/blocks/{username}/remove` (ACCOUNT). These are form versions. The JSON route `/api/inbox/block` stays. Blocking also deletes any friendship and pending request between the pair, in the same transaction.
- **Acceptance:**
  - A report is accepted and appears in the moderation queue.
  - A second identical report is refused.
  - Blocking removes the friendship.
  - The blocked account gets the same refusal for mail, comments and requests.

### 3.5 Albums and photos (P5)

- **Owner pages:** `GET /account/albums`, in the terminal family. Eyebrow `// Photos`, headline `Albums`. It shows the create-album form, the upload form, and each photo's status: pending, approved or rejected.
  - `POST /account/albums` (ACCOUNT). Title: 1 to 60 characters.
  - `POST /account/albums/{album_id}/photos` (ACCOUNT). Multipart, one file per request.
  - `POST /account/albums/{album_id}/photos/{photo_id}/delete` (ACCOUNT).
- **Public pages:** `GET /creators/{username}/albums` and `GET /creators/{username}/albums/{album_id}`. They show approved photos only. The owner sees their pending photos, marked as pending.
- **Image bytes:** `GET /media/{photo_id}`. Approved photos are public. Pending photos are served to their owner only. Files are named by a random ID, never by user input. Responses send `X-Content-Type-Options: nosniff` and a fixed content type.
- **Upload rules** (proposal, Q5):
  - JPEG, PNG or WebP only. The file is decoded with Pillow to check its type. The extension is not trusted.
  - 5 MB per file and 100 photos per account.
  - Pixel cap of 4,000 by 4,000, against decompression bombs.
  - Each photo is re-encoded on save, which removes EXIF and GPS data.
  - Uploads are refused while free space on the media volume is below 2 GB.
  - Every photo starts as `pending` and is not public until a moderator approves it.
- **Data:**
  - `albums(id INTEGER PRIMARY KEY, owner_id INTEGER, title TEXT, created_at INTEGER)`.
  - `photos(id INTEGER PRIMARY KEY, album_id INTEGER, owner_id INTEGER, file_name TEXT, status TEXT CHECK(status IN ('pending', 'approved', 'rejected')), bytes INTEGER, width INTEGER, height INTEGER, created_at INTEGER, reviewed_at INTEGER NULL, hidden_at INTEGER NULL)`.
- **Acceptance:**
  - A file that is HTML with a `.jpg` name is refused.
  - An upload with GPS EXIF is stored with no EXIF.
  - A pending photo returns 404 to strangers at `/media/{id}`.
  - Uploads are refused below the free-space floor. The test stubs free space.

### 3.6 Admin moderation queue (P6)

- **Page:** `GET /admin/moderation` shows a key form only. `POST /admin/moderation` (ADMIN) checks the key and renders three queues: pending photos, open reports, and hidden items. The key is sent in the POST body, never in a URL (R6). Headline `Moderation`, eyebrow `// Admin`, in the terminal family.
- **Actions** (ADMIN, POST, the key in a hidden field):
  - `POST /admin/moderation/photos/{photo_id}` with `decision` set to `approve` or `reject`.
  - `POST /admin/moderation/reports/{report_id}` with `decision` set to `dismiss`, or `hide`. Hide marks the target hidden and the report `actioned`.
  - `POST /admin/moderation/items/{target_type}/{target_id}/restore`.
- **Data:** `moderation_log(id INTEGER PRIMARY KEY, at INTEGER, action TEXT, target_type TEXT, target_id INTEGER, report_id INTEGER NULL)`. It records the action only: no IP, no referrer, no reviewer name. The key is shared, so the reviewer is recorded as `admin`.
- **Acceptance:**
  - Hidden content is hidden from everyone and listed under Hidden.
  - Restore brings the content back and writes a log row.
  - Every new admin route refuses a wrong key, the placeholder key and a short key, using `admin_authorized`.

### 3.7 Admin-run password reset (P7)

- **Issue:** `GET /admin/accounts/reset` shows a key form and a username field. `POST /admin/accounts/reset` (ADMIN) creates a one-time code. The code is shown once, on that page, so the admin can pass it on out of band. Only its hash is stored. Headline `Reset a password`, eyebrow `// Admin`.
- **Redeem:** `GET /reset` is a public page with the code, the new password and a confirmation. Headline `Set a new password`, eyebrow `// Account`. `POST /reset` (TOKEN) checks the code, sets the password, marks the code used, and deletes every session for the account.
- **Data:** `password_resets(code_hash TEXT PRIMARY KEY, account_id INTEGER, created_at INTEGER, expires_at INTEGER, used_at INTEGER NULL, attempts INTEGER NOT NULL DEFAULT 0)`.
- **Rules:**
  - A code is valid for 60 minutes (Q6).
  - Five wrong tries per code, then the code is dead.
  - A new code replaces the unused codes for the same account.
  - Codes are `X3R-` followed by 10 Crockford base-32 characters.
  - The new password follows the signup rules: 10 to 128 characters, no composition rules.
- **Acceptance:**
  - A code works once.
  - An expired code is refused.
  - A wrong code adds to `attempts`.
  - A successful reset signs out every session for that account.
  - Every failure on `/reset` gives the same message, so the response does not show which check failed.

## 4. Build order

Each step depends on the steps before it. Each one adds its routes to the route inventory, its POST paths to the Caddy list, and its own pytest file. Each one gets a browser check at 1280 px and at 390 px.

1. **P7 password reset.** Small and independent. Adds the `TOKEN` guard kind. It goes first because a locked-out creator is the biggest support problem.
2. **P4 report and block, then P6 moderation.** The safety base. No user content goes public until both work. Adds the shared `is_blocked` helper.
3. **P2 friends and Top 8.** Needs the block helper.
4. **P1 profile core: song and skin.** Uses the existing editor.
5. **P3 wall and bulletins.** Needs P4 and P6.
6. **Mail review (R2).** Can run alongside steps 3 to 5. It touches `workspace.py` and `workspace.html` only, plus the `docs/unification.md` line.
7. **P5 albums.** Last. It needs the media volume and its compose change, the Caddy list, the free-space floor, and P6.

## 5. Acceptance for the whole phase

- The pytest suite stays green. The baseline was 264 passing at the end of the error-page pass. New test files: `tests/test_friends.py`, `tests/test_wall.py`, `tests/test_reports.py`, `tests/test_albums.py`, `tests/test_moderation.py`, `tests/test_password_reset.py` and `tests/test_profile_style.py`.
- Every new POST is in `UNSAFE_ROUTES` and passes `test_account_routes_refuse_anonymous_callers` where its kind is `ACCOUNT`.
- Every new POST refuses a foreign `Origin` with 403, through `require_same_origin`.
- No route shows private data to another account: pending photos, hidden items, other people's requests, or a reset code.
- No user HTML, CSS or JavaScript anywhere. Text is escaped.
- Design: palette and fonts from `tokens.css`; hard corners; no shadows; a focus ring on every control; a `<label>` on every field; errors in `role="alert"`; reduced motion stops the cursor; no horizontal overflow at 390 px.
- Copy: sentence case, no exclamation marks, no emoji.
- Storage: the media volume and its size cap are in `docker-compose.yml`, and the Caddy list is updated.

## 6. Risks

- **User content before moderation.** Mitigation: the build order. Wall and albums stay off until P4 and P6 pass their tests.
- **Disk.** Photos fill the disk first. `/` had 7.5 GB free on 2026-12-27. Mitigation: a separate volume, a per-account quota and the free-space floor.
- **Uncommitted base.** Phase 1 and other workflows' changes are uncommitted, so phase 2 has no clean commit to return to. Mitigation: checkpoint before step 1. This needs the owner's go-ahead.
- **Two message surfaces.** The x3 inbox and the Bluesky conversations are separate. Mitigation: they stay separate in phase 2 (R5).
- **One shared admin key.** It covers moderation, resets and stats. Mitigation: POST bodies only (R6). Per-person admin accounts are a later phase.

## 7. Decisions needed

Each item gives the recommendation first. Accepting every recommendation is a valid answer.

- **Q1. Who can comment on a wall?** Recommended: any logged-in account that is not blocked. The profile owner can delete comments. The alternative is accepted friends only.
- **Q2. Who can receive a friend request?** Recommended: published creators only, matching the inbox. The alternative is any account.
- **Q3. Mail rules.** Recommended: keep the current inbox rules, with no change. The alternative is friends only.
- **Q4. A blocked pair.** Recommended: each sees the other's profile as not found. The alternative is that the profile stays visible, with comments and mail refused.
- **Q5. Photo limits.** Recommended: 5 MB per file, 100 per account, JPEG, PNG and WebP only, approval before anything is public, and a 2 GB free-space floor.
- **Q6. Password reset.** Recommended: a 60-minute code, passed on out of band by the admin, and a reset signs out every session.
- **Q7. Does a social action need a Bigo link?** Recommended: no. A login is enough, and the Bigo link stays for train actions only. This matches Goal 1 of the spec, which says "a login that owns that identity".
- **Q8. Admin access.** Recommended: keep the shared key for moderation and resets, sent in POST bodies (R6). The alternative is per-person admin accounts, a later phase.
- **Q9. Song hosts.** Recommended: YouTube, Spotify and SoundCloud only, as the spec says.

## 8. Route inventory additions

For `tests/test_route_closures.py`, under `UNSAFE_ROUTES`. The paths must match the route templates exactly as FastAPI registers them.

| Method | Path | Guard |
|---|---|---|
| POST | `/account/friends/request` | ACCOUNT |
| POST | `/account/friends/{username}/accept` | ACCOUNT |
| POST | `/account/friends/{username}/decline` | ACCOUNT |
| POST | `/account/friends/{username}/cancel` | ACCOUNT |
| POST | `/account/friends/{username}/remove` | ACCOUNT |
| POST | `/account/top8` | ACCOUNT |
| POST | `/creators/{username}/wall` | ACCOUNT |
| POST | `/wall/{comment_id}/delete` | ACCOUNT |
| POST | `/account/bulletins` | ACCOUNT |
| POST | `/account/bulletins/{bulletin_id}/delete` | ACCOUNT |
| POST | `/report` | ACCOUNT |
| POST | `/account/blocks/{username}` | ACCOUNT |
| POST | `/account/blocks/{username}/remove` | ACCOUNT |
| POST | `/account/albums` | ACCOUNT |
| POST | `/account/albums/{album_id}/photos` | ACCOUNT |
| POST | `/account/albums/{album_id}/photos/{photo_id}/delete` | ACCOUNT |
| POST | `/admin/moderation` | ADMIN |
| POST | `/admin/moderation/photos/{photo_id}` | ADMIN |
| POST | `/admin/moderation/reports/{report_id}` | ADMIN |
| POST | `/admin/moderation/items/{target_type}/{target_id}/restore` | ADMIN |
| POST | `/admin/accounts/reset` | ADMIN |
| POST | `/reset` | TOKEN (new kind; the code is checked in the handler) |

GET pages that need a login (`/account/friends`, `/account/albums`) redirect anonymous callers to `/login`. Add them to the account refusal tests as well.

## 9. Not in phase 2

- The friends feed and bulletin fan-out (phase 3).
- Groups (phase 3).
- Connectors beyond the Bluesky code that already exists (phase 4).
- Resale of platform currency (spec, "Not in this design").
- Email sign-in and self-service reset, because no mail sender exists.
- A verified badge on social profiles. The `is_verified` flag keeps its existing meaning (spec, "Left to the builder").
- Changes to the train, the landing page and the paused cash-outs.
