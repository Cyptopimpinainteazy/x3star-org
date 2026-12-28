"""One-time Bigo login helper for the scout bot.

Opens a real Chrome window on bigo.tv. Log in with your SECONDARY account
there; new cookies are saved to bigo_cookies.json as they appear. Close the
Chrome window when you are done — no browser extension needed.

Run:  .venv/bin/python login_bigo.py
"""
import asyncio
import json
import os

from playwright.async_api import async_playwright

COOKIES_FILE = "bigo_cookies.json"
START_URL = "https://www.bigo.tv/"
LOGIN_HINT = os.getenv("BIGO_LOGIN_HINT", "your SECONDARY account")


def normalize_cookies(cookies: list) -> list:
    """Keeps only the fields scout_bot's add_cookies() accepts."""
    clean = []
    for c in cookies:
        if "bigo" not in (c.get("domain") or ""):
            continue
        clean.append({
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path") or "/",
            "expires": c.get("expires", -1),
            "httpOnly": bool(c.get("httpOnly")),
            "secure": bool(c.get("secure")),
            "sameSite": c.get("sameSite") or "Lax",
        })
    return clean


def save(cookies: list) -> int:
    with open(COOKIES_FILE, "w") as f:
        json.dump(normalize_cookies(cookies), f, indent=1)
    return len(normalize_cookies(cookies))


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        # Unmistakable banner on every page load so the right window is obvious.
        await context.add_init_script(
            f"""
            const bar = document.createElement('div');
            bar.textContent = 'X3*STAR SCOUT LOGIN — log in as {LOGIN_HINT} in THIS window';
            bar.style.cssText = [
                'position:fixed', 'top:0', 'left:0', 'right:0', 'z-index:999999',
                'background:#7fe0ff', 'color:#05050d', 'font:700 15px monospace',
                'padding:10px', 'text-align:center', 'pointer-events:none',
            ].join(';');
            document.addEventListener('DOMContentLoaded', () => document.body.prepend(bar));
            """
        )
        page = await context.new_page()
        await page.goto(START_URL, wait_until="domcontentloaded")

        print("Chrome is open on bigo.tv.")
        print("Log in with your SECONDARY account in that window.")
        print("Cookies save automatically as they appear; close the window when done.")

        baseline = {c["name"] for c in await context.cookies()}
        try:
            while True:
                await asyncio.sleep(5)
                cookies = await context.cookies()
                names = {c["name"] for c in cookies}
                new = names - baseline
                if new:
                    count = save(cookies)
                    print(f"saved {len(new)} new cookie(s): {', '.join(sorted(new))} "
                          f"({count} total in {COOKIES_FILE})")
                    baseline = names
        except Exception:
            pass  # Window closed by the user.
        finally:
            try:
                count = save(await context.cookies())
            except Exception:
                count = 0
            try:
                await browser.close()
            except Exception:
                pass
            print(f"Done. {COOKIES_FILE} has {count} bigo cookie(s).")
            if count:
                print("Next: start the scout with  .venv/bin/python scout_bot.py")
            else:
                print("No bigo cookies captured — did the login finish? Try again.")


if __name__ == "__main__":
    asyncio.run(main())
