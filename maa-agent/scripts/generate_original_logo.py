#!/usr/bin/env python3
"""Generate an original geometric Maa-Agent project logo (AGPL-3.0-only).

The old upstream logo contained third-party game-related artwork and was removed.
This mark is built only from gradients, lines and circles authored here.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "logo.png"
MASTER = 1024
OUTPUT = 512


def background() -> Image.Image:
    y, x = np.mgrid[0:MASTER, 0:MASTER].astype(np.float32) / (MASTER - 1)
    teal = np.exp(-(((x - 0.20) / 0.57) ** 2 + ((y - 0.24) / 0.55) ** 2))
    violet = np.exp(-(((x - 0.88) / 0.52) ** 2 + ((y - 0.87) / 0.56) ** 2))
    rgb = np.empty((MASTER, MASTER, 4), dtype=np.float32)
    for channel, top in enumerate((7, 15, 34)):
        rgb[:, :, channel] = top + teal * (18, 128, 142)[channel] * 0.62 + violet * (94, 58, 162)[channel] * 0.56
    rgb[:, :, 3] = 255
    surface = Image.fromarray(np.uint8(np.clip(rgb, 0, 255)), "RGBA")
    mask = Image.new("L", (MASTER, MASTER), 0)
    ImageDraw.Draw(mask).rounded_rectangle((18, 18, MASTER - 19, MASTER - 19), radius=230, fill=255)
    surface.putalpha(mask)
    return surface


def mix(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(len(a)))


def round_line(draw, a, b, width, fill, step=8):
    draw.line((a[0], a[1], b[0], b[1]), fill=fill, width=width)
    radius = width / 2
    for point in (a, b):
        draw.ellipse((point[0] - radius, point[1] - radius, point[0] + radius, point[1] + radius), fill=fill)


def main() -> None:
    surface = background()
    frame = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    frame_draw = ImageDraw.Draw(frame)
    frame_draw.rounded_rectangle((33, 33, MASTER - 34, MASTER - 34), radius=214, outline=(152, 230, 239, 68), width=7)
    frame_draw.rounded_rectangle((48, 48, MASTER - 49, MASTER - 49), radius=200, outline=(205, 232, 255, 30), width=3)
    frame_draw.ellipse((150, 150, MASTER - 151, MASTER - 151), outline=(161, 225, 246, 35), width=7)
    frame_draw.ellipse((174, 174, MASTER - 175, MASTER - 175), outline=(205, 191, 255, 24), width=3)
    surface = Image.alpha_composite(surface, frame)

    points = [(266.0, 718.0), (266.0, 336.0), (512.0, 548.0), (758.0, 336.0), (758.0, 718.0)]
    segments = list(zip(points, points[1:]))
    colors = [(112, 242, 222, 242), (120, 229, 255, 244), (151, 193, 255, 244), (182, 157, 255, 244)]

    glow = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for a, b in segments:
        round_line(glow_draw, a, b, 92, (92, 214, 255, 150))
    glow = glow.filter(ImageFilter.GaussianBlur(26))
    surface = Image.alpha_composite(surface, glow)

    mark = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(mark)
    for index, (a, b) in enumerate(segments):
        color = colors[index]
        if index >= 2:
            color = mix(colors[2], colors[3], (index - 2) / 1.0)
        round_line(draw, a, b, 66, color)
    # Luminous inner edge on the two outer strokes, kept geometric and simple.
    for a, b in (segments[0], segments[3]):
        inner_a = (a[0] + (10 if a[0] < 500 else -10), a[1] - 5)
        inner_b = (b[0] + (10 if b[0] < 500 else -10), b[1] - 5)
        round_line(draw, inner_a, inner_b, 12, (243, 253, 255, 150))
    surface = Image.alpha_composite(surface, mark)

    accents = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    accent_draw = ImageDraw.Draw(accents)
    # Original three-node automation motif above the valley of the M.
    for cx, cy, radius, color in (
        (512, 286, 22, (255, 224, 165, 250)),
        (394, 230, 11, (157, 245, 231, 232)),
        (630, 230, 11, (192, 179, 255, 232)),
    ):
        accent_draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color)
    accent_draw.line((394, 230, 512, 286, 630, 230), fill=(210, 236, 255, 130), width=5, joint="curve")
    for cx, cy in points:
        accent_draw.ellipse((cx - 13, cy - 13, cx + 13, cy + 13), fill=(243, 252, 255, 238))
    surface = Image.alpha_composite(surface, accents)

    # The rounded mask from background is preserved by alpha compositing and
    # by Lanczos downsampling to a transparent-corner RGBA PNG.
    result = surface.resize((OUTPUT, OUTPUT), Image.Resampling.LANCZOS)
    result.save(TARGET, optimize=True)
    print(f"generated original Maa-Agent logo: {TARGET.name} {OUTPUT}x{OUTPUT}")


if __name__ == "__main__":
    main()
