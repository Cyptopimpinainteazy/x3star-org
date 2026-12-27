#!/usr/bin/env bash
# Loops all MP4 files in ./videos/ into virtual webcam /dev/video10 with a live text overlay.
# Host setup: sudo apt-get install -y v4l2loopback-dkms ffmpeg
#             sudo modprobe v4l2loopback video_nr=10 card_label="BigoVirtualCam" exclusive_caps=1
VIDEO_DIR="${VIDEO_DIR:-./videos}"
OVERLAY_FILE="${OVERLAY_FILE:-./overlay_stats.txt}"

mkdir -p "$(dirname "$OVERLAY_FILE")"
echo "X3·STAR 24/7 LOUNGE — RIDE FREE AT ${SITE_DOMAIN:-x3star.net}" > "$OVERLAY_FILE"

while true; do
  for file in "$VIDEO_DIR"/*.mp4; do
    [ -e "$file" ] || continue
    echo "Streaming: $file"
    ffmpeg -re -i "$file" \
      -vf "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,drawtext=textfile=${OVERLAY_FILE}:reload=1:fontcolor=white:fontsize=36:box=1:boxcolor=black@0.6:boxborderw=10:x=(w-text_w)/2:y=120" \
      -f v4l2 -pix_fmt yuv420p /dev/video10
  done
  sleep 1
done
