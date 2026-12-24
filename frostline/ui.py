"""Small immediate-mode painting kit on top of Dear ImGui's draw lists.

The app deliberately draws its own rounded glass surfaces, text, icons and
controls instead of using ImGui's default widgets, so the visual language can
follow the reference UI closely.
"""
from __future__ import annotations

import math
from typing import Any

from imgui_bundle import imgui, ImVec2

TEXT = (234, 243, 252)
TEXT_2 = (156, 178, 202)
TEXT_3 = (107, 130, 158)
SUCCESS = (102, 236, 177)
WARN = (255, 202, 114)
ERROR = (255, 124, 142)
WHITE = (248, 252, 255)


def pack(r: int, g: int, b: int, a: float = 1.0) -> int:
    """Pack an RGB colour and a 0..1 alpha into ImGui's ABGR ImU32 layout."""
    ai = int(round(max(0.0, min(1.0, a)) * 255.0))
    if ai <= 0:
        return 0
    # IM_COL32 uses 0xAABBGGRR on little-endian platforms.
    return (ai << 24) | ((int(b) & 255) << 16) | ((int(g) & 255) << 8) | (int(r) & 255)


def with_alpha(color: int, factor: float) -> int:
    a = (color >> 24) & 255
    a = int(round(max(0.0, min(255.0, a * factor))))
    return (a << 24) | (color & 0x00FFFFFF)


def mix(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


class ScaledDrawList:
    """A DPI-aware proxy for ImDrawList.

    The application is authored in a 1280x780 logical canvas. On Windows the
    GLFW window is scaled by the monitor DPI, so every primitive is multiplied
    by the physical/logical ratio while fonts and hit-testing stay in logical
    units.
    """

    def __init__(self, real, scale: float):
        self._real = real
        self._scale = max(0.1, float(scale))

    def _p(self, point) -> ImVec2:
        return ImVec2(point.x * self._scale, point.y * self._scale)

    def add_rect_filled(self, p_min, p_max, col, rounding=0.0, flags=0):
        self._real.add_rect_filled(self._p(p_min), self._p(p_max), col, rounding * self._scale, flags)

    def add_rect(self, p_min, p_max, col, rounding=0.0, thickness=1.0, flags=0):
        self._real.add_rect(
            self._p(p_min),
            self._p(p_max),
            col,
            rounding * self._scale,
            thickness * self._scale,
            flags,
        )

    def add_line(self, p1, p2, col, thickness=1.0, flags=0):
        self._real.add_line(self._p(p1), self._p(p2), col, thickness * self._scale, flags)

    def add_circle(self, center, radius, col, num_segments=0, thickness=1.0, flags=0):
        self._real.add_circle(
            self._p(center), radius * self._scale, col, num_segments, thickness * self._scale, flags
        )

    def add_circle_filled(self, center, radius, col, num_segments=0):
        self._real.add_circle_filled(self._p(center), radius * self._scale, col, num_segments)

    def add_ellipse(self, center, radius, col, rot=0.0, num_segments=0, thickness=1.0, flags=0):
        self._real.add_ellipse(
            self._p(center),
            ImVec2(radius.x * self._scale, radius.y * self._scale),
            col,
            rot,
            num_segments,
            thickness * self._scale,
            flags,
        )

    def add_rect_filled_multi_color(self, p_min, p_max, c1, c2, c3, c4):
        self._real.add_rect_filled_multi_color(self._p(p_min), self._p(p_max), c1, c2, c3, c4)

    def add_text(self, font, font_size, pos, col, text, wrap_width=0.0, cpu_fine_clip_rect=None):
        clip = None
        if cpu_fine_clip_rect is not None:
            clip = ImVec2(
                cpu_fine_clip_rect.x * self._scale,
                cpu_fine_clip_rect.y * self._scale,
            )
        self._real.add_text(
            font,
            font_size * self._scale,
            self._p(pos),
            col,
            text,
            wrap_width * self._scale,
            clip,
        )

    def add_image(self, tex_ref, p_min, p_max, uv_min=None, uv_max=None, col=0xFFFFFFFF):
        self._real.add_image(
            tex_ref,
            self._p(p_min),
            self._p(p_max),
            uv_min,
            uv_max,
            col,
        )

    def add_image_rounded(self, tex_ref, p_min, p_max, uv_min, uv_max, col, rounding, flags=0):
        self._real.add_image_rounded(
            tex_ref,
            self._p(p_min),
            self._p(p_max),
            uv_min,
            uv_max,
            col,
            rounding * self._scale,
            flags,
        )

    def push_clip_rect(self, p_min, p_max, intersect_with_current_clip_rect=True):
        self._real.push_clip_rect(self._p(p_min), self._p(p_max), intersect_with_current_clip_rect)

    def pop_clip_rect(self):
        self._real.pop_clip_rect()


class Painter:
    """Draw helpers bound to one frame's ImDrawList and current visual settings."""

    def __init__(
        self,
        draw: Any,
        fonts: dict[str, Any],
        accent: tuple[int, int, int],
        glass: float = 0.40,
        glow: bool = True,
        time: float = 0.0,
        font_scale: float = 1.0,
        image_ref=imgui.ImTextureRef,
    ):
        self.draw = draw
        self.fonts = fonts
        self.accent = accent
        self.glass = glass
        self.glow_on = glow
        self.time = time
        self.font_scale = max(0.5, min(2.0, float(font_scale)))
        self._measure_cache: dict[tuple[str, float, str], tuple[float, float]] = {}
        self._wrapped_cache: dict[tuple[str, float, str, float], tuple[float, float]] = {}
        self.text_primary = pack(*TEXT)
        self.text_secondary = pack(*TEXT_2)
        self.text_muted = pack(*TEXT_3)
        self.text_success = pack(*SUCCESS)
        self.text_warn = pack(*WARN)
        self.text_error = pack(*ERROR)
        self.text_white = pack(*WHITE)
        self.accent_color = pack(*accent)
        self.border_base = pack(152, 204, 238, 0.18)
        self.base_surface = (8, 16, 30)
        self.image_ref = image_ref

    # -- primitives ---------------------------------------------------------
    def accent_a(self, a: float) -> int:
        return pack(*self.accent, a)

    def text(
        self,
        font_key: str,
        size: float,
        x: float,
        y: float,
        text: str,
        color: int | None = None,
        alpha: float = 1.0,
        shadow: bool = True,
    ) -> None:
        font = self.fonts.get(font_key) or self.fonts.get("regular")
        if font is None or not text:
            return
        color = self.text_primary if color is None else color
        drawn_size = size * self.font_scale
        if shadow:
            self.draw.add_text(font, drawn_size, ImVec2(x + 1.0, y + 1.0), pack(0, 0, 0, 0.46 * alpha), text)
        self.draw.add_text(font, drawn_size, ImVec2(x, y), with_alpha(color, alpha), text)

    def measure(self, font_key: str, size: float, text: str) -> tuple[float, float]:
        key = (font_key, size, text, self.font_scale)
        cached = self._measure_cache.get(key)
        if cached is not None:
            return cached
        font = self.fonts.get(font_key) or self.fonts.get("regular")
        if font is None:
            return (0.0, 0.0)
        drawn_size = size * self.font_scale
        imgui.push_font(font, drawn_size)
        size_vec = imgui.calc_text_size(text)
        imgui.pop_font()
        result = (float(size_vec.x), float(size_vec.y))
        self._measure_cache[key] = result
        return result

    def measure_wrapped(
        self, font_key: str, size: float, text: str, wrap_width: float
    ) -> tuple[float, float]:
        if wrap_width <= 1.0 or not text:
            return self.measure(font_key, size, text)
        key = (font_key, size, text, round(wrap_width, 3), self.font_scale)
        cached = self._wrapped_cache.get(key)
        if cached is not None:
            return cached
        font = self.fonts.get(font_key) or self.fonts.get("regular")
        if font is None:
            return (0.0, 0.0)
        drawn_size = size * self.font_scale
        imgui.push_font(font, drawn_size)
        size_vec = imgui.calc_text_size(text, False, wrap_width)
        imgui.pop_font()
        result = (float(size_vec.x), float(size_vec.y))
        self._wrapped_cache[key] = result
        return result

    def wrapped_text(
        self,
        font_key: str,
        size: float,
        x: float,
        y: float,
        text: str,
        color: int | None = None,
        alpha: float = 1.0,
        wrap_width: float = 0.0,
        shadow: bool = True,
    ) -> None:
        font = self.fonts.get(font_key) or self.fonts.get("regular")
        if font is None or not text:
            return
        color = self.text_primary if color is None else color
        drawn_size = size * self.font_scale
        if shadow:
            self.draw.add_text(
                font,
                drawn_size,
                ImVec2(x + 1.0, y + 1.0),
                pack(0, 0, 0, 0.42 * alpha),
                text,
                wrap_width,
            )
        self.draw.add_text(
            font,
            drawn_size,
            ImVec2(x, y),
            with_alpha(color, alpha),
            text,
            wrap_width,
        )

    def fit(self, font_key: str, size: float, text: str, max_width: float) -> str:
        if max_width <= 0:
            return ""
        if self.measure(font_key, size, text)[0] <= max_width:
            return text
        ellipsis = "…"
        if self.measure(font_key, size, ellipsis)[0] > max_width:
            return ""
        lo, hi = 0, len(text)
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            candidate = text[:mid].rstrip() + ellipsis
            if self.measure(font_key, size, candidate)[0] <= max_width:
                best = candidate
                lo = mid + 1
            else:
                hi = mid - 1
        return best

    def panel(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        radius: float = 16.0,
        *,
        alpha: float | None = None,
        border: bool = True,
        glow: bool = False,
        accent_border: bool = False,
        tint: tuple[int, int, int] | None = None,
        shadow: bool = True,
    ) -> None:
        if w <= 0 or h <= 0:
            return
        fill_a = self.glass if alpha is None else alpha
        fill_rgb = tint or self.base_surface
        if shadow:
            self.draw.add_rect_filled(
                ImVec2(x + 2.0, y + 7.0),
                ImVec2(x + w + 2.0, y + h + 7.0),
                pack(0, 0, 0, 0.22),
                radius + 2.0,
            )
        if glow:
            for spread, a in ((8.0, 0.035), (4.0, 0.06)):
                self.draw.add_rect_filled(
                    ImVec2(x - spread, y - spread),
                    ImVec2(x + w + spread, y + h + spread),
                    self.accent_a(a),
                    radius + spread,
                )
        self.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(*fill_rgb, fill_a), radius)
        if glow:
            self.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), self.accent_a(0.25), radius, 1.2, 0)
        if border:
            color = self.accent_a(0.50) if accent_border else self.border_base
            self.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), color, radius, 1.0, 0)
            # a faint cool highlight along the top edge sells the glass surface
            self.draw.add_line(
                ImVec2(x + radius * 0.8, y + 1.0),
                ImVec2(x + w - radius * 0.8, y + 1.0),
                pack(220, 245, 255, 0.10),
                1.0,
            )

    def nested_panel(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        radius: float = 12.0,
        *,
        alpha: float = 0.20,
        border: bool = True,
        accent_border: bool = False,
    ) -> None:
        self.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(4, 11, 23, alpha), radius)
        if border:
            color = self.accent_a(0.42) if accent_border else pack(162, 208, 240, 0.12)
            self.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), color, radius, 1.0, 0)

    def line(self, x1: float, y1: float, x2: float, y2: float, color: int, thickness: float = 1.0) -> None:
        self.draw.add_line(ImVec2(x1, y1), ImVec2(x2, y2), color, thickness)

    def bar(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: float,
        total: float,
        *,
        color: int | None = None,
        track: int | None = None,
    ) -> None:
        track = pack(180, 208, 236, 0.13) if track is None else track
        color = self.accent_color if color is None else color
        radius = h / 2.0
        self.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), track, radius)
        if total > 0 and value > 0:
            fraction = clamp01(value / total)
            fill_w = max(h, w * fraction)
            self.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + fill_w, y + h), color, radius)

    def dot(self, x: float, y: float, r: float, color: int) -> None:
        self.draw.add_circle_filled(ImVec2(x, y), r, color)

    def gradient_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        left: tuple[int, int, int, float],
        right: tuple[int, int, int, float],
        *,
        vertical: bool = False,
    ) -> None:
        if vertical:
            self.draw.add_rect_filled_multi_color(
                ImVec2(x, y),
                ImVec2(x + w, y + h),
                pack(left[0], left[1], left[2], left[3]),
                pack(left[0], left[1], left[2], left[3]),
                pack(right[0], right[1], right[2], right[3]),
                pack(right[0], right[1], right[2], right[3]),
            )
        else:
            self.draw.add_rect_filled_multi_color(
                ImVec2(x, y),
                ImVec2(x + w, y + h),
                pack(left[0], left[1], left[2], left[3]),
                pack(right[0], right[1], right[2], right[3]),
                pack(right[0], right[1], right[2], right[3]),
                pack(left[0], left[1], left[2], left[3]),
            )

    def clip_push(self, x: float, y: float, w: float, h: float) -> None:
        self.draw.push_clip_rect(ImVec2(x, y), ImVec2(x + w, y + h), True)

    def clip_pop(self) -> None:
        self.draw.pop_clip_rect()

    # -- icons --------------------------------------------------------------
    def icon_snowflake(self, cx: float, cy: float, radius: float, color: int, thickness: float = 1.4) -> None:
        for i in range(6):
            angle = math.radians(i * 60.0 - 90.0)
            ex = cx + math.cos(angle) * radius
            ey = cy + math.sin(angle) * radius
            self.draw.add_line(ImVec2(cx, cy), ImVec2(ex, ey), color, thickness)
            for side in (-1, 1):
                branch_angle = angle + side * math.radians(48.0)
                bx = cx + math.cos(angle) * radius * 0.63
                by = cy + math.sin(angle) * radius * 0.63
                self.draw.add_line(
                    ImVec2(bx, by),
                    ImVec2(bx + math.cos(branch_angle) * radius * 0.25, by + math.sin(branch_angle) * radius * 0.25),
                    color,
                    thickness,
                )
        self.draw.add_circle_filled(ImVec2(cx, cy), max(1.2, radius * 0.16), color)

    def icon_grid(self, x: float, y: float, size: float, color: int, thickness: float = 1.4) -> None:
        gap = size * 0.16
        cell = (size - gap) / 2.0
        for row in range(2):
            for col in range(2):
                cx = x + col * (cell + gap)
                cy = y + row * (cell + gap)
                self.draw.add_rect(ImVec2(cx, cy), ImVec2(cx + cell, cy + cell), color, 2.0, thickness, 0)

    def icon_layers(self, x: float, y: float, size: float, color: int, thickness: float = 1.3) -> None:
        for i in range(3):
            yy = y + i * size * 0.26
            self.draw.add_line(ImVec2(x, yy), ImVec2(x + size, yy), color, thickness)
            self.draw.add_circle_filled(ImVec2(x + size * 0.18, yy + 4.2), 1.3, color)
        self.draw.add_line(ImVec2(x, y + size * 0.80), ImVec2(x + size, y + size * 0.80), color, thickness)

    def icon_command(self, x: float, y: float, size: float, color: int, thickness: float = 1.3) -> None:
        left = x + size * 0.04
        top = y + size * 0.08
        right = x + size * 0.96
        bottom = y + size * 0.72
        self.draw.add_rect(ImVec2(left, top), ImVec2(right, bottom), color, size * 0.18, thickness, 0)
        self.draw.add_line(ImVec2(x + size * 0.26, bottom), ImVec2(x + size * 0.16, y + size * 0.96), color, thickness)
        self.draw.add_line(ImVec2(x + size * 0.16, y + size * 0.96), ImVec2(x + size * 0.50, bottom), color, thickness)
        for index in range(3):
            self.draw.add_circle_filled(ImVec2(x + size * (0.28 + index * 0.22), top + (bottom - top) * 0.5), 1.25, color)

    def icon_palette(self, x: float, y: float, size: float, color: int, thickness: float = 1.3) -> None:
        cx = x + size * 0.5
        cy = y + size * 0.52
        r = size * 0.43
        self.draw.add_circle(ImVec2(cx, cy), r, color, 20, thickness)
        for angle in (-130.0, -50.0, 50.0):
            a = math.radians(angle)
            self.draw.add_circle_filled(
                ImVec2(cx + math.cos(a) * r * 0.50, cy + math.sin(a) * r * 0.50), 1.7, color
            )
        self.draw.add_circle_filled(ImVec2(cx, cy + r * 0.42), 1.6, color)

    def icon_database(self, x: float, y: float, size: float, color: int, thickness: float = 1.3) -> None:
        rx = size * 0.42
        ry = size * 0.15
        cx = x + size * 0.5
        top = y + size * 0.24
        self.draw.add_ellipse(ImVec2(cx, top), ImVec2(rx, ry), color, 0.0, 20, thickness)
        self.draw.add_line(ImVec2(cx - rx, top), ImVec2(cx - rx, top + size * 0.42), color, thickness)
        self.draw.add_line(ImVec2(cx + rx, top), ImVec2(cx + rx, top + size * 0.42), color, thickness)
        self.draw.add_ellipse(ImVec2(cx, top + size * 0.42), ImVec2(rx, ry), color, 0.0, 20, thickness)
        self.draw.add_line(
            ImVec2(cx - rx, top + size * 0.42), ImVec2(cx - rx, top + size * 0.55), color, thickness
        )
        self.draw.add_line(
            ImVec2(cx + rx, top + size * 0.42), ImVec2(cx + rx, top + size * 0.55), color, thickness
        )
        self.draw.add_ellipse(ImVec2(cx, top + size * 0.55), ImVec2(rx, ry), color, 0.0, 20, thickness)

    def icon_refresh(self, cx: float, cy: float, r: float, color: int, thickness: float = 1.5) -> None:
        points = []
        for i in range(0, 23):
            a = math.radians(35.0 + i * (285.0 / 22.0))
            points.append(ImVec2(cx + math.cos(a) * r, cy + math.sin(a) * r))
        for i in range(len(points) - 1):
            self.draw.add_line(points[i], points[i + 1], color, thickness)
        first = points[0]
        self.draw.add_line(first, ImVec2(first.x - r * 0.55, first.y - r * 0.15), color, thickness)
        self.draw.add_line(first, ImVec2(first.x + r * 0.05, first.y + r * 0.55), color, thickness)

    def icon_pin(self, cx: float, cy: float, size: float, color: int, thickness: float = 1.3) -> None:
        self.draw.add_circle(ImVec2(cx, cy - size * 0.12), size * 0.26, color, 16, thickness)
        self.draw.add_line(ImVec2(cx, cy + size * 0.10), ImVec2(cx, cy + size * 0.52), color, thickness)
        self.draw.add_line(
            ImVec2(cx - size * 0.27, cy + size * 0.52), ImVec2(cx + size * 0.27, cy + size * 0.52), color, thickness
        )

    def icon_folder(self, x: float, y: float, size: float, color: int, thickness: float = 1.3) -> None:
        h = size * 0.72
        self.draw.add_rect(ImVec2(x, y + size * 0.16), ImVec2(x + size, y + size * 0.16 + h), color, 2.0, thickness, 0)
        self.draw.add_line(ImVec2(x, y + size * 0.16), ImVec2(x, y + size * 0.16 + h), color, thickness)
        self.draw.add_line(ImVec2(x, y + size * 0.16), ImVec2(x + size * 0.40, y + size * 0.16), color, thickness)
        self.draw.add_line(
            ImVec2(x + size * 0.40, y + size * 0.16),
            ImVec2(x + size * 0.50, y),
            color,
            thickness,
        )
        self.draw.add_line(ImVec2(x + size * 0.50, y), ImVec2(x + size * 0.78, y), color, thickness)

    def icon_check(self, cx: float, cy: float, size: float, color: int, thickness: float = 1.5) -> None:
        self.draw.add_line(
            ImVec2(cx - size * 0.42, cy + size * 0.04),
            ImVec2(cx - size * 0.10, cy + size * 0.36),
            color,
            thickness,
        )
        self.draw.add_line(
            ImVec2(cx - size * 0.10, cy + size * 0.36),
            ImVec2(cx + size * 0.50, cy - size * 0.34),
            color,
            thickness,
        )

    def icon_arrow_left(self, cx: float, cy: float, size: float, color: int, thickness: float = 1.5) -> None:
        self.draw.add_line(ImVec2(cx + size * 0.35, cy), ImVec2(cx - size * 0.35, cy), color, thickness)
        self.draw.add_line(ImVec2(cx - size * 0.35, cy), ImVec2(cx, cy - size * 0.36), color, thickness)
        self.draw.add_line(ImVec2(cx - size * 0.35, cy), ImVec2(cx, cy + size * 0.36), color, thickness)

    def icon_target(self, cx: float, cy: float, r: float, color: int, thickness: float = 1.3) -> None:
        self.draw.add_circle(ImVec2(cx, cy), r, color, 24, thickness)
        self.draw.add_circle(ImVec2(cx, cy), max(1.2, r * 0.40), color, 20, thickness)
        self.draw.add_circle_filled(ImVec2(cx, cy), max(1.0, r * 0.16), color)

    def star(self, cx: float, cy: float, r: float, color: int) -> None:
        points = []
        for i in range(10):
            a = math.radians(-90.0 + i * 36.0)
            rr = r if i % 2 == 0 else r * 0.44
            points.append(ImVec2(cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        for i in range(len(points)):
            self.draw.add_line(points[i], points[(i + 1) % len(points)], color, 1.0)
            if i % 2 == 0:
                self.draw.add_line(ImVec2(cx, cy), points[i], color, 1.0)

    def hexagon(self, cx: float, cy: float, r: float, color: int, thickness: float = 1.2) -> None:
        points = []
        for i in range(6):
            a = math.radians(i * 60.0)
            points.append(ImVec2(cx + math.cos(a) * r, cy + math.sin(a) * r))
        for i in range(6):
            self.draw.add_line(points[i], points[(i + 1) % 6], color, thickness)
