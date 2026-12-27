"""Redroid device-fleet worker: claims daily rewards, feeds Dinos, farms treasure
boxes, and dumps free Backpack gifts into MAIN_BIGO_ID's room.

One thread per Android container (ADB_FLEET=host:port,host:port,...), staggered
so gifts drip into your room naturally. Status pings go through the same
tg:notifications queue the Telegram bot drains.

Requires: adb, opencv-python-headless, numpy, pure-python-adb (requirements-fleet.txt)
and cropped UI icons in templates_cv/. See README "Device fleet" section.
"""
import json
import os
import random
import subprocess
import threading
import time

import cv2
import numpy as np
import redis
from ppadb.client import Client as AdbClient

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
ADB_FLEET = [d.strip() for d in os.getenv("ADB_FLEET", "redroid_1:5555").split(",") if d.strip()]
MAIN_BIGO_ID = os.getenv("MAIN_BIGO_ID", "")
ADMIN_TG_CHAT_ID = os.getenv("ADMIN_TG_CHAT_ID", "")
BIGO_PACKAGE = "sg.bigo.live"

r_sync = redis.from_url(REDIS_URL, decode_responses=True)
adb_client = AdbClient(host="127.0.0.1", port=5037)


def send_tg_alert(text: str):
    if not ADMIN_TG_CHAT_ID:
        return
    r_sync.rpush("tg:notifications", json.dumps({"chat_id": int(ADMIN_TG_CHAT_ID), "text": text}))


class BigoDeviceWorker:
    def __init__(self, serial: str, bot_label: str):
        self.serial = serial
        self.label = bot_label
        self.device = None

    def connect(self):
        subprocess.run(["adb", "connect", self.serial], stdout=subprocess.DEVNULL)
        self.device = adb_client.device(self.serial)

    def capture_screen(self) -> np.ndarray:
        raw_png = self.device.screencap()
        return cv2.imdecode(np.frombuffer(raw_png, dtype=np.uint8), cv2.IMREAD_COLOR)

    def tap_template(self, template_path: str, threshold: float = 0.82) -> bool:
        """Finds a cropped UI button image on screen and taps its center with human jitter."""
        screen = self.capture_screen()
        template = cv2.imread(template_path, cv2.IMREAD_COLOR)
        if screen is None or template is None:
            return False

        res = cv2.matchTemplate(screen, template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)

        if max_val >= threshold:
            h, w, _ = template.shape
            cx = max_loc[0] + (w // 2) + random.randint(-5, 5)
            cy = max_loc[1] + (h // 2) + random.randint(-5, 5)
            self.device.shell(f"input tap {cx} {cy}")
            time.sleep(random.uniform(1.2, 2.4))
            return True
        return False

    def do_daily_checkin_and_dino(self) -> int:
        """Claims Task Center check-in and feeds Dino. Returns total Dino feeds."""
        self.device.shell(f"monkey -p {BIGO_PACKAGE} -c android.intent.category.LAUNCHER 1")
        time.sleep(6)

        if self.tap_template("templates_cv/me_tab.png"):
            if self.tap_template("templates_cv/task_center.png"):
                self.tap_template("templates_cv/checkin_btn.png")
                while self.tap_template("templates_cv/claim_reward_btn.png"):
                    pass

        self.device.shell("input keyevent 4")
        time.sleep(2)

        feeds_done = 0
        if self.tap_template("templates_cv/dino_icon.png"):
            time.sleep(4)
            while self.tap_template("templates_cv/dino_collect_food.png"):
                pass
            while self.tap_template("templates_cv/dino_feed_btn.png"):
                feeds_done += 1
                time.sleep(2)
        return feeds_done

    def farm_broadcaster_boxes(self, duration_minutes: int = 25) -> int:
        """Farms floating treasure boxes and red packets across live streams."""
        self.device.shell("input keyevent 4")
        time.sleep(2)
        self.tap_template("templates_cv/live_tab.png")
        time.sleep(3)
        self.device.shell("input tap 350 600")

        boxes_opened = 0
        end_time = time.time() + (duration_minutes * 60)

        while time.time() < end_time:
            if self.tap_template("templates_cv/treasure_box.png", threshold=0.78):
                time.sleep(random.uniform(15, 28))
                if self.tap_template("templates_cv/open_box_btn.png"):
                    boxes_opened += 1

            if random.random() < 0.15:
                self.device.shell("input swipe 500 1400 500 300 350")
            time.sleep(8)

        return boxes_opened

    def send_backpack_gifts_to_main(self) -> int:
        """Dumps all collected free Backpack gifts into MAIN_BIGO_ID's live room."""
        if not MAIN_BIGO_ID:
            return 0

        for _ in range(3):
            self.device.shell("input keyevent 4")
            time.sleep(1)

        gifts_sent = 0
        if self.tap_template("templates_cv/search_icon.png"):
            time.sleep(1.5)
            self.device.shell(f"input text {MAIN_BIGO_ID}")
            time.sleep(1)
            self.device.shell("input keyevent 66")
            time.sleep(3)

            entered = self.tap_template("templates_cv/search_result_live.png") \
                or self.tap_template("templates_cv/search_result_user.png")
            if entered:
                time.sleep(4)
                if self.tap_template("templates_cv/gift_box_icon.png"):
                    time.sleep(2)
                    if self.tap_template("templates_cv/backpack_tab.png"):
                        time.sleep(1.5)
                        self.device.shell("input tap 180 1450")
                        time.sleep(1)
                        while self.tap_template("templates_cv/send_gift_btn.png", threshold=0.80):
                            gifts_sent += 1
                            time.sleep(random.uniform(0.9, 1.6))
        return gifts_sent

    def run_forever(self, start_delay: int = 0):
        time.sleep(start_delay)
        self.connect()
        while True:
            try:
                feeds = self.do_daily_checkin_and_dino()
                boxes = self.farm_broadcaster_boxes(duration_minutes=25)
                gifts = self.send_backpack_gifts_to_main()

                if feeds > 0 or boxes > 0 or gifts > 0:
                    send_tg_alert(
                        f"[{self.label}] cycle complete: Dino fed {feeds}x, "
                        f"boxes {boxes}, backpack gifts to {MAIN_BIGO_ID}: {gifts}"
                    )
            except Exception as e:
                print(f"[{self.label}] Error: {e}")
                self.connect()

            time.sleep(random.randint(3600, 4500))


if __name__ == "__main__":
    threads = []
    for idx, serial in enumerate(ADB_FLEET, start=1):
        worker = BigoDeviceWorker(serial=serial, bot_label=f"Node-{idx}")
        # Stagger each node by 4 minutes so gifts drip into your room naturally.
        t = threading.Thread(target=worker.run_forever, args=((idx - 1) * 240,), daemon=True)
        t.start()
        threads.append(t)

    for t in threads:
        t.join()
