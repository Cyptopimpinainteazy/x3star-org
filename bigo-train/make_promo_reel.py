"""Turns the daily leaderboard PNG into a 10s 1080x1920 vertical reel with a
slow Ken Burns zoom (TikTok / Shorts / Reels ready). Requires ffmpeg. Cron:

0 18 * * * cd /path/to/bigo-train && docker compose exec -T web python make_promo_reel.py >> backups/reels.log 2>&1
"""
import asyncio
import os
import subprocess
from datetime import datetime, timezone

from daily_social_poster import build_daily_leaderboard_image

OUTPUT_DIR = "./reels_out"
BG_MUSIC_PATH = "./assets/promo_beat.mp3"  # Optional: royalty-free beat


async def generate_vertical_reel() -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    img_bytes, caption = await build_daily_leaderboard_image()

    raw_png = "/tmp/reel_source.png"
    with open(raw_png, "wb") as f:
        f.write(img_bytes)

    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    out_mp4 = os.path.join(OUTPUT_DIR, f"x3star_reel_{date_tag}.mp4")

    vf_filter = (
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#05050d,"
        "zoompan=z='min(zoom+0.0008,1.12)':d=300:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30"
    )

    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", raw_png]
    if os.path.exists(BG_MUSIC_PATH):
        cmd.extend(["-i", BG_MUSIC_PATH, "-shortest"])

    cmd.extend(["-vf", vf_filter, "-t", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30"])

    if os.path.exists(BG_MUSIC_PATH):
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])

    cmd.append(out_mp4)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Generated vertical reel: {out_mp4}")
    print(f"Suggested caption:\n{caption}")
    return out_mp4


if __name__ == "__main__":
    asyncio.run(generate_vertical_reel())
