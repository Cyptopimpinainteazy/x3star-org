"""Interactive icon cropper for the device fleet.

Pulls a screenshot from a Redroid device (or a saved PNG) and lets you drag a
box around each UI icon bigo_app_bot taps on, saving tight crops into
templates_cv/. Run this on the machine where you scrcpy into the device:

  python make_templates_cv.py --adb 127.0.0.1:5555     # live Redroid device
  python make_templates_cv.py --from screen.png          # saved screenshot

Controls per icon: drag a box, press ENTER/SPACE to accept, C to skip.
Requires: pip install opencv-python-headless numpy  (+ adb for --adb mode).
"""
import argparse
import os
import subprocess

import cv2
import numpy as np

OUT_DIR = "templates_cv"

ICONS = [
    "me_tab.png", "task_center.png", "checkin_btn.png", "claim_reward_btn.png",
    "dino_icon.png", "dino_collect_food.png", "dino_feed_btn.png",
    "live_tab.png", "treasure_box.png", "open_box_btn.png",
    "search_icon.png", "search_result_live.png", "search_result_user.png",
    "gift_box_icon.png", "backpack_tab.png", "send_gift_btn.png",
]


def grab_from_adb(serial: str) -> np.ndarray | None:
    out = subprocess.run(
        ["adb", "-s", serial, "exec-out", "screencap", "-p"],
        capture_output=True,
    ).stdout
    return cv2.imdecode(np.frombuffer(out, dtype=np.uint8), cv2.IMREAD_COLOR)


def grab_from_file(path: str) -> np.ndarray | None:
    return cv2.imread(path, cv2.IMREAD_COLOR)


def crop_interactive(img: np.ndarray) -> list[str]:
    saved = []
    os.makedirs(OUT_DIR, exist_ok=True)

    for name in ICONS:
        out_path = os.path.join(OUT_DIR, name)
        if os.path.exists(out_path):
            print(f"skip {name} (already exists)")
            continue

        x, y, w, h = cv2.selectROI(
            f"crop: {name}  (drag box, ENTER=save, C=skip)", img, showCrosshair=True
        )
        cv2.destroyAllWindows()
        if w > 0 and h > 0:
            cv2.imwrite(out_path, img[y:y + h, x:x + w])
            saved.append(name)
            print(f"saved {out_path} ({w}x{h})")
        else:
            print(f"skipped {name}")

    return saved


def main():
    parser = argparse.ArgumentParser(description="Crop templates_cv/ icons from a Redroid screenshot.")
    parser.add_argument("--adb", help="ADB serial, e.g. 127.0.0.1:5555")
    parser.add_argument("--from", dest="from_file", help="Path to a saved screenshot PNG")
    args = parser.parse_args()

    if args.adb:
        img = grab_from_adb(args.adb)
    elif args.from_file:
        img = grab_from_file(args.from_file)
    else:
        parser.error("pass --adb SERIAL or --from FILE")
        return

    if img is None:
        print("Could not load a screenshot. Check the serial/path and try again.")
        return

    saved = crop_interactive(img)
    print(f"Done. {len(saved)} new icons in {OUT_DIR}/.")
    missing = [n for n in ICONS if not os.path.exists(os.path.join(OUT_DIR, n))]
    if missing:
        print(f"Still missing: {', '.join(missing)}")
        print("Re-run on the screens where those buttons are visible "
              "(Task Center, Dino, a live room, the gift tray, search).")


if __name__ == "__main__":
    main()
