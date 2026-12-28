# X3·STAR desktop companion

One desktop window holds the X3 workspace and separate website sessions for the
20 destinations in the creator catalog. Select a platform in the sidebar and
sign in directly with that service. Switching platforms keeps their page and
session alive; persistent Chromium partitions retain each service's login across
app restarts. Platforms load only when selected.

This complements the web workspace. It is **not** a claim that all 20 providers
expose an integrated inbox API. The app displays each provider's own website in a
sandboxed top-level `WebContentsView`; it does not iframe the site, intercept
passwords, scrape cookies, inject remote page code, or turn off browser security.
Sites can still reject embedded browsers, require an external browser for login,
limit DRM/media support, or offer features only in their mobile apps. The toolbar
keeps the source address visible and provides **Open in browser** as a fallback.
No live provider account or media playback was verified during development.

## Run

Start the X3 web service on port 8010, then:

```bash
cd desktop
npm ci
npm run build
./launch.sh
```

The Linux x64 executable is `release/X3Star-linux-x64/X3Star`. The launcher uses
that build if present and the development Electron installation otherwise.
For an HTTPS deployment:

```bash
X3_WORKSPACE_URL=https://YOUR_DOMAIN/workspace ./launch.sh
```

A local development workspace can use loopback HTTP. Non-local deployments must
use HTTPS. The desktop app does not start the Python/Redis services itself.

Sign-ins are held in the desktop app's Chromium user-data directory, separate
from your existing browser and other platforms. Sign out through the relevant
provider's website. Protect your operating-system account and its app data as
you would a browser profile. Camera/microphone and notifications require an
explicit native permission choice; other device permissions are refused.
Downloads are not automatically saved; use the external browser for downloads.

## Verify

```bash
npm test
npm run smoke
npm run build
npm audit
bash -n launch.sh
```

The smoke test starts a local owned HTTP fixture and two separate real Electron
processes with temporary user data, then removes that data. It verifies the
renderer sandbox, session isolation, same-view retention, cookie persistence
across process restart, and rejection of IPC from a remote WebContents. It never
signs in to an external provider or sends a message. Evidence is written to the
ignored `evidence/` directory. It uses `DISPLAY` or display `:1`; a functioning X11
server is required on this Linux host. If ImageMagick `import` is installed it
captures only the owned fixture window; it does not capture the desktop.

Electron and the packager are pinned in `package-lock.json`. Keep Electron
updated when shipping because the package includes its own Chromium runtime.
The shipped preferences follow Electron's documented isolation recommendations:
https://www.electronjs.org/docs/latest/tutorial/security
