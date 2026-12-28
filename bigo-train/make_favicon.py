"""Generates the X3·STAR favicon set: chrome X on void, three star dots in orbit.

Outputs into static/: favicon.ico (16/32/48), favicon-32.png,
apple-touch-icon.png (180), icon-512.png. Colours come from tokens.css.
"""
import os

from PIL import Image, ImageDraw

VOID = (5, 5, 13)
INK = (238, 240, 255)
STAR_A = (127, 224, 255)
STAR_B = (143, 107, 255)
STAR_C = (255, 79, 216)

OUT_DIR = "static"
BASE = 512  # Draw large, then downscale for crisp antialiased small sizes.

# Orbit dot positions (angle degrees, colour), tuned to sit on an implied ring.
ORBITS = [(90, STAR_A), (210, STAR_B), (330, STAR_C)]


def draw_mark(size: int) -> Image.Image:
    img = Image.new("RGBA", (BASE, BASE), VOID + (255,))
    draw = ImageDraw.Draw(img)
    c = BASE / 2

    # Chrome X: two thick diagonals with squared ends.
    arm = BASE * 0.30
    width = int(BASE * 0.16)
    draw.line([(c - arm, c - arm), (c + arm, c + arm)], fill=INK + (255,), width=width)
    draw.line([(c - arm, c + arm), (c + arm, c - arm)], fill=INK + (255,), width=width)

    # Three star dots riding the orbit ring.
    import math
    ring_r = BASE * 0.40
    dot_r = BASE * 0.055
    for angle, color in ORBITS:
        rad = math.radians(angle)
        x = c + ring_r * math.cos(rad)
        y = c - ring_r * math.sin(rad)
        draw.ellipse([x - dot_r, y - dot_r, x + dot_r, y + dot_r], fill=color + (255,))

    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    sizes = {"favicon-32.png": 32, "apple-touch-icon.png": 180, "icon-512.png": 512}
    for name, size in sizes.items():
        draw_mark(size).save(os.path.join(OUT_DIR, name))
    draw_mark(48).save(
        os.path.join(OUT_DIR, "favicon.ico"),
        sizes=[(16, 16), (32, 32), (48, 48)],
    )
    print("favicon set written to static/")


if __name__ == "__main__":
    main()
