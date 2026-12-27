"""24/7 stream co-host: keeps a pre-recorded stream feeling alive.

Loop 1 writes live train stats to the FFmpeg drawtext overlay file every 10s.
Loop 2 OCRs the Bigo room chat region every few seconds, greets joiners,
thanks gifters, and answers !train / !rank commands.

Requires: adb, opencv-python-headless, numpy, pytesseract, tesseract-ocr.
Run inside the `cohost` container (docker-compose.fleet.yml).
"""
import json
import os
import random
import subprocess
import threading
import time

import cv2
import numpy as np
import pytesseract
import redis
from ppadb.client import Client as AdbClient

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
STREAM_SERIAL = os.getenv("STREAM_ADB_SERIAL", "redroid_stream:5555")
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "x3star.net")
OVERLAY_PATH = os.getenv("OVERLAY_PATH", "/stream_data/overlay_stats.txt")

r_sync = redis.from_url(REDIS_URL, decode_responses=True)
adb_client = AdbClient(host="127.0.0.1", port=5037)


def update_overlay_loop():
    """Updates the FFmpeg drawtext overlay file with live train + raid stats."""
    while True:
        try:
            now = int(time.time())
            mins_left = (1800 - (now % 1800)) // 60
            top_ids = r_sync.zrevrange("train:queue:bigo", 0, 0)
            king_name = "OPEN SPOT"
            if top_ids:
                raw = r_sync.get(f"user:bigo:{top_ids[0]}")
                if raw:
                    king_name = json.loads(raw).get("nickname", top_ids[0])[:14]

            ticker = (
                f"#1 NODE: {king_name}  |  NEXT RAID: {mins_left}M  |  "
                f"RIDE FREE: {SITE_DOMAIN.upper()}"
            )
            os.makedirs(os.path.dirname(OVERLAY_PATH), exist_ok=True)
            tmp_path = f"{OVERLAY_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(ticker)
            os.replace(tmp_path, OVERLAY_PATH)  # Atomic so FFmpeg never reads half a file.
        except Exception as e:
            print(f"Overlay update error: {e}")
        time.sleep(10)


def send_room_chat(device, message: str):
    """Taps the Bigo host chat bar, types a reply, and hits Enter."""
    device.shell("input tap 240 1830")
    time.sleep(0.8)
    safe_msg = message.replace(" ", "%s").replace("'", "")
    device.shell(f"input text '{safe_msg}'")
    time.sleep(0.5)
    device.shell("input keyevent 66")
    time.sleep(0.5)
    device.shell("input keyevent 4")  # Dismiss keyboard.


def chat_cohost_loop():
    subprocess.run(["adb", "connect", STREAM_SERIAL], stdout=subprocess.DEVNULL)
    device = adb_client.device(STREAM_SERIAL)
    seen_lines = set()

    while True:
        try:
            raw_png = device.screencap()
            img = cv2.imdecode(np.frombuffer(raw_png, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                time.sleep(5)
                continue

            # Live chat box region on a 1080x1920 screen.
            chat_crop = img[1250:1750, 20:750]
            gray = cv2.cvtColor(chat_crop, cv2.COLOR_BGR2GRAY)
            ocr_text = pytesseract.image_to_string(gray)

            for line in ocr_text.splitlines():
                clean = line.strip()
                if len(clean) < 5 or clean in seen_lines:
                    continue
                seen_lines.add(clean)
                if len(seen_lines) > 300:
                    seen_lines.clear()

                lower = clean.lower()

                if "sent" in lower or "gifted" in lower:
                    user_part = clean.split()[0]
                    send_room_chat(device, f"Thanks for the gift, {user_part}. Drop your ID for a shoutout.")
                    time.sleep(4)
                elif "joined" in lower or "entered" in lower:
                    user_part = clean.split()[0]
                    if random.random() < 0.65:  # Greet ~65% so chat feels natural.
                        send_room_chat(device, f"Welcome {user_part}. Type !train to get free followers and a Top 8 card.")
                        time.sleep(5)
                elif "!train" in lower or "how to join" in lower:
                    send_room_chat(device, f"Hop on the 24/7 creator train at {SITE_DOMAIN} — link in bio.")
                    time.sleep(4)
        except Exception as e:
            print(f"Co-host chat error: {e}")
            subprocess.run(["adb", "connect", STREAM_SERIAL], stdout=subprocess.DEVNULL)
            device = adb_client.device(STREAM_SERIAL)

        time.sleep(4)


if __name__ == "__main__":
    t_overlay = threading.Thread(target=update_overlay_loop, daemon=True)
    t_overlay.start()
    chat_cohost_loop()
