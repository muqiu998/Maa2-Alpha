#!/usr/bin/env python3
"""Generate Frostline's original geometric brand icon from deterministic vector shapes.

This is project-authored artwork (AGPL-3.0-only), not derived from game assets.
It uses Pillow + NumPy only as generation-time tools; runtime assets are committed.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
MASTER = 1024
OUTPUT = 256


def gradient_square() -> Image.Image:
    y, x = np.mgrid[0:MASTER, 0:MASTER].astype(np.float32) / (MASTER - 1)
    glow = np.exp(-(((x - 0.28) / 0.62) ** 2 + ((y - 0.16) / 0.55) ** 2))
    lower = np.exp(-(((x - 0.82) / 0.55) ** 2 + ((y - 0.96) / 0.56) ** 2))
    rgb = np.empty((MASTER, MASTER, 4), dtype=np.float32)
    for channel, (top, mid, bottom) in enumerate(zip(
        (7, 16, 38), (16, 52, 88), (35, 24, 76)
    )):
        rgb[:, :, channel] = top * (1 - y) + mid * (y * (1 - lower)) + bottom * lower * y + (38, 104, 132)[channel] * glow * 0.42
    rgb[:, :, 3] = 255
    return Image.fromarray(np.uint8(np.clip(rgb, 0, 255)), "RGBA")


def polygon(draw: ImageDraw.ImageDraw, points, fill):
    draw.polygon([(int(round(px)), int(round(py))) for px, py in points], fill=fill)


def build_master() -> Image.Image:
    center = MASTER / 2

    # Rounded-square surface with a soft interior vignette border.
    mask = Image.new("L", (MASTER, MASTER), 0)
    ImageDraw.Draw(mask).rounded_rectangle((18, 18, MASTER - 19, MASTER - 19), radius=228, fill=255)
    surface = gradient_square()
    surface.putalpha(mask)
    frame = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    frame_draw = ImageDraw.Draw(frame)
    frame_draw.rounded_rectangle((33, 33, MASTER - 34, MASTER - 34), radius=214, outline=(148, 222, 244, 74), width=7)
    frame_draw.rounded_rectangle((48, 48, MASTER - 49, MASTER - 49), radius=202, outline=(188, 235, 255, 30), width=3)
    surface = Image.alpha_composite(surface, frame)

    # Faint concentric orbit hints behind the snow crystal.
    ornament = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    ornament_draw = ImageDraw.Draw(ornament)
    for radius, alpha, width in ((372, 36, 5), (404, 24, 3)):
        ornament_draw.ellipse((center - radius, center - radius, center + radius, center + radius), outline=(137, 228, 248, alpha), width=width)
    for index in range(24):
        angle = index * math.tau / 24 + math.tau / 48
        distance = 404 if index % 2 == 0 else 372
        px, py = center + math.cos(angle) * distance, center + math.sin(angle) * distance
        size = 6 if index % 2 == 0 else 4
        ornament_draw.ellipse((px - size, py - size, px + size, py + size), fill=(210, 244, 255, 88 if index % 2 == 0 else 54))
    surface = Image.alpha_composite(surface, ornament)

    # Crystal geometry: six tapered blades, paired side branches and accent nodes.
    radius = 326.0
    blades = []
    branches = []
    nodes = []
    for arm in range(6):
        angle = -math.pi / 2 + arm * math.tau / 6
        ux, uy = math.cos(angle), math.sin(angle)
        px, py = -uy, ux
        base_half, shoulder_half = 43.0, 19.0
        shoulder = 0.60 * radius
        blades.append([
            (center + px * base_half, center + py * base_half),
            (center + ux * shoulder + px * shoulder_half, center + uy * shoulder + py * shoulder_half),
            (center + ux * radius, center + uy * radius),
            (center + ux * shoulder - px * shoulder_half, center + uy * shoulder - py * shoulder_half),
            (center - px * base_half, center - py * base_half),
        ])
        for sign in (-1, 1):
            branch_angle = angle + sign * math.tau / 6
            bx, by = math.cos(branch_angle), math.sin(branch_angle)
            qx, qy = -by, bx
            start = 0.46 * radius
            end = 0.81 * radius
            branches.append([
                (center + ux * start + qx * 22, center + uy * start + qy * 22),
                (center + bx * (end - 18) + qx * 10, center + by * (end - 18) + qy * 10),
                (center + bx * end, center + by * end),
                (center + bx * (end - 18) - qx * 10, center + by * (end - 18) - qy * 10),
                (center + ux * start - qx * 22, center + uy * start - qy * 22),
            ])
            nodes.append((center + bx * end, center + by * end, 10.0 + arm * 0.2))

    # Soft outer glow beneath crisp artwork.
    glow = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for shape in blades + branches:
        polygon(glow_draw, shape, (72, 210, 255, 154))
    glow = glow.filter(ImageFilter.GaussianBlur(28))
    surface = Image.alpha_composite(surface, glow)

    crystal = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    crystal_draw = ImageDraw.Draw(crystal)
    for shape in branches:
        polygon(crystal_draw, shape, (139, 222, 251, 226))
    for index, shape in enumerate(blades):
        t = index / 5
        polygon(crystal_draw, shape, (int(166 + 26 * t), int(237 + 6 * t), 255, 244))
        # Faceted white ridge.
        angle = -math.pi / 2 + index * math.tau / 6
        ux, uy = math.cos(angle), math.sin(angle)
        px, py = -uy, ux
        polygon(crystal_draw, [
            (center + px * 12, center + py * 12),
            (center + ux * 0.62 * radius + px * 4, center + uy * 0.62 * radius + py * 4),
            (center + ux * 0.93 * radius, center + uy * 0.93 * radius),
            (center + ux * 0.56 * radius - px * 3, center + uy * 0.56 * radius - py * 3),
        ], (246, 252, 255, 240))
    surface = Image.alpha_composite(surface, crystal)

    details = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
    detail_draw = ImageDraw.Draw(details)
    for x, y, size in nodes:
        detail_draw.ellipse((x - size, y - size, x + size, y + size), fill=(241, 251, 255, 248))
    # Central hexagonal jewel with a warm ember accent; motif remains original geometry.
    hex_points = [(center + 62 * math.cos(i * math.tau / 6 + math.tau / 12), center + 62 * math.sin(i * math.tau / 6 + math.tau / 12)) for i in range(6)]
    polygon(detail_draw, hex_points, (8, 28, 49, 255))
    detail_draw.line(hex_points + [hex_points[0]], fill=(175, 239, 255, 250), width=11, joint="curve")
    inner = [(center + 24 * math.cos(i * 6 * math.tau / 6), center + 24 * math.sin(i * 6 * math.tau / 6)) for i in range(6)]
    polygon(detail_draw, inner, (255, 205, 145, 248))
    detail_draw.ellipse((center - 7, center - 7, center + 7, center + 7), fill=(255, 247, 225, 255))
    surface = Image.alpha_composite(surface, details)

    # Keep only pixels inside the rounded-square surface.
    alpha = np.asarray(surface.getchannel("A"), dtype=np.uint16)
    bounds = np.asarray(mask, dtype=np.uint16)
    surface.putalpha(Image.fromarray(np.uint8((alpha * bounds + 127) // 255), "L"))
    return surface


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    master = build_master()
    large = master.resize((OUTPUT, OUTPUT), Image.Resampling.LANCZOS)
    large.save(ASSETS / "app_icon.png", optimize=True)
    small = master.resize((64, 64), Image.Resampling.LANCZOS)
    small.save(ASSETS / "app_icon_small.png", optimize=True)
    large.save(ASSETS / "app_icon.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("generated original Frostline brand icons:", OUTPUT, "px + 64 px + multi-size ICO")


if __name__ == "__main__":
    main()
