#!/usr/bin/env python3
"""Frostline: an original, ImGui-rendered Arknights progress board.

The UI is intentionally custom-drawn (glass panels, rounded cards, particles,
animated accents) instead of using Dear ImGui's default widget theme. Progress
data is read locally from the game stage table and maa-agent run records. The
「指挥」 page sends user commands to a dedicated DSH game-control session; that
session's Agent uses Maa-Agent to drive the game and reports back in the chat.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import random
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from imgui_bundle import hello_imgui, imgui, immapp, ImVec2

from ai_settings import (
    AI_CONFIG_FILENAME,
    AIConfigError,
    PROVIDER_DSH,
    PROVIDER_OPENAI_COMPATIBLE,
    SecretStoreError,
    clear_saved_ai_key,
    default_secret_store,
    has_saved_ai_key,
    load_ai_config,
    save_ai_config,
)
from ai_worker import DirectAIWorker
from audit_log import AuditLog
from dsh_integration import DSHIntegration, public_dsh_snapshot
from local_model_discovery import LocalModelDiscovery, choose_discovered_model
from maa_control import MaaAgentBackend
from tool_activity import format_tool_activity
from chat_worker import FrostlineChatWorker
from data_setup import pick_folder, pick_json_file, save_selection
from demo_data import DEMO_NOTICE, build_demo_snapshot
from environment_health import build_health_report
from job_library import DeleteConfirmation, JOB_DELETE_CONFIRM_SECONDS, JobLibrary
from progress import ProgressStore, default_data_paths, load_config
from run_health import recent_guard_warnings
from ui import ERROR, SUCCESS, TEXT_3, WARN, Painter, ScaledDrawList, clamp01, mix, pack, with_alpha
from worker import DataWorker


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
SETTINGS_PATH = ROOT / "settings.json"
AI_CONFIG_PATH = ROOT / AI_CONFIG_FILENAME
CONFIG_PATH = ROOT / "config.json"
LOCAL_THEMES_PATH = ROOT / "themes.local.json"
LOG_PATH = ROOT / "frostline.log"
WINDOW_TITLE = "Frostline - 明日方舟进度"
VERSION = "0.2.0-preview.14"
BASE_W, BASE_H = 1280, 780

DEFAULT_SETTINGS = {
    "theme": "nightfall",
    "accent": "ice",
    "dim": 0.45,
    "glass": 0.60,
    "font_scale": 1.0,
    "particles": True,
    "glow": True,
    "smooth": True,
    "effects": 0.75,
    "particle_density": 0.65,
    "auto_refresh": True,
    "refresh_interval": 4.0,
    "always_on_top": False,
    "confirm_job_delete": True,
}

ACCENTS = [
    {"id": "ice", "title": "冰蓝", "subtitle": "ICE", "rgb": (104, 218, 255)},
    {"id": "violet", "title": "紫电", "subtitle": "VIOLET", "rgb": (174, 136, 255)},
    {"id": "ember", "title": "余烬", "subtitle": "EMBER", "rgb": (255, 143, 112)},
    {"id": "mint", "title": "薄荷", "subtitle": "MINT", "rgb": (113, 246, 205)},
]
ACCENT_BY_ID = {item["id"]: item for item in ACCENTS}

PAGES = [
    {
        "id": "overview",
        "nav": "总览",
        "nav_en": "OVERVIEW",
        "title": "行动总览",
        "subtitle": "自动读取 MAA 作战记录与已验证补录，掌握当前关卡与通关状态",
        "icon": "grid",
    },
    {
        "id": "command",
        "nav": "指挥",
        "nav_en": "COMMAND",
        "title": "游戏指挥",
        "subtitle": "通过专用 DSH 会话驱动 Maa-Agent，并在聊天中实时了解每一步",
        "icon": "command",
    },
    {
        "id": "chapters",
        "nav": "篇章",
        "nav_en": "CHAPTERS",
        "title": "篇章识别",
        "subtitle": "从游戏关卡表自动识别主线与活动篇章",
        "icon": "layers",
    },
    {
        "id": "ai",
        "nav": "AI 设置",
        "nav_en": "AI BACKEND",
        "title": "AI 提供方",
        "subtitle": "选择自己的 AI 后端；API Key 只保存在 Windows 凭据管理器",
        "icon": "ai",
    },
    {
        "id": "health",
        "nav": "环境",
        "nav_en": "HEALTH",
        "title": "环境健康",
        "subtitle": "只读检查应用内数据、AI、凭据、内置运行时与可选 DSH 桥；本页不调用 doctor、不连接 ADB、不启动外部程序",
        "icon": "health",
    },
    {
        "id": "theme",
        "nav": "主题",
        "nav_en": "APPEARANCE",
        "title": "视觉主题",
        "subtitle": "玻璃表面、强调色、字号与动态效果",
        "icon": "palette",
    },
    {
        "id": "data",
        "nav": "数据",
        "nav_en": "DATA",
        "title": "数据源",
        "subtitle": "本机数据、刷新设置与作业管理",
        "icon": "database",
    },
]
PAGE_BY_ID = {page["id"]: page for page in PAGES}

# Only project-generated original artwork ships as a built-in theme. Additional
# images in assets/backgrounds are discovered as local custom themes. Maintainers
# may describe private local themes in ignored themes.local.json; such entries
# are never part of a release archive.
BUILTIN_THEMES = {
    "nightfall": {
        "title": "夜航",
        "subtitle": "NIGHTFALL // ORIGINAL",
        "preview": "theme_nightfall.png",
        "accent": "violet",
        "asset": "backgrounds/nightfall.jpg",
    },
}

def load_local_theme_metadata() -> dict[str, dict[str, Any]]:
    try:
        loaded = json.loads(LOCAL_THEMES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for theme_id, meta in loaded.items():
        if (
            isinstance(theme_id, str)
            and isinstance(meta, dict)
            and isinstance(meta.get("asset"), str)
            and meta["asset"].startswith("backgrounds/")
            and ".." not in meta["asset"]
        ):
            result[theme_id] = meta
    return result

SECTION_LABELS = {
    "main": "作战关卡",
    "ex": "EX 关卡",
    "story": "剧情",
    "tutorial": "教学",
    "extra": "支线 / 高难",
    "interlude": "插曲",
    "other": "其他",
}
CATEGORY_LABELS = {
    "combat": "作战关卡",
    "raid": "突袭",
    "hard": "高难",
    "story": "剧情",
    "tutorial": "教学",
    "interlude": "插曲",
    "extra": "支线",
    "other": "其他",
}
MODE_LABELS = {"normal": "普通", "raid": "突袭", "hard": "磨难", "extra": "额外"}
FULL_ACCESS_PRESET = "danger-full-access"
CHAT_PERMISSION_LABELS = {
    "danger-full-access": "完全权限",
    "workspace-write": "工作区写入",
    "auto": "自动审批",
    "custom": "自定义",
}
CHAT_QUICK_PROMPTS = [
    ("打开游戏", "请打开明日方舟并进入主界面，先观察当前画面，不要开始关卡。"),
    ("检查环境", "请检查 Maa-Agent、MAA CLI 和模拟器连接是否正常，先不要开始关卡。"),
    ("观察画面", "请观察当前游戏画面，告诉我现在在哪个界面。"),
]
DIRECT_AI_QUICK_PROMPTS = [
    ("总结进度", "请根据应用提供的只读上下文，用三句话总结当前篇章进度。"),
    ("数据性质", "当前显示的是真实进度还是虚构演示？请说明判断依据。"),
    ("下一步建议", "请先使用只读进度工具核对当前状态，再给我一个下一步建议；不要尝试操作游戏。"),
]
CHAT_TEXT_SIZE = 14.0
CHAT_INPUT_SIZE = 14.0
CHAT_BUBBLE_PAD_X = 14.0
CHAT_BUBBLE_PAD_Y = 10.0
CHAT_MESSAGE_GAP = 14.0
CHAT_AVATAR_RADIUS = 15.0

# Win32 constants / helpers (this is a Windows desktop app).
IS_WINDOWS = sys.platform == "win32"
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SW_MINIMIZE = 6
SW_RESTORE = 9
WM_SETICON = 0x0080
ERROR_ALREADY_EXISTS = 183
SINGLE_INSTANCE_MUTEX = r"Local\FrostlineProgressDesktop"
_single_instance_mutex = None
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
DWMWA_WINDOW_CORNER_PREFERENCE = 33

if IS_WINDOWS:
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.LoadImageW.restype = wintypes.HANDLE
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SendMessageW.restype = ctypes.c_ssize_t
    try:
        _dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        _dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    except Exception:  # pragma: no cover - very old Windows
        pass


def win_find_window(title: str) -> int | None:
    if not IS_WINDOWS:
        return None
    handle = _user32.FindWindowW(None, title)
    return int(handle) if handle else None


def win_window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    if not IS_WINDOWS:
        return None
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def win_cursor_pos() -> tuple[int, int] | None:
    if not IS_WINDOWS:
        return None
    point = wintypes.POINT()
    if not _user32.GetCursorPos(ctypes.byref(point)):
        return None
    return point.x, point.y


def win_set_topmost(hwnd: int, enabled: bool) -> None:
    if not IS_WINDOWS:
        return
    after = wintypes.HWND(hwnd and (HWND_TOPMOST if enabled else HWND_NOTOPMOST))
    _user32.SetWindowPos(hwnd, after, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def win_move_window(hwnd: int, x: int, y: int) -> None:
    if not IS_WINDOWS:
        return
    _user32.SetWindowPos(hwnd, wintypes.HWND(0), int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)


def win_minimize(hwnd: int) -> None:
    if not IS_WINDOWS:
        return
    _user32.ShowWindow(hwnd, SW_MINIMIZE)


def win_acquire_single_instance() -> bool:
    """Return False when another Frostline process already owns the mutex."""
    global _single_instance_mutex
    if not IS_WINDOWS:
        return True
    handle = _kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
    if not handle:
        # If the named mutex cannot be created, keep the window-title fallback
        # in main() rather than refusing to start the app.
        return True
    _single_instance_mutex = handle
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def win_restore_and_focus(hwnd: int) -> None:
    if not IS_WINDOWS:
        return
    _user32.ShowWindow(hwnd, SW_RESTORE)
    _user32.SetWindowPos(
        hwnd,
        wintypes.HWND(0),
        0,
        0,
        0,
        0,
        SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW,
    )
    _user32.SetForegroundWindow(hwnd)


def win_apply_chrome(hwnd: int, icon_path: Path) -> None:
    if not IS_WINDOWS:
        return
    try:
        if icon_path.exists():
            hicon = _user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if hicon:
                _user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
                _user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)
    except Exception:
        pass
    try:
        preference = ctypes.c_int(2)  # DWMWCP_ROUND
        _dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except Exception:
        pass


def discover_themes() -> list[dict[str, Any]]:
    themes: list[dict[str, Any]] = []
    seen: set[str] = set()
    definitions = {**load_local_theme_metadata(), **BUILTIN_THEMES}
    # Keep the built-in original theme first regardless of local overrides.
    definitions = {**{key: definitions[key] for key in BUILTIN_THEMES if key in definitions},
                   **{key: value for key, value in definitions.items() if key not in BUILTIN_THEMES}}
    for theme_id, meta in definitions.items():
        file_path = ASSETS / meta["asset"]
        if not file_path.exists():
            continue
        item = dict(meta)
        item.update({"id": theme_id, "file": meta["asset"]})
        themes.append(item)
        seen.add(theme_id)
    folder = ASSETS / "backgrounds"
    if folder.is_dir():
        for file_path in sorted(folder.iterdir()):
            if file_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                continue
            theme_id = file_path.stem
            if theme_id in seen:
                continue
            pretty = theme_id.replace("_", " ").replace("-", " ").strip()
            if pretty:
                pretty = " ".join(part.capitalize() for part in pretty.split())
            themes.append(
                {
                    "id": theme_id,
                    "title": pretty or theme_id,
                    "subtitle": "CUSTOM",
                    "preview": None,
                    "accent": "ice",
                    "file": f"backgrounds/{file_path.name}",
                    "asset": f"backgrounds/{file_path.name}",
                }
            )
    return themes


class Settings(dict):
    def __init__(self, path: Path):
        super().__init__(DEFAULT_SETTINGS)
        self.path = path
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            # A fresh installation gets the public-safe two-click deletion default.
            return
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                for key, value in loaded.items():
                    if key in DEFAULT_SETTINGS:
                        self[key] = value
                if "confirm_job_delete" not in loaded:
                    # Preserve the explicitly requested one-click permanent
                    # deletion for an existing local profile. Saving persists it.
                    self["confirm_job_delete"] = False
        except Exception:
            pass
        self.normalize()

    def normalize(self) -> None:
        for key in ("dim", "glass", "font_scale", "effects", "particle_density", "refresh_interval"):
            try:
                self[key] = float(self[key])
            except Exception:
                self[key] = DEFAULT_SETTINGS[key]
        self["dim"] = max(0.0, min(0.75, self["dim"]))
        self["glass"] = max(0.12, min(0.78, self["glass"]))
        self["font_scale"] = max(0.85, min(1.30, self["font_scale"]))
        self["effects"] = max(0.0, min(1.0, self["effects"]))
        self["particle_density"] = max(0.0, min(1.0, self["particle_density"]))
        self["refresh_interval"] = max(1.5, min(15.0, self["refresh_interval"]))
        for key in ("particles", "glow", "smooth", "auto_refresh", "always_on_top", "confirm_job_delete"):
            self[key] = bool(self[key])

    def save(self) -> None:
        try:
            temp = self.path.with_suffix(".json.tmp")
            with temp.open("w", encoding="utf-8") as handle:
                json.dump(self, handle, ensure_ascii=False, indent=2)
            os.replace(temp, self.path)
        except Exception:
            pass


def format_time(value: Any, with_date: bool = False) -> str:
    if value is None:
        return "--:--"
    if isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(value)
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
        except Exception:
            return str(value)
    if with_date:
        return dt.strftime("%m-%d %H:%M")
    return dt.strftime("%H:%M")


def format_seconds(value: float) -> str:
    return f"{value:.1f}s" if value < 10 else f"{value:.0f}s"


def is_initial_loading(snapshot: Any, worker_error: str | None) -> bool:
    """Only hide the shell before the first result; errors open the normal UI."""
    return snapshot is None and not worker_error


def job_delete_footer(confirm_delete: bool) -> str:
    if confirm_delete:
        return f"删除或一键删除全部需在 {int(JOB_DELETE_CONFIRM_SECONDS)} 秒内再次点击确认，才会永久删除顶层作业 JSON（不进回收站）；runs 中的历史记录与 result.json 会保留。"
    return "已关闭二次确认：删除按钮与一键删除全部点击一次就会永久删除顶层作业 JSON（不进回收站）；runs 中的历史记录与 result.json 会保留。"


class FrostlineApp:
    def __init__(self, start_page: str | None = None, start_chapter: str | None = None):
        self.settings = Settings(SETTINGS_PATH)
        loaded_config = load_config(ROOT)
        self.config = {**default_data_paths(ROOT), **{key: value for key, value in loaded_config.items() if value not in (None, "")}}
        self.runtime_dir = Path(self.config["runtime_dir"])
        self.job_library = JobLibrary(self.runtime_dir)
        self.job_status: dict[str, Any] | None = None
        self.job_delete_confirmation = DeleteConfirmation(JOB_DELETE_CONFIRM_SECONDS)
        self.setup_stage = str(loaded_config.get("stage_table_path") or "")
        self.setup_runtime = str(loaded_config.get("runtime_dir") or "")
        self.setup_manual = str(loaded_config.get("manual_state_path") or "")
        self.setup_status = ""
        self.setup_status_kind = "info"
        self.ai_secret_store = default_secret_store()
        loaded_ai, self.ai_config_error = load_ai_config(AI_CONFIG_PATH)
        self.ai_config: dict[str, Any] = loaded_ai
        self.ai_draft_provider = str(loaded_ai.get("provider") or PROVIDER_OPENAI_COMPATIBLE)
        self.ai_draft_base_url = str(loaded_ai.get("base_url") or "")
        self.ai_draft_model = str(loaded_ai.get("model") or "")
        self.ai_api_key_input = ""
        self.ai_key_present = False
        self.ai_key_check_error = ""
        self.ai_key_clear_confirmation = DeleteConfirmation(10.0)
        self._refresh_ai_key_presence()
        self.ai_status = self.ai_config_error or self.ai_key_check_error or ""
        self.ai_status_kind = "error" if (self.ai_config_error or self.ai_key_check_error) else "info"
        self.ai_snapshot: dict[str, Any] = {}
        self.dsh_integration = DSHIntegration(ROOT)
        self.dsh_snapshot = self.dsh_integration.snapshot()
        self._dsh_generation = int(self.dsh_snapshot.get("generation") or 0)
        self._dsh_verify_requested = False
        self.local_model_discovery = LocalModelDiscovery()
        self.local_model_snapshot = self.local_model_discovery.snapshot()
        self._local_model_generation = int(self.local_model_snapshot.get("generation") or 0)
        self.ai_audit = AuditLog(ROOT / "ai_audit.jsonl")
        self.ai_worker = DirectAIWorker(loaded_ai, self.ai_secret_store, backend=MaaAgentBackend.discover(ROOT), audit_log=self.ai_audit)
        self.ai_worker.start()
        if self.dsh_snapshot.get("state") == "bridge_unverified":
            # Background, read-only loopback check. This never changes provider.
            self.dsh_integration.start_verify()
        self.themes = discover_themes()
        if not self.themes:
            raise RuntimeError("assets/backgrounds 中没有可用的主题图片")
        theme_ids = {theme["id"] for theme in self.themes}
        if self.settings["theme"] not in theme_ids:
            self.settings["theme"] = self.themes[0]["id"]
        if self.settings["accent"] not in ACCENT_BY_ID:
            self.settings["accent"] = "ice"
        self.theme_by_id = {theme["id"]: theme for theme in self.themes}
        self.worker = DataWorker(ROOT, interval=float(self.settings["refresh_interval"]), runtime_dir=self.runtime_dir)
        self.worker.set_auto_refresh(self.settings["auto_refresh"])
        self.worker.start()
        if start_chapter:
            self.selected_key: str | None = start_chapter
            self.worker.set_selected(start_chapter)
        else:
            self.selected_key = None
        self.page = start_page if start_page in PAGE_BY_ID else "overview"
        self.last_page = self.page
        self.page_changed_at = 0.0
        self.chat_worker = FrostlineChatWorker(ROOT)
        self.chat_snapshot: dict[str, Any] | None = None
        self.chat_error: str | None = None
        self.chat_input = ""
        self.chat_follow = True
        self.chat_input_active = False
        self.chat_focus_requested = False
        self.chat_permission_requested_at = -10.0
        self.chat_stop_requested_at = -10.0
        self.chat_new_session_requested_at = -10.0
        self.chat_last_message_count = 0
        self.chat_worker.set_active(self.page in ("command", "data"))
        self.chat_worker.start()
        self.fonts: dict[str, Any] = {}
        self.images: dict[str, tuple[Any, float, float] | None] = {}
        self.hwnd: int | None = None
        self.chrome_applied = False
        self.start_time: float | None = None
        self.fade_start: float | None = None
        self.dpi_scale = 1.0
        self.physical_width = float(BASE_W)
        self.physical_height = float(BASE_H)
        self.active_draw: Any | None = None
        self.width = float(BASE_W)
        self.height = float(BASE_H)
        self.now = 0.0
        self.dt = 0.0
        self.mx = 0.0
        self.my = 0.0
        self.click = False
        self.down = False
        self.wheel = 0.0
        self.click_consumed = False
        self.wheel_consumed = False
        self.input_enabled = False
        self.input_clip: tuple[float, float, float, float] | None = None
        self.snapshot: dict[str, Any] | None = None
        self.worker_error: str | None = None
        self.ui_error: str | None = None
        self._logged_errors: set[str] = set()
        self.scroll: dict[str, float] = {}
        self.active_slider: str | None = None
        self.settings_dirty = False
        self.toggle_anim: dict[str, float] = {}
        self.hover_control: str | None = None
        self.dragging_window = False
        self.drag_offset: tuple[int, int] | None = None
        self.refresh_flash = -10.0
        self.theme_previous: str | None = None
        self.theme_changed_at = -10.0
        self.theme_pending: str | None = None
        self.particles = self._make_particles()
        self.spinner_phase = 0.0

    # ------------------------------------------------------------------ setup
    def _make_particles(self) -> list[dict[str, float]]:
        rng = random.Random(20261217)
        particles = []
        for index in range(110):
            particles.append(
                {
                    "x": rng.uniform(0.0, BASE_W),
                    "y": rng.uniform(0.0, BASE_H),
                    "r": rng.uniform(0.6, 2.2) if index % 13 else rng.uniform(2.2, 3.4),
                    "speed": rng.uniform(4.0, 18.0),
                    "drift": rng.uniform(-7.0, 7.0),
                    "phase": rng.uniform(0.0, math.tau),
                    "alpha": rng.uniform(0.15, 0.72),
                    "twinkle": rng.uniform(0.3, 1.0),
                }
            )
        return particles

    def load_fonts(self) -> None:
        params = hello_imgui.FontLoadingParams()
        params.inside_assets = False

        def try_load(path: str, size: float) -> Any | None:
            try:
                if Path(path).exists():
                    font = hello_imgui.load_font(path, size, params)
                    if font is not None:
                        return font
            except Exception:
                pass
            return None

        regular = (
            try_load(r"C:\Windows\Fonts\msyh.ttc", 17.0)
            or try_load(r"C:\Windows\Fonts\simhei.ttf", 17.0)
            or try_load(r"C:\Windows\Fonts\simsun.ttc", 17.0)
        )
        bold = (
            try_load(r"C:\Windows\Fonts\msyhbd.ttc", 18.0)
            or try_load(r"C:\Windows\Fonts\simhei.ttf", 18.0)
            or regular
        )
        small = try_load(r"C:\Windows\Fonts\msyh.ttc", 12.5) or regular
        tech = try_load(r"C:\Windows\Fonts\bahnschrift.ttf", 13.0) or try_load(
            r"C:\Windows\Fonts\consola.ttf", 13.0
        ) or small
        self.fonts = {
            "regular": regular,
            "bold": bold,
            "small": small,
            "tech": tech,
        }

    def post_init(self) -> None:
        self._ensure_hwnd()
        if self.hwnd is not None:
            # Also gives the window foreground when it was started by the DSH
            # panel button rather than by an Explorer double-click.
            win_restore_and_focus(self.hwnd)

    def before_exit(self) -> None:
        try:
            self.worker.stop()
        except Exception:
            pass
        try:
            self.chat_worker.stop()
        except Exception:
            pass
        try:
            self.ai_worker.stop()
        except Exception:
            pass
        self.settings.save()

    # --------------------------------------------------------------- windowing
    def _ensure_hwnd(self) -> None:
        if self.hwnd is not None or not IS_WINDOWS:
            return
        handle = win_find_window(WINDOW_TITLE)
        if handle:
            self.hwnd = handle
            if not self.chrome_applied:
                win_apply_chrome(handle, ASSETS / "app_icon.ico")
                win_set_topmost(handle, bool(self.settings["always_on_top"]))
                self.chrome_applied = True

    def _set_topmost_setting(self, enabled: bool) -> None:
        self.settings["always_on_top"] = enabled
        self.settings_dirty = True
        if self.hwnd is not None:
            win_set_topmost(self.hwnd, enabled)

    def _begin_window_drag(self) -> None:
        if not IS_WINDOWS or self.hwnd is None:
            return
        cursor = win_cursor_pos()
        rect = win_window_rect(self.hwnd)
        if cursor is None or rect is None:
            return
        self.dragging_window = True
        self.drag_offset = (rect[0] - cursor[0], rect[1] - cursor[1])
        self.click_consumed = True

    def _update_window_drag(self) -> None:
        if not IS_WINDOWS or self.hwnd is None or not self.dragging_window:
            return
        if not self.down:
            self.dragging_window = False
            self.drag_offset = None
            return
        cursor = win_cursor_pos()
        if cursor is None or self.drag_offset is None:
            return
        win_move_window(self.hwnd, cursor[0] + self.drag_offset[0], cursor[1] + self.drag_offset[1])

    # ------------------------------------------------------------------ assets
    def _image(self, asset: str) -> tuple[Any, float, float] | None:
        if asset in self.images:
            return self.images[asset]
        try:
            image = hello_imgui.image_and_size_from_asset(asset)
            value = (image.texture_id, float(image.size.x), float(image.size.y))
        except Exception:
            value = None
        self.images[asset] = value
        return value

    def _theme_image(self, theme_id: str, preview: bool = False) -> tuple[Any, float, float] | None:
        theme = self.theme_by_id.get(theme_id) or self.themes[0]
        asset = theme.get("preview") if preview else theme.get("file")
        if not asset:
            asset = theme.get("file")
        return self._image(asset)

    def _set_theme(self, theme_id: str) -> None:
        if theme_id not in self.theme_by_id:
            return
        old = self.settings["theme"]
        if old == theme_id:
            return
        self.settings["theme"] = theme_id
        self.settings["accent"] = self.theme_by_id[theme_id].get("accent") or "ice"
        if self.settings["accent"] not in ACCENT_BY_ID:
            self.settings["accent"] = "ice"
        self.settings_dirty = True
        self.theme_previous = old
        self.theme_changed_at = self.now

    def _set_accent(self, accent_id: str) -> None:
        if accent_id in ACCENT_BY_ID and self.settings["accent"] != accent_id:
            self.settings["accent"] = accent_id
            self.settings_dirty = True

    @property
    def glass(self) -> float:
        return float(self.settings["glass"])

    # ------------------------------------------------------------------ input
    def _can_interact(self) -> bool:
        return self.input_enabled and not self.dragging_window

    def _mouse_in(self, x: float, y: float, w: float, h: float) -> bool:
        return x <= self.mx <= x + w and y <= self.my <= y + h

    def _in_input_clip(self) -> bool:
        if self.input_clip is None:
            return True
        x, y, w, h = self.input_clip
        return x <= self.mx <= x + w and y <= self.my <= y + h

    def _hovered(self, x: float, y: float, w: float, h: float) -> bool:
        return self._can_interact() and self._in_input_clip() and self._mouse_in(x, y, w, h)

    def _clicked(self, x: float, y: float, w: float, h: float) -> bool:
        if not self._can_interact() or self.click_consumed or not self.click:
            return False
        if self._in_input_clip() and self._mouse_in(x, y, w, h):
            self.click_consumed = True
            return True
        return False

    def _hand(self, hovered: bool) -> None:
        if hovered:
            self.hover_control = "hand"
            imgui.set_mouse_cursor(imgui.MouseCursor_.hand)

    def _scroll_by(self, key: str, x: float, y: float, w: float, h: float, content_h: float) -> float:
        maximum = max(0.0, content_h - h)
        current = max(0.0, min(maximum, self.scroll.get(key, 0.0)))
        if (
            self.can_scroll()
            and self._mouse_in(x, y, w, h)
            and not self.wheel_consumed
            and abs(self.wheel) > 0.0001
        ):
            current = max(0.0, min(maximum, current - self.wheel * 58.0))
            self.wheel_consumed = True
        self.scroll[key] = current
        return current

    def can_scroll(self) -> bool:
        return self._can_interact()

    def _scrollbar(self, p: Painter, x: float, y: float, w: float, h: float, content_h: float, scroll: float) -> None:
        if content_h <= h + 1:
            return
        track_x = x + w - 4.0
        p.draw.add_rect_filled(ImVec2(track_x, y), ImVec2(track_x + 3.0, y + h), pack(190, 220, 250, 0.10), 1.5)
        thumb_h = max(26.0, h * (h / content_h))
        max_scroll = max(1.0, content_h - h)
        thumb_y = y + (h - thumb_h) * (scroll / max_scroll)
        p.draw.add_rect_filled(
            ImVec2(track_x - 0.5, thumb_y),
            ImVec2(track_x + 3.5, thumb_y + thumb_h),
            p.accent_a(0.62),
            2.0,
        )

    # ------------------------------------------------------------------ frame
    def _poll(self) -> None:
        io = imgui.get_io()
        self.physical_width = max(1.0, float(io.display_size.x))
        self.physical_height = max(1.0, float(io.display_size.y))
        self.dpi_scale = max(0.1, self.physical_width / float(BASE_W))
        # Layout and hit-testing stay in a 1280x780 logical canvas; the draw
        # list proxy and this mouse transform handle the monitor DPI.
        self.width = float(BASE_W)
        self.height = float(BASE_H)
        self.now = float(imgui.get_time())
        self.dt = max(0.0, min(0.1, float(io.delta_time)))
        self.mx = float(io.mouse_pos.x) / self.dpi_scale
        self.my = float(io.mouse_pos.y) / self.dpi_scale
        self.click = bool(imgui.is_mouse_clicked(0))
        self.down = bool(imgui.is_mouse_down(0))
        self.wheel = float(io.mouse_wheel or 0.0)
        self.click_consumed = False
        self.wheel_consumed = False
        self.hover_control = None
        self.input_clip = None
        self._update_window_drag()
        self.snapshot, self.worker_error = self.worker.get()
        self.ai_snapshot = self.ai_worker.get()[0]
        self._poll_integrations()
        self.ai_worker.set_context(self._ai_context_text())
        self.ai_worker.set_progress_snapshot(self.snapshot)
        direct = self._is_direct_ai_active()
        self.chat_worker.set_active((not direct) and self.page in ("command", "data"))
        if direct:
            self.chat_snapshot, self.chat_error = self.ai_snapshot, None
        else:
            self.chat_snapshot, self.chat_error = self.chat_worker.get()
        if self.page != self.last_page:
            if self.page == "command":
                self.chat_follow = True
                self.chat_focus_requested = False
            self.chat_input_active = False
            self.last_page = self.page

        if self.snapshot is not None:
            requested = self.selected_key
            resolved = self.snapshot.get("selected_key")
            if requested and self.snapshot.get("selected_requested") == requested and resolved and resolved != requested:
                self.selected_key = None if resolved == self.snapshot["overview"].get("current_chapter_key") else resolved
                self.worker.set_selected(self.selected_key)

    def _is_direct_ai_active(self) -> bool:
        return str(self.ai_config.get("provider") or PROVIDER_OPENAI_COMPATIBLE) != PROVIDER_DSH

    def _ai_context_text(self) -> str:
        """Small read-only summary shared with the user's chosen direct provider."""
        snapshot = self.snapshot
        if not snapshot:
            return "当前尚未读取到进度快照。"
        overview_state = snapshot.get("overview") or {}
        chapter = overview_state.get("chapter") or {}
        meta = overview_state.get("overview") or {}
        current = chapter.get("current") or {}
        mode_names = {"normal": "普通", "raid": "突袭", "hard": "磨难", "extra": "额外"}
        lines = [
            "数据性质：" + (f"内置原创虚构演示，不是用户真实进度。{DEMO_NOTICE}" if snapshot.get("source_mode") == "demo" else "从用户本机只读加载的真实进度快照。"),
            f"当前篇章：{chapter.get('title', '未知')}（标识 {chapter.get('prefix') or chapter.get('key') or '无'}）",
            f"当前篇章通关条目：{chapter.get('cleared_entries', 0)} / {chapter.get('entry_count', 0)}；节点数 {chapter.get('node_count', 0)}",
            f"统计范围：{meta.get('total_chapters', 0)} 个已识别篇章、{meta.get('total_entries', 0)} 个条目、运行记录 {meta.get('run_count', 0)} 条",
        ]
        if current:
            result_names = {"cleared": "通关", "failed": "失败", "unknown": "结果未知"}
            result = "已通关" if current.get("cleared") else "最近结果 " + result_names.get(str(current.get("attempt_status")), "未知")
            lines.append(
                f"最近目标：{current.get('code', '')} {current.get('name', '')}，模式 {mode_names.get(str(current.get('mode')), current.get('mode', ''))}，{result}"
            )
        return "\n".join(lines)

    def _poll_integrations(self) -> None:
        dsh = self.dsh_integration.snapshot()
        self.dsh_snapshot = dsh
        generation = int(dsh.get("generation") or 0)
        if generation != self._dsh_generation:
            self._dsh_generation = generation
            if self._dsh_verify_requested:
                self._dsh_verify_requested = False
                if dsh.get("state") == "ready":
                    self.ai_draft_provider = PROVIDER_DSH
                    self.ai_status = "DSH 本地桥只读验证成功。已选择 DSH 可选后端草稿；点击「保存 DSH 选择」后才会生效，游戏控制仍遵守其独立权限流程。"
                    self.ai_status_kind = "ok"
                else:
                    self.ai_status = f"DSH 验证未通过：{dsh.get('label', '不可用')}。{dsh.get('detail', '')}"
                    self.ai_status_kind = "error"
        local = self.local_model_discovery.snapshot()
        self.local_model_snapshot = local
        generation = int(local.get("generation") or 0)
        if generation != self._local_model_generation:
            self._local_model_generation = generation
            status = str(local.get("status") or "")
            if status == "found":
                chosen = choose_discovered_model(list(local.get("results") or []))
                if chosen and self.ai_draft_provider == PROVIDER_OPENAI_COMPATIBLE:
                    name, base_url, model = chosen
                    self.ai_draft_base_url = base_url
                    self.ai_draft_model = model
                    self.ai_api_key_input = ""
                    self.ai_status = f"已发现并填入本机模型：{name} · {model}（{base_url}）。请核对后点击「保存 AI 配置」；无需填写 Key，搜索不会发送任何聊天内容。"
                    self.ai_status_kind = "ok"
                elif not chosen:
                    self.ai_status = "发现结果不含受信任的回环 /v1 地址，未填入配置。"
                    self.ai_status_kind = "error"
            elif status == "empty":
                self.ai_status = str(local.get("message") or "未发现本机模型服务。")
                self.ai_status_kind = "info"
            elif status == "error":
                self.ai_status = str(local.get("message") or "本机模型发现失败。")
                self.ai_status_kind = "error"

    def _start_local_model_discovery(self) -> None:
        if self.local_model_discovery.start():
            self.local_model_snapshot = self.local_model_discovery.snapshot()
            self.ai_status = "正在只读检查常见本机回环模型端口；不会扫描局域网、发送 Key 或修改配置。"
            self.ai_status_kind = "info"

    def _request_dsh_for_use(self) -> None:
        dsh = self.dsh_integration.snapshot()
        self.dsh_snapshot = dsh
        state = str(dsh.get("state") or "")
        if state == "ready":
            self.ai_draft_provider = PROVIDER_DSH
            self.ai_status = "已选择先前验证成功的 DSH 可选后端草稿；点击「保存 DSH 选择」后才会生效。"
            self.ai_status_kind = "info"
            return
        if dsh.get("verifying"):
            self._dsh_verify_requested = True
            self.ai_status = "正在验证 DSH 本地桥与会话；确认前不会切换 AI 后端。"
            self.ai_status_kind = "info"
            return
        self._dsh_verify_requested = True
        if self.dsh_integration.start_verify():
            self.ai_status = "正在验证 DSH 本地桥与会话；确认前不会切换 AI 后端。"
            self.ai_status_kind = "info"
        else:
            self._dsh_verify_requested = False
            self.ai_status = f"DSH 暂不可选：{dsh.get('label', '未检测到可用桥')}。{dsh.get('detail', '')}"
            self.ai_status_kind = "info"

    def _refresh_ai_key_presence(self) -> None:
        try:
            self.ai_key_present = has_saved_ai_key(self.ai_config, self.ai_secret_store)
            self.ai_key_check_error = ""
        except SecretStoreError as error:
            self.ai_key_present = False
            self.ai_key_check_error = str(error)

    def _clear_ai_saved_key(self) -> bool:
        confirmation = getattr(self, "ai_key_clear_confirmation", None)
        if confirmation is not None:
            confirmation.cancel()
        target = str(self.ai_config.get("credential_target") or "")
        try:
            deleted = clear_saved_ai_key(self.ai_config, self.ai_secret_store)
        except SecretStoreError as error:
            self.ai_key_check_error = str(error)
            self.ai_status = f"清除已保存的 API Key 失败：{error}"
            self.ai_status_kind = "error"
            return False
        self.ai_key_present = False
        self.ai_key_check_error = ""
        self.ai_api_key_input = ""
        fingerprint = target[:10] + "…" if target else "（无目标）"
        if not deleted:
            self.ai_status_kind = "info"
            self.ai_status = f"当前凭据目标 {fingerprint} 没有可清除的已保存 Key；当前会话未重置。"
            return False
        self.ai_worker.update_config(dict(self.ai_config))
        self.chat_snapshot = None
        self.chat_error = None
        self.chat_input_active = False
        self.ai_status_kind = "ok"
        self.ai_status = (
            f"已清除当前地址保存的 API Key（凭据目标指纹 {fingerprint}）。路由配置仍保留；"
            "如果当前是需要 Key 的远程服务，请重新输入并保存 Key 才能调用；本地免 Key 服务不受影响。"
        )
        return True

    def _save_ai_draft(self) -> None:
        confirmation = getattr(self, "ai_key_clear_confirmation", None)
        if confirmation is not None:
            confirmation.cancel()
        if self.ai_draft_provider == PROVIDER_DSH and getattr(self, "dsh_snapshot", {}).get("state") != "ready":
            self.ai_status = "DSH 尚未通过只读本地桥验证，未保存为当前后端。请先验证；也可继续使用自选 OpenAI 兼容/本机模型。"
            self.ai_status_kind = "error"
            return
        try:
            saved = save_ai_config(
                AI_CONFIG_PATH,
                provider=self.ai_draft_provider,
                base_url=self.ai_draft_base_url,
                model=self.ai_draft_model,
                api_key=self.ai_api_key_input,
                store=self.ai_secret_store,
            )
        except (AIConfigError, Exception) as error:
            self.ai_status = f"保存失败：{error}"
            self.ai_status_kind = "error"
            return
        self.ai_config = saved
        self.ai_draft_provider = saved["provider"]
        self.ai_draft_base_url = saved.get("base_url", "")
        self.ai_draft_model = saved.get("model", "")
        self.ai_api_key_input = ""
        self._refresh_ai_key_presence()
        self.ai_worker.update_config(saved)
        self.chat_snapshot = None
        self.chat_error = None
        self.chat_input_active = False
        self.ai_status_kind = "ok"
        if saved["provider"] == PROVIDER_DSH:
            self.ai_status = "已选择 DSH 可选后端。旧 DSH 聊天桥授权流程保持不变；请确保 DSH 正在运行并已加载进度插件。"
        else:
            self.ai_status = "AI 配置已保存。API Key（如有）只保存在 Windows 凭据管理器；可点击“测试连接”或前往「指挥」页开始对话。查询进度和请求受控启动建议使用支持工具调用的模型。"

    def _animate(self) -> None:
        smooth = bool(self.settings["smooth"])
        effects = float(self.settings["effects"])
        if (self.snapshot is not None or self.worker_error) and self.fade_start is None:
            self.fade_start = max(self.now, (self.start_time or self.now) + 0.85)
        if self.settings["particles"]:
            for particle in self.particles:
                particle["y"] += particle["speed"] * self.dt * (0.35 + effects)
                particle["x"] += particle["drift"] * self.dt * (0.4 + effects) + math.sin(
                    self.now * 0.35 + particle["phase"]
                ) * 0.25 * self.dt
                if particle["y"] > self.height + 10:
                    particle["y"] = -10.0
                    particle["x"] = random.uniform(0.0, self.width)
                if particle["x"] < -12:
                    particle["x"] = self.width + 12
                elif particle["x"] > self.width + 12:
                    particle["x"] = -12.0
        for key, target in self.toggle_anim_targets().items():
            current = self.toggle_anim.get(key, 0.0 if not target else 1.0)
            if smooth:
                current += (target - current) * min(1.0, self.dt * 12.0)
                if abs(current - target) < 0.01:
                    current = target
            else:
                current = target
            self.toggle_anim[key] = current
        if self.settings_dirty and self.active_slider is None:
            self.settings.save()
            self.settings_dirty = False

    def toggle_anim_targets(self) -> dict[str, float]:
        return {
            "particles": 1.0 if self.settings["particles"] else 0.0,
            "glow": 1.0 if self.settings["glow"] else 0.0,
            "smooth": 1.0 if self.settings["smooth"] else 0.0,
            "always_on_top": 1.0 if self.settings["always_on_top"] else 0.0,
            "auto_refresh": 1.0 if self.settings["auto_refresh"] else 0.0,
        }

    def _frame(self) -> None:
        self._ensure_hwnd()
        self._poll()
        if self.start_time is None:
            self.start_time = self.now
            self.page_changed_at = self.now
        self._animate()

        # A data/config error must not trap the window on the splash screen:
        # open the normal chrome so first-run users can see what to configure.
        loading = is_initial_loading(self.snapshot, self.worker_error)
        fade_start = self.fade_start
        if loading:
            splash_alpha = 1.0
        elif fade_start is None:
            splash_alpha = 1.0
        elif self.now < fade_start:
            splash_alpha = 1.0
        else:
            splash_alpha = clamp01(1.0 - (self.now - fade_start) / 0.75)
        self.input_enabled = (not loading) and splash_alpha <= 0.02

        theme = self.theme_by_id.get(self.settings["theme"]) or self.themes[0]
        accent = ACCENT_BY_ID.get(self.settings["accent"], ACCENTS[0])["rgb"]

        io = imgui.get_io()
        imgui.set_next_window_pos(ImVec2(0.0, 0.0), imgui.Cond_.always)
        imgui.set_next_window_size(
            ImVec2(float(io.display_size.x), float(io.display_size.y)), imgui.Cond_.always
        )
        flags = int(
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_collapse
            | imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_scroll_with_mouse
            | imgui.WindowFlags_.no_saved_settings
            | imgui.WindowFlags_.no_background
            | imgui.WindowFlags_.no_bring_to_front_on_focus
            | imgui.WindowFlags_.no_nav
        )
        imgui.begin("##frostline-root", None, flags)
        try:
            draw = ScaledDrawList(imgui.get_window_draw_list(), self.dpi_scale)
            self.active_draw = draw
            painter = Painter(
                draw,
                self.fonts,
                accent,
                glass=float(self.settings["glass"]),
                glow=bool(self.settings["glow"]),
                time=self.now,
                font_scale=float(self.settings["font_scale"]),
            )
            self._draw_background(painter, theme)
            if not loading:
                self._draw_topbar(painter)
                self._draw_sidebar(painter)
                self._draw_page_header(painter)
                if self.snapshot is not None or self.page in ("theme", "command"):
                    self._draw_current_page(painter)
                else:
                    self._draw_data_unavailable(painter)
                self._draw_transition(painter)
            if splash_alpha > 0.0:
                self._draw_splash(painter, splash_alpha)
            if self.hover_control == "hand":
                imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        finally:
            imgui.end()

    def _draw_error_fallback(self) -> None:
        io = imgui.get_io()
        imgui.set_next_window_pos(ImVec2(self.width * 0.5 - 330, self.height * 0.5 - 130))
        imgui.set_next_window_size(ImVec2(660, 260))
        imgui.begin("Frostline - 界面错误")
        imgui.text_colored((1.0, 0.45, 0.5, 1.0), "界面绘制时出错")
        imgui.separator()
        imgui.text_wrapped(self.ui_error or "未知错误")
        imgui.spacing()
        if imgui.button("重试"):
            self.ui_error = None
        imgui.end()

    def show_gui(self) -> None:
        if self.ui_error:
            self._draw_error_fallback()
            return
        try:
            self._frame()
        except Exception as error:  # noqa: BLE001 - keep the window alive and report
            self.ui_error = f"{type(error).__name__}: {error}"
            message = traceback.format_exc()
            if self.ui_error not in self._logged_errors:
                self._logged_errors.add(self.ui_error)
                try:
                    with LOG_PATH.open("a", encoding="utf-8") as handle:
                        handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{message}\n")
                except Exception:
                    pass
            print(message, file=sys.stderr)

    # ------------------------------------------------------------- background
    def _draw_background(self, p: Painter, theme: dict[str, Any]) -> None:
        draw = p.draw
        width, height = self.width, self.height
        current_id = theme["id"]

        crossfade = 1.0
        if self.theme_previous and self.theme_previous != current_id:
            age = self.now - self.theme_changed_at
            if age < 0.65:
                crossfade = clamp01(age / 0.65)
                prev = self._theme_image(self.theme_previous)
                if prev is not None:
                    self._draw_cover_image(prev, width, height, 1.0)
            else:
                self.theme_previous = None

        current = self._theme_image(current_id)
        if current is None:
            draw.add_rect_filled(ImVec2(0, 0), ImVec2(width, height), pack(6, 16, 32), 0.0)
        else:
            self._draw_cover_image(current, width, height, crossfade)

        # dimming, vignette, and a left-to-right readability gradient
        dim = float(self.settings["dim"])
        draw.add_rect_filled(ImVec2(0, 0), ImVec2(width, height), pack(2, 8, 18, dim), 0.0)
        p.gradient_rect(0.0, 0.0, width * 0.55, height, (2, 7, 16, 0.47), (2, 7, 16, 0.03))
        p.gradient_rect(0.0, 0.0, width, 130.0, (2, 7, 16, 0.58), (2, 7, 16, 0.0), vertical=True)
        p.gradient_rect(0.0, height - 180.0, width, 180.0, (2, 7, 16, 0.0), (2, 7, 16, 0.62), vertical=True)

        # a ghosted giant snowflake gives the empty left side some identity
        p.icon_snowflake(108.0, 660.0, 84.0, p.accent_a(0.055), 1.6)

        if self.settings["particles"]:
            density = float(self.settings["particle_density"])
            speed = 0.3 + float(self.settings["effects"])
            count = max(1, int(len(self.particles) * density))
            for particle in self.particles[:count]:
                twinkle = 0.65 + 0.35 * math.sin(self.now * particle["twinkle"] * 1.8 + particle["phase"])
                alpha = clamp01(particle["alpha"] * twinkle * (0.65 + 0.35 * density))
                color = pack(212, 241, 255, alpha)
                draw.add_circle_filled(ImVec2(particle["x"], particle["y"]), particle["r"], color)
                if particle["r"] > 2.1:
                    draw.add_line(
                        ImVec2(particle["x"] - particle["r"] * 2.4, particle["y"]),
                        ImVec2(particle["x"] + particle["r"] * 2.4, particle["y"]),
                        pack(190, 236, 255, alpha * 0.45),
                        0.8,
                    )
                    draw.add_line(
                        ImVec2(particle["x"], particle["y"] - particle["r"] * 2.4),
                        ImVec2(particle["x"], particle["y"] + particle["r"] * 2.4),
                        pack(190, 236, 255, alpha * 0.45),
                        0.8,
                    )
            if speed > 1.5:
                # a handful of foreground glints, enough to feel alive without
                # competing with the UI
                for i in range(5):
                    t = (self.now * 0.027 + i * 0.213) % 1.0
                    gx = width * (0.08 + 0.84 * ((i * 0.37 + 0.11) % 1.0))
                    gy = height * (0.10 + 0.80 * t)
                    draw.add_circle_filled(ImVec2(gx, gy), 1.2, pack(220, 248, 255, 0.12 * (1.0 - t)))

    def _draw_cover_image(self, image: tuple[Any, float, float], width: float, height: float, alpha: float) -> None:
        texture_id, image_w, image_h = image
        if image_w <= 0 or image_h <= 0:
            return
        uv0x, uv0y, uv1x, uv1y = cover_uv(image_w, image_h, width, height)
        self.draw_image(
            texture_id,
            0.0,
            0.0,
            width,
            height,
            uv0x,
            uv0y,
            uv1x,
            uv1y,
            pack(255, 255, 255, alpha),
        )

    def draw_image(
        self,
        texture_id: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        u0: float,
        v0: float,
        u1: float,
        v1: float,
        color: int,
    ) -> None:
        # The texture ref wrapper is required by the 1.93 draw-list API.
        ref = imgui.ImTextureRef(texture_id)
        current = self.active_draw or imgui.get_window_draw_list()
        current.add_image(ref, ImVec2(x, y), ImVec2(x + w, y + h), ImVec2(u0, v0), ImVec2(u1, v1), color)

    def _draw_brand_icon(self, p: Painter, x: float, y: float, size: float, alpha: float = 1.0) -> None:
        image = self._image("app_icon.png")
        if image is None:
            p.icon_snowflake(
                x + size * 0.5, y + size * 0.5, size * 0.43, p.accent_a(0.95 * alpha), 1.5
            )
            return
        texture_id = image[0]
        self.draw_image(
            texture_id,
            x,
            y,
            size,
            size,
            0.0,
            0.0,
            1.0,
            1.0,
            pack(255, 255, 255, alpha),
        )

    # ------------------------------------------------------------------ chrome
    def _draw_topbar(self, p: Painter) -> None:
        # brand
        self._draw_brand_icon(p, 24.0, 17.0, 28.0)
        p.text("bold", 21.0, 58.0, 14.0, "FROSTLINE", p.text_white)
        p.text("tech", 9.0, 59.0, 40.0, "ARKNIGHTS // PROGRESS", p.text_secondary, 0.85)

        # window buttons are intentionally handled before the available title
        # bar drag region
        controls = [
            ("pin", 1178.0),
            ("min", 1214.0),
            ("close", 1250.0),
        ]
        hovered_control: str | None = None
        for key, cx in controls:
            cy = 30.0
            hover = self._hovered(cx - 14.0, cy - 14.0, 28.0, 28.0)
            if hover:
                hovered_control = key
            clicked = self._clicked(cx - 14.0, cy - 14.0, 28.0, 28.0)
            active_pin = key == "pin" and self.settings["always_on_top"]
            if hover:
                bg = pack(255, 255, 255, 0.10)
                if key == "close":
                    bg = pack(255, 100, 120, 0.22)
                p.draw.add_rect_filled(ImVec2(cx - 14.0, cy - 14.0), ImVec2(cx + 14.0, cy + 14.0), bg, 8.0)
            icon_color = p.accent_a(0.95) if active_pin else p.text_secondary
            if hover:
                icon_color = p.text_white
            if key == "pin":
                p.icon_pin(cx, cy, 14.0, icon_color, 1.25)
            elif key == "min":
                p.draw.add_line(ImVec2(cx - 5.0, cy), ImVec2(cx + 5.0, cy), icon_color, 1.4)
            else:
                p.draw.add_line(ImVec2(cx - 5.0, cy - 5.0), ImVec2(cx + 5.0, cy + 5.0), icon_color, 1.4)
                p.draw.add_line(ImVec2(cx + 5.0, cy - 5.0), ImVec2(cx - 5.0, cy + 5.0), icon_color, 1.4)
            if clicked:
                if key == "pin":
                    self._set_topmost_setting(not self.settings["always_on_top"])
                elif key == "min":
                    if self.hwnd is not None:
                        win_minimize(self.hwnd)
                elif key == "close":
                    hello_imgui.get_runner_params().app_shall_exit = True
        self._hand(hovered_control is not None)

        # empty title-bar space starts a manual move; the OS title bar is hidden
        if self._can_interact() and self.click and not self.click_consumed and self.my < 62.0:
            self._begin_window_drag()
            self._hand(True)

    def _draw_sidebar(self, p: Painter) -> None:
        x, y, w, h = 22.0, 74.0, 212.0, 684.0
        p.panel(x, y, w, h, 18.0, alpha=min(0.62, self.glass + 0.06), glow=False)
        p.text("tech", 9.5, x + 20.0, y + 18.0, "WORKSPACE", p.text_secondary, 0.85)
        p.text("small", 11.0, x + 20.0, y + 34.0, "导航", p.text_secondary, 0.85)

        nav_y = y + 64.0
        for index, page in enumerate(PAGES):
            iy = nav_y + index * 62.0
            ix = x + 12.0
            iw = w - 24.0
            ih = 52.0
            selected = page["id"] == self.page
            hovered = self._hovered(ix, iy, iw, ih) and not selected
            clicked = self._clicked(ix, iy, iw, ih)
            if hovered:
                p.draw.add_rect_filled(ImVec2(ix, iy), ImVec2(ix + iw, iy + ih), pack(255, 255, 255, 0.055), 12.0)
            if selected:
                p.draw.add_rect_filled(
                    ImVec2(ix, iy), ImVec2(ix + iw, iy + ih), p.accent_a(0.14), 12.0
                )
                p.draw.add_rect(ImVec2(ix, iy), ImVec2(ix + iw, iy + ih), p.accent_a(0.35), 12.0, 1.0, 0)
                p.draw.add_rect_filled(ImVec2(ix, iy + 11.0), ImVec2(ix + 3.0, iy + ih - 11.0), p.accent_a(0.95), 1.5)
            icon_color = p.accent_color if selected else p.text_secondary
            center_y = iy + ih * 0.5
            icon_x = ix + 16.0
            if page["id"] == "overview":
                p.icon_grid(icon_x, center_y - 8.0, 16.0, icon_color, 1.35)
            elif page["id"] == "command":
                p.icon_command(icon_x, center_y - 8.0, 16.0, icon_color, 1.25)
            elif page["id"] == "chapters":
                p.icon_layers(icon_x, center_y - 8.0, 16.0, icon_color, 1.3)
            elif page["id"] == "ai":
                p.icon_snowflake(icon_x + 8.0, center_y - 8.0, 8.5, icon_color, 1.25)
            elif page["id"] == "health":
                p.icon_refresh(icon_x + 8.0, center_y - 1.0, 7.0, icon_color, 1.35)
            elif page["id"] == "theme":
                p.icon_palette(icon_x, center_y - 8.0, 16.0, icon_color, 1.3)
            else:
                p.icon_database(icon_x, center_y - 8.0, 16.0, icon_color, 1.25)
            text_color = p.text_white if selected else p.text_secondary
            p.text("bold", 14.5, ix + 44.0, iy + 8.0, page["nav"], text_color, 1.0 if selected else 0.92)
            p.text(
                "tech",
                8.8,
                ix + 45.0,
                iy + 31.0,
                page["nav_en"],
                p.accent_color if selected else p.text_muted,
                0.85,
            )
            if hovered:
                self._hand(True)
            if clicked:
                if self.page != page["id"]:
                    self.page = page["id"]
                    self.page_changed_at = self.now
                self._hand(True)

        # bottom status block
        live_y = y + h - 64.0
        p.line(x + 18.0, live_y, x + w - 18.0, live_y, pack(180, 215, 245, 0.13), 1.0)
        is_demo = bool(self.snapshot is not None and self.snapshot.get("source_mode") == "demo")
        live = self.snapshot is not None and self.settings["auto_refresh"] and self.worker_error is None and not is_demo
        if self.worker_error:
            live_color = pack(*ERROR)
        elif is_demo or not self.settings["auto_refresh"]:
            live_color = pack(*WARN)
        else:
            live_color = pack(*SUCCESS)
        pulse = 0.65 + 0.35 * math.sin(self.now * 2.8) if live and self.settings["smooth"] else 1.0
        p.dot(x + 23.0, live_y + 20.0, 3.0, with_alpha(live_color, pulse))
        p.draw.add_circle(ImVec2(x + 23.0, live_y + 20.0), 6.0, with_alpha(live_color, 0.16 * pulse), 20, 1.0)
        if self.worker_error and self.snapshot is None:
            state_text = "连接异常"
        elif self.snapshot is None:
            state_text = "正在读取"
        elif is_demo:
            state_text = "原创演示运行中" if self.settings["auto_refresh"] else "演示 · 刷新已暂停"
        elif not self.settings["auto_refresh"]:
            state_text = "已暂停"
        else:
            state_text = "自动刷新"
        p.text("small", 10.5, x + 34.0, live_y + 11.0, state_text, pack(*WARN) if is_demo else p.text_secondary)
        if self.snapshot is not None:
            p.text(
                "tech",
                8.8,
                x + 34.0,
                live_y + 27.0,
                "ORIGINAL DEMO / FICTIONAL" if is_demo else f"SYNC {format_seconds(float(self.settings['refresh_interval']))}  /  {format_time(self.snapshot.get('loaded_at'))}",
                p.text_muted,
                0.85,
            )
        p.text("tech", 8.4, x + 18.0, y + h - 24.0, "FROSTLINE 1.0   //   ORIGINAL DEMO" if is_demo else "FROSTLINE 1.0   //   LOCAL DATA", p.text_muted, 0.55)

    def _draw_page_header(self, p: Painter) -> None:
        page = PAGE_BY_ID[self.page]
        overview = self.snapshot.get("overview", {}) if self.snapshot else {}
        counts = overview.get("overview", {})
        subtitle = page["subtitle"]
        is_demo = self._is_demo_snapshot()
        direct_ai = self._is_direct_ai_active()
        if page["id"] == "command" and direct_ai:
            subtitle = "使用你选择的 AI 后端 · 只读进度查询自动执行；启动 Maa-Agent 必须由你在确认卡中逐次批准"
        elif page["id"] == "ai":
            subtitle = "OpenAI 兼容 API / 本地模型，或可选 DSH 后端；密钥不写入普通配置文件"
        if is_demo:
            if page["id"] == "overview":
                subtitle = "演示模式 · 以下名称、时间、星级与通关进度均为原创虚构内容，不是你的游戏记录"
            elif page["id"] == "chapters":
                subtitle = f"原创演示 · {counts.get('total_chapters', 0)} 个虚构篇章 / {counts.get('total_entries', 0)} 个关卡条目，仅用于体验界面"
            elif page["id"] == "data":
                subtitle = "当前使用内置原创演示进度 · 可在下方接入自己的真实本地数据"
            elif page["id"] == "command" and not direct_ai:
                subtitle = "原创演示不连接游戏；「指挥」仍需另行配置 DSH 与 Maa-Agent"
        elif page["id"] == "chapters" and counts:
            subtitle = f"自动识别主线 {counts.get('mainline_chapters', 0)} 章 · 活动 {counts.get('activity_chapters', 0)} 篇章 · {counts.get('total_entries', 0)} 个关卡条目"
        elif page["id"] == "overview" and counts:
            subtitle = f"自动识别 {counts.get('total_chapters', 0)} 个篇章 / {counts.get('total_entries', 0)} 个关卡条目 · MAA 运行记录 + 已验证补录"
        p.text("bold", 26.0, 252.0, 78.0, page["title"], p.text_white)
        if is_demo and page["id"] not in ("command", "theme", "ai"):
            badge = "原创演示 · 非真实进度"
            badge_w = max(92.0, p.measure("small", 10.4, badge)[0] + 22.0)
            badge_x = 252.0 + p.measure("bold", 26.0, page["title"])[0] + 18.0
            p.draw.add_rect_filled(ImVec2(badge_x, 84.0), ImVec2(badge_x + badge_w, 108.0), pack(*WARN, 0.14), 9.0)
            p.draw.add_rect(ImVec2(badge_x, 84.0), ImVec2(badge_x + badge_w, 108.0), pack(*WARN, 0.45), 9.0, 1.0, 0)
            p.text("small", 10.4, badge_x + 11.0, 88.0, badge, pack(*WARN), 0.98)
        p.text("small", 11.5, 252.0, 113.0, subtitle, p.text_secondary, 0.95)
        p.line(252.0, 142.0, 1260.0, 142.0, pack(170, 210, 245, 0.13), 1.0)
        p.draw.add_rect_filled(ImVec2(236.0, 84.0), ImVec2(239.0, 102.0), p.accent_a(0.85), 1.5)
        if page["id"] == "command":
            return

        # auto-refresh indicator
        if self.worker_error:
            state_color = pack(*ERROR)
            state_label = "DATA ERROR"
        elif is_demo:
            state_color = pack(*WARN)
            state_label = "ORIGINAL DEMO · FICTIONAL"
        elif not self.settings["auto_refresh"]:
            state_color = pack(*WARN)
            state_label = "PAUSED"
        else:
            state_color = pack(*SUCCESS)
            state_label = "AUTO REFRESH"
        live_x = 1009.0
        live_y = 96.0
        pulse = 0.65 + 0.35 * math.sin(self.now * 2.8) if self.settings["smooth"] else 1.0
        p.dot(live_x, live_y, 3.0, with_alpha(state_color, pulse))
        p.text("tech", 8.8, live_x + 10.0, live_y - 6.0, state_label, p.text_secondary, 0.8)
        p.text(
            "tech",
            8.4,
            live_x + 10.0,
            live_y + 8.0,
            format_seconds(float(self.settings["refresh_interval"])),
            p.text_muted,
            0.8,
        )

        # refresh button
        bx, by, bw, bh = 1140.0, 82.0, 116.0, 34.0
        hovered = self._hovered(bx, by, bw, bh)
        clicked = self._clicked(bx, by, bw, bh)
        flash = clamp01(1.0 - (self.now - self.refresh_flash) / 0.5)
        p.draw.add_rect_filled(
            ImVec2(bx, by),
            ImVec2(bx + bw, by + bh),
            p.accent_a(0.10 + (0.12 if hovered else 0.0) + flash * 0.10),
            11.0,
        )
        p.draw.add_rect(
            ImVec2(bx, by),
            ImVec2(bx + bw, by + bh),
            p.accent_a(0.30 + (0.35 if hovered else 0.0) + flash * 0.30),
            11.0,
            1.0,
            0,
        )
        p.icon_refresh(bx + 19.0, by + bh * 0.5, 5.5, p.accent_a(0.95), 1.35)
        p.text("small", 11.5, bx + 34.0, by + 8.0, "立即刷新", p.text_white if hovered else p.text_secondary)
        if hovered:
            self._hand(True)
        if clicked:
            self.worker.request_refresh()
            self.refresh_flash = self.now
            self._hand(True)

    def _draw_transition(self, p: Painter) -> None:
        age = self.now - self.page_changed_at
        if age < 0.36 and self.settings["smooth"]:
            progress = clamp01(age / 0.36)
            sweep_x = 252.0 + 1008.0 * progress
            p.line(sweep_x - 100.0, 143.0, sweep_x, 143.0, p.accent_a(0.55 * (1.0 - progress)), 2.0)
            # a very light veil makes page switches feel deliberate
            p.draw.add_rect_filled(ImVec2(0, 0), ImVec2(self.width, self.height), pack(2, 7, 14, 0.06 * (1.0 - progress)), 0.0)

    # ------------------------------------------------------------------ pages
    def _draw_current_page(self, p: Painter) -> None:
        if self.page == "overview":
            self._draw_overview(p)
        elif self.page == "command":
            self._draw_command_page(p)
        elif self.page == "chapters":
            self._draw_chapters(p)
        elif self.page == "ai":
            self._draw_ai_settings_page(p)
        elif self.page == "health":
            self._draw_health_page(p)
        elif self.page == "theme":
            self._draw_theme_page(p)
        else:
            self._draw_data_page(p)

    def _chat_layout(
        self, p: Painter, messages: list[dict[str, Any]], x: float, width: float
    ) -> tuple[list[dict[str, Any]], float]:
        """Measure the transcript once and return bubbles plus total content height."""
        items: list[dict[str, Any]] = []
        cursor = 8.0
        horizontal_pad = CHAT_BUBBLE_PAD_X * 2.0
        for message in messages:
            text = str(message.get("text") or "")
            if not text:
                continue
            role = "user" if message.get("role") == "user" else "assistant"
            natural_width = p.measure("regular", CHAT_TEXT_SIZE, text)[0]
            if role == "assistant":
                max_width = max(84.0, min(760.0, width - 36.0 - 12.0))
                bubble_x = x + 36.0
            else:
                max_width = max(84.0, min(680.0, width - 8.0))
                bubble_x = 0.0
            bubble_w = max(84.0, min(max_width, natural_width + horizontal_pad))
            if role == "user":
                bubble_x = x + width - 8.0 - bubble_w
            wrap = max(24.0, bubble_w - horizontal_pad)
            text_h = p.measure_wrapped("regular", CHAT_TEXT_SIZE, text, wrap)[1]
            bubble_h = max(34.0, text_h + CHAT_BUBBLE_PAD_Y * 2.0)
            items.append(
                {
                    "text": text,
                    "role": role,
                    "pending": bool(message.get("pending")),
                    "trace": bool(message.get("trace")),
                    "x": bubble_x,
                    "y": cursor,
                    "w": bubble_w,
                    "h": bubble_h,
                    "wrap": wrap,
                }
            )
            cursor += bubble_h + CHAT_MESSAGE_GAP
        content_h = cursor + 4.0 if items else 0.0
        return items, content_h

    def _draw_chat_messages(
        self,
        p: Painter,
        items: list[dict[str, Any]],
        x: float,
        y: float,
        height: float,
        scroll: float,
    ) -> None:
        for item in items:
            by = y + item["y"] - scroll
            if by + item["h"] < y - 4.0 or by > y + height + 4.0:
                continue
            accent_fill = 0
            if item["role"] == "assistant":
                avatar_x = x + 15.0
                avatar_y = by + CHAT_AVATAR_RADIUS + 2.0
                p.draw.add_circle_filled(
                    ImVec2(avatar_x, avatar_y), CHAT_AVATAR_RADIUS, pack(7, 22, 42, 0.96)
                )
                p.draw.add_circle(
                    ImVec2(avatar_x, avatar_y), CHAT_AVATAR_RADIUS, p.accent_a(0.32), 24, 1.0
                )
                is_trace = bool(item.get("trace"))
                if is_trace:
                    p.icon_snowflake(avatar_x, avatar_y, 6.5, pack(*WARN), 1.15)
                    fill = pack(34, 27, 17, 0.90)
                    border = pack(255, 202, 114, 0.42)
                    text_color = p.text_secondary
                else:
                    p.icon_snowflake(avatar_x, avatar_y, 6.5, p.accent_a(0.92), 1.15)
                    fill = pack(4, 13, 27, 0.88)
                    border = pack(156, 200, 235, 0.22)
                    text_color = p.text_primary
                alpha = 1.0
            else:
                fill = pack(8, 22, 42, 0.86)
                accent_fill = p.accent_a(0.10 if item["pending"] else 0.18)
                border = p.accent_a(0.28 if item["pending"] else 0.42)
                alpha = 0.80 if item["pending"] else 1.0
                text_color = p.text_white
            p.draw.add_rect_filled(
                ImVec2(item["x"], by),
                ImVec2(item["x"] + item["w"], by + item["h"]),
                fill,
                12.0,
            )
            if accent_fill:
                p.draw.add_rect_filled(
                    ImVec2(item["x"], by),
                    ImVec2(item["x"] + item["w"], by + item["h"]),
                    accent_fill,
                    12.0,
                )
            p.draw.add_rect(
                ImVec2(item["x"], by),
                ImVec2(item["x"] + item["w"], by + item["h"]),
                border,
                12.0,
                1.0,
                0,
            )
            p.wrapped_text(
                "regular",
                CHAT_TEXT_SIZE,
                item["x"] + CHAT_BUBBLE_PAD_X,
                by + CHAT_BUBBLE_PAD_Y,
                item["text"],
                text_color,
                alpha,
                wrap_width=item["wrap"],
                shadow=False,
            )

    def _active_chat_worker(self) -> Any:
        return self.ai_worker if self._is_direct_ai_active() else self.chat_worker

    def _send_chat_message(self) -> None:
        text = self.chat_input.strip()
        if not text:
            return
        self._active_chat_worker().send(text)
        self.chat_input = ""
        self.chat_input_active = False
        self.chat_focus_requested = True
        self.chat_follow = True

    def _draw_direct_approval_banner(self, p: Painter, x: float, y: float, w: float, h: float, approval: dict[str, Any]) -> None:
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(72, 48, 20, 0.62), 12.0)
        p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), pack(255, 202, 114, 0.55), 12.0, 1.3, 0)
        p.text("bold", 13.2, x + 14.0, y + 8.0, str(approval.get("title") or "批准高风险操作？"), pack(*WARN))
        p.text("small", 10.3, x + 14.0, y + 29.0, p.fit("small", 10.3, str(approval.get("summary") or ""), w - 28.0), p.text_white, 0.96)
        details = approval.get("details") or []
        line_y = y + 48.0
        for detail in list(details)[:4]:
            p.text("small", 9.5, x + 14.0, line_y, p.fit("small", 9.5, str(detail), w - 28.0), p.text_secondary, 0.94)
            line_y += 16.0
        remaining = int(approval.get("remaining_seconds") or 0)
        p.text("small", 9.4, x + 14.0, y + h - 32.0, f"仅本次有效 · 剩余约 {remaining} 秒 · 模型不能替您批准", pack(*WARN), 0.95)
        request_id = str(approval.get("id") or "")
        reject_x, approve_x, bw, bh = x + w - 286.0, x + w - 152.0, 136.0, 32.0
        by = y + h - 41.0
        if self._draw_setup_button(p, "reject_approval", "拒绝", reject_x, by, bw, bh):
            self.ai_worker.resolve_approval(request_id, False)
            self._hand(True)
        if self._draw_setup_button(p, "approve_approval", "批准本次执行", approve_x, by, bw + 2.0, bh):
            self.ai_worker.resolve_approval(request_id, True)
            self._hand(True)

    def _draw_chat_permission_banner(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        permission: str | None,
        can_grant: bool,
    ) -> None:
        label = CHAT_PERMISSION_LABELS.get(permission or "", permission or "未知")
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(72, 48, 20, 0.50), 12.0)
        p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), pack(255, 202, 114, 0.34), 12.0, 1.0, 0)
        p.text("bold", 13.0, x + 14.0, y + 8.0, "尚未开启完全权限", pack(*WARN))
        first = f"当前权限：{label}。运行 Maa-Agent、访问 ADB 并启动模拟器需要完全权限。"
        if can_grant:
            second = "只有你点击右侧按钮后，这个专用会话才会获得完全权限。"
        else:
            second = "当前 DSH 配置没有可用的完全权限预设，请先在 DSH 中配置。"
        text_width = w - 178.0
        p.text("small", 10.4, x + 14.0, y + 29.0, p.fit("small", 10.4, first, text_width), p.text_secondary, 0.96)
        p.text("small", 9.8, x + 14.0, y + 46.0, p.fit("small", 9.8, second, text_width), p.text_muted, 0.92)

        if can_grant:
            bx = x + w - 154.0
            by = y + (h - 34.0) * 0.5
            bw, bh = 140.0, 34.0
            requested = (self.now - self.chat_permission_requested_at) < 2.5
            hovered = self._hovered(bx, by, bw, bh) and not requested
            clicked = self._clicked(bx, by, bw, bh) and not requested
            p.draw.add_rect_filled(
                ImVec2(bx, by),
                ImVec2(bx + bw, by + bh),
                pack(255, 202, 114, 0.16 + (0.10 if hovered else 0.0)),
                10.0,
            )
            p.draw.add_rect(
                ImVec2(bx, by),
                ImVec2(bx + bw, by + bh),
                pack(255, 202, 114, 0.48 + (0.28 if hovered else 0.0)),
                10.0,
                1.0,
                0,
            )
            button_text = "正在开启…" if requested else "允许完全权限"
            text_w = p.measure("small", 11.2, button_text)[0]
            p.text("small", 11.2, bx + (bw - text_w) * 0.5, by + 8.0, button_text, p.text_white if hovered else p.text_secondary)
            if hovered:
                self._hand(True)
            if clicked:
                self.chat_permission_requested_at = self.now
                self.chat_worker.grant_full_access()
                self._hand(True)

    def _draw_chat_empty(
        self,
        p: Painter,
        *,
        x: float,
        y: float,
        w: float,
        h: float,
        connected: bool,
        permission: str | None,
        chat_ready: bool,
        chat_error: str | None,
        stream_error: str | None,
        running: bool,
        direct: bool = False,
        provider_label: str = "",
        config_error: str | None = None,
    ) -> None:
        center_x = x + w * 0.5
        icon_cy = y + max(48.0, min(92.0, h * 0.22))
        p.draw.add_circle_filled(ImVec2(center_x, icon_cy), 25.0, pack(8, 24, 44, 0.78))
        p.draw.add_circle(ImVec2(center_x, icon_cy), 25.0, p.accent_a(0.28), 28, 1.0)
        if direct:
            p.icon_snowflake(center_x, icon_cy, 16.0, p.accent_a(0.88), 1.25)
        else:
            p.icon_command(center_x - 15.0, icon_cy - 15.0, 30.0, p.accent_a(0.86), 1.2)

        if direct and not connected:
            title = "尚未配置可用的 AI 后端"
            body = "请先在左侧「AI 设置」中填写自己的服务地址、模型和 API Key（本地模型可不填 Key），保存后回到这里开始只读对话。"
            if config_error:
                body = f"{config_error}\n\n{body}"
        elif direct and stream_error:
            title = "上次对话未完成"
            body = str(stream_error)
        elif direct and running:
            title = "AI 正在回复…"
            body = "回复会逐字显示在这里；可随时点击右上角停止。"
        elif direct:
            title = "与你的 AI 助手开始受监督对话"
            body = f"当前后端：{provider_label}。只读进度工具会自动执行；Maa-Agent 启动等敏感工具必须由您点击批准，拒绝或超时不会执行。消息、工具查询与结果会发送到您选择的 AI 服务。"
        elif chat_error:
            title = "等待 DSH 游戏控制服务"
            body = f"{chat_error}\n请先启动 DSH，并加载「明日方舟进度」插件。"
        elif not connected:
            title = "正在连接游戏控制会话…"
            body = "正在从 DSH 读取专用会话；首次建立会话可能需要几秒钟。"
        elif permission != FULL_ACCESS_PRESET:
            title = "开启完全权限后开始对话"
            body = "游戏控制 Agent 需要运行本机命令、访问 ADB 并启动模拟器。请在会话权限卡中开启完全权限。"
        elif stream_error:
            title = "会话事件流异常"
            body = str(stream_error)
        elif running:
            title = "Agent 正在准备下一步…"
            body = "它的文字汇报和工具操作结果会实时显示在这里。"
        else:
            title = "还没有对话"
            body = "输入一条指令，或者点击下面的快捷填入，再按 Enter 发送。"

        title_w = p.measure("bold", 16.5, title)[0]
        p.text("bold", 16.5, center_x - title_w * 0.5, icon_cy + 38.0, title, p.text_white)
        body_y = icon_cy + 68.0
        wrap_w = min(560.0, w - 80.0)
        body_w, body_h = p.measure_wrapped("regular", 11.8, body, wrap_w)
        p.wrapped_text(
            "regular",
            11.8,
            center_x - body_w * 0.5,
            body_y,
            body,
            p.text_secondary,
            0.95,
            wrap_width=wrap_w,
            shadow=False,
        )

        if chat_ready and not self.chat_input and not running and not stream_error:
            label = "快捷填入 · 再按 Enter 发送"
            label_w = p.measure("small", 10.0, label)[0]
            label_y = body_y + body_h + 12.0
            p.text("small", 10.0, center_x - label_w * 0.5, label_y, label, p.text_secondary, 0.85)
            gap = 10.0
            quick_prompts = DIRECT_AI_QUICK_PROMPTS if direct else CHAT_QUICK_PROMPTS
            chip_w = [p.measure("small", 11.2, item[0])[0] + 32.0 for item in quick_prompts]
            row_w = sum(chip_w) + gap * (len(chip_w) - 1)
            chip_x = center_x - row_w * 0.5
            chip_y = label_y + 20.0
            for index, (text, prompt) in enumerate(quick_prompts):
                bw = chip_w[index]
                hovered = self._hovered(chip_x, chip_y, bw, 34.0)
                clicked = self._clicked(chip_x, chip_y, bw, 34.0)
                p.draw.add_rect_filled(
                    ImVec2(chip_x, chip_y),
                    ImVec2(chip_x + bw, chip_y + 34.0),
                    p.accent_a(0.14 + (0.08 if hovered else 0.0)),
                    17.0,
                )
                p.draw.add_rect(
                    ImVec2(chip_x, chip_y),
                    ImVec2(chip_x + bw, chip_y + 34.0),
                    p.accent_a(0.32 + (0.24 if hovered else 0.0)),
                    17.0,
                    1.0,
                    0,
                )
                text_w = p.measure("small", 11.2, text)[0]
                p.text(
                    "small",
                    11.2,
                    chip_x + (bw - text_w) * 0.5,
                    chip_y + 9.0,
                    text,
                    p.text_white if hovered else p.text_secondary,
                )
                if hovered:
                    self._hand(True)
                if clicked and not self.chat_input:
                    self.chat_input = prompt
                    self.chat_focus_requested = True
                    self.chat_follow = True
                    self._hand(True)
                chip_x += bw + gap

    def _draw_command_page(self, p: Painter) -> None:
        x, y, w, h = 252.0, 148.0, 1008.0, 612.0
        panel_alpha = max(0.62, min(0.90, self.glass + 0.20))
        p.panel(x, y, w, h, 18.0, alpha=panel_alpha)
        snapshot = self.chat_snapshot or {}
        direct = self._is_direct_ai_active()
        connected = bool(snapshot.get("connected"))
        permission = snapshot.get("permission")
        running = bool(snapshot.get("running"))
        stop_recent = running and (self.now - self.chat_stop_requested_at) < 15.0
        stream_error = snapshot.get("stream_error")
        action_error = snapshot.get("action_error")
        pending_input = snapshot.get("pending_input") or []
        chat_error = self.chat_error
        connected_ui = connected and not chat_error
        chat_ready = bool(
            self.input_enabled and connected_ui and (direct or permission == FULL_ACCESS_PRESET)
        )
        permission_label = CHAT_PERMISSION_LABELS.get(permission or "", permission or "未知")
        provider_label = str(snapshot.get("provider_label") or "AI")
        model_name = str(snapshot.get("model") or "")

        if direct:
            p.text("tech", 9.6, x + 20.0, y + 14.0, "MAA2 // BRING YOUR OWN AI", p.text_secondary, 0.85)
            p.text("bold", 20.0, x + 20.0, y + 28.0, "AI 助手 · 只读查询与人工批准", p.text_white)
            detail = f"{provider_label} · {model_name}" if model_name else "等待配置 AI 后端"
            maa_note = "Maa-Agent 已检测，启动需逐次批准" if (snapshot.get("maa_backend") or {}).get("available") else "Maa-Agent 未部署：只读模式"
            p.text("small", 11.0, x + 20.0, y + 57.0, p.fit("small", 11.0, detail + "  ·  " + maa_note, w - 250.0), p.text_secondary, 0.9)
        else:
            p.text("tech", 9.6, x + 20.0, y + 14.0, "DSH // GAME CONTROL SESSION · OPTIONAL", p.text_secondary, 0.85)
            p.text("bold", 20.0, x + 20.0, y + 28.0, "游戏控制会话", p.text_white)
            p.text("small", 11.0, x + 20.0, y + 57.0, "可选 DSH 后端 · Maa-Agent 自动操作 · 运行中可直接插话", p.text_secondary, 0.9)

        if direct and not connected:
            state_color = pack(*WARN)
            state_label = "待配置 AI"
        elif direct and stop_recent:
            state_color = pack(*WARN)
            state_label = "正在停止…"
        elif direct and running:
            state_color = p.accent_color
            state_label = "AI 回复中"
        elif direct and stream_error:
            state_color = pack(*WARN)
            state_label = "对话已停止"
        elif direct:
            state_color = pack(*SUCCESS)
            state_label = "AI 就绪"
        elif chat_error:
            state_color = pack(*ERROR)
            state_label = "DSH 未连接"
        elif not connected:
            state_color = pack(*WARN)
            state_label = "正在连接"
        elif stop_recent:
            state_color = pack(*WARN)
            state_label = "正在停止…"
        elif running:
            state_color = p.accent_color
            state_label = "Agent 正在操作"
        elif permission != FULL_ACCESS_PRESET:
            state_color = pack(*WARN)
            state_label = "待授权"
        else:
            state_color = pack(*SUCCESS)
            state_label = "Agent 空闲"
        pulse = 0.65 + 0.35 * math.sin(self.now * 2.8) if self.settings["smooth"] else 1.0
        pill_x, pill_y, pill_w, pill_h = x + w - 188.0, y + 18.0, 168.0, 30.0
        p.draw.add_rect_filled(
            ImVec2(pill_x, pill_y), ImVec2(pill_x + pill_w, pill_y + pill_h), pack(4, 14, 28, 0.80), 15.0
        )
        p.draw.add_rect(
            ImVec2(pill_x, pill_y),
            ImVec2(pill_x + pill_w, pill_y + pill_h),
            with_alpha(state_color, 0.30),
            15.0,
            1.0,
            0,
        )
        p.dot(pill_x + 16.0, pill_y + 15.0, 3.0, with_alpha(state_color, pulse))
        p.text("small", 10.6, pill_x + 27.0, pill_y + 7.0, state_label, p.text_primary, 0.95)
        if connected_ui and not running and not pending_input:
            new_x, new_y, new_w, new_h = pill_x - 10.0 - 92.0, pill_y, 92.0, 30.0
            new_pending = (self.now - self.chat_new_session_requested_at) < 3.0
            new_hovered = not new_pending and self._hovered(new_x, new_y, new_w, new_h)
            new_clicked = not new_pending and self._clicked(new_x, new_y, new_w, new_h)
            p.draw.add_rect_filled(
                ImVec2(new_x, new_y),
                ImVec2(new_x + new_w, new_y + new_h),
                p.accent_a(0.16 if new_hovered else 0.09),
                15.0,
            )
            p.draw.add_rect(
                ImVec2(new_x, new_y),
                ImVec2(new_x + new_w, new_y + new_h),
                p.accent_a(0.48 if new_hovered else 0.28),
                15.0,
                1.0,
                0,
            )
            new_label = "新建中…" if new_pending else ("清空对话" if direct else "新建会话")
            new_label_w = p.measure("small", 10.2, new_label)[0]
            p.text(
                "small",
                10.2,
                new_x + (new_w - new_label_w) * 0.5,
                new_y + 7.0,
                new_label,
                p.accent_color if not new_pending else p.text_muted,
                0.95,
            )
            if new_hovered:
                self._hand(True)
            if new_clicked:
                self.chat_new_session_requested_at = self.now
                self._active_chat_worker().new_session()
                self._hand(True)
        started_run_id = str(snapshot.get("started_run_id") or "") if direct else ""
        cancel_tracked_run = bool(started_run_id) and not running
        if (running or cancel_tracked_run) and connected_ui:
            stop_x, stop_y, stop_w, stop_h = pill_x - 10.0 - 92.0, pill_y, 92.0, 30.0
            stop_color = pack(*ERROR)
            stop_hovered = not stop_recent and self._hovered(stop_x, stop_y, stop_w, stop_h)
            stop_clicked = not stop_recent and self._clicked(stop_x, stop_y, stop_w, stop_h)
            p.draw.add_rect_filled(
                ImVec2(stop_x, stop_y),
                ImVec2(stop_x + stop_w, stop_y + stop_h),
                with_alpha(stop_color, 0.08 if stop_recent else 0.14 + (0.10 if stop_hovered else 0.0)),
                15.0,
            )
            p.draw.add_rect(
                ImVec2(stop_x, stop_y),
                ImVec2(stop_x + stop_w, stop_y + stop_h),
                with_alpha(stop_color, 0.24 if stop_recent else 0.52 + (0.18 if stop_hovered else 0.0)),
                15.0,
                1.0,
                0,
            )
            stop_label = "取消任务" if cancel_tracked_run else ("停止中…" if stop_recent else "停止")
            stop_text_w, stop_text_h = p.measure("small", 10.6, stop_label)
            p.text(
                "small",
                10.6,
                stop_x + (stop_w - stop_text_w) * 0.5,
                stop_y + (stop_h - stop_text_h) * 0.5,
                stop_label,
                p.text_secondary if stop_recent else p.text_primary,
                0.95,
            )
            if stop_hovered:
                self._hand(True)
            if stop_clicked:
                self.chat_stop_requested_at = self.now
                self._active_chat_worker().stop_agent()
                self._hand(True)
        if connected_ui:
            if direct:
                perm_color = p.accent_color
                perm_text = p.fit("small", 9.8, f"只读 · {provider_label}" + (f" · {model_name}" if model_name else ""), 310.0)
            else:
                perm_color = pack(*SUCCESS) if permission == FULL_ACCESS_PRESET else pack(*WARN)
                perm_text = f"权限 · {permission_label}"
            perm_w = p.measure("small", 9.8, perm_text)[0]
            perm_x = x + w - 20.0 - perm_w - 14.0
            p.draw.add_rect_filled(
                ImVec2(perm_x, y + 52.0),
                ImVec2(perm_x + perm_w + 14.0, y + 74.0),
                pack(4, 14, 28, 0.76),
                11.0,
            )
            p.draw.add_rect(
                ImVec2(perm_x, y + 52.0),
                ImVec2(perm_x + perm_w + 14.0, y + 74.0),
                with_alpha(perm_color, 0.26),
                11.0,
                1.0,
                0,
            )
            p.text("small", 9.8, perm_x + 7.0, y + 56.0, perm_text, perm_color, 0.95)
            content_right = perm_x - 10.0
            cost = None if direct else snapshot.get("cost")
            if isinstance(cost, dict):
                try:
                    amount = float(cost.get("amount"))
                    decimals = max(0, min(4, int(cost.get("decimals", 2))))
                except (TypeError, ValueError):
                    amount = None
                    decimals = 2
                if amount is not None and math.isfinite(amount):
                    symbol = str(cost.get("symbol") or "")
                    cost_text = f"本会话已用 {symbol}{amount:,.{decimals}f}"
                    cost_available = max(0.0, content_right - (x + 18.0))
                    cost_text = p.fit("small", 9.8, cost_text, max(0.0, cost_available - 14.0))
                    if cost_text:
                        cost_w = p.measure("small", 9.8, cost_text)[0] + 14.0
                        cost_x = content_right - cost_w
                        p.draw.add_rect_filled(
                            ImVec2(cost_x, y + 52.0),
                            ImVec2(cost_x + cost_w, y + 74.0),
                            pack(4, 14, 28, 0.76),
                            11.0,
                        )
                        p.draw.add_rect(
                            ImVec2(cost_x, y + 52.0),
                            ImVec2(cost_x + cost_w, y + 74.0),
                            p.accent_a(0.24),
                            11.0,
                            1.0,
                            0,
                        )
                        p.text("small", 9.8, cost_x + 7.0, y + 56.0, cost_text, p.text_secondary, 0.95)
                        content_right = cost_x - 10.0
            context = snapshot.get("context")
            if isinstance(context, dict):
                try:
                    used = float(context.get("usedTokens"))
                    window = float(context.get("windowTokens"))
                except (TypeError, ValueError):
                    used = window = 0.0
                if used >= 0.0 and window > 0.0 and math.isfinite(used) and math.isfinite(window):
                    ratio = max(0.0, min(1.0, used / window))
                    pct = int(round(ratio * 100.0))
                    context_text = f"上下文用量 {pct}% · {used / 10000.0:.1f}万/{window / 10000.0:.1f}万"
                    context_available = max(0.0, content_right - (x + 18.0))
                    context_text = p.fit("small", 9.8, context_text, max(0.0, context_available - 14.0))
                    if context_text:
                        context_w = p.measure("small", 9.8, context_text)[0] + 14.0
                        context_x = content_right - context_w
                        context_color = (
                            pack(*ERROR) if ratio >= 0.95 else pack(*WARN) if ratio >= 0.80 else p.accent_color
                        )
                        p.draw.add_rect_filled(
                            ImVec2(context_x, y + 52.0),
                            ImVec2(context_x + context_w, y + 74.0),
                            pack(4, 14, 28, 0.76),
                            11.0,
                        )
                        p.draw.add_rect(
                            ImVec2(context_x, y + 52.0),
                            ImVec2(context_x + context_w, y + 74.0),
                            with_alpha(context_color, 0.32),
                            11.0,
                            1.0,
                            0,
                        )
                        p.text(
                            "small",
                            9.8,
                            context_x + 7.0,
                            y + 56.0,
                            context_text,
                            context_color if ratio >= 0.80 else p.text_secondary,
                            0.95,
                        )
        p.line(x + 18.0, y + 86.0, x + w - 18.0, y + 86.0, pack(160, 205, 238, 0.13), 1.0)

        base_top = y + 96.0
        banner_h = 0.0
        approval = snapshot.get("approval") if direct and connected_ui else None
        if isinstance(approval, dict):
            banner_h = 144.0
            self._draw_direct_approval_banner(p, x + 16.0, base_top, w - 32.0, banner_h, approval)
        elif connected_ui and not direct and permission != FULL_ACCESS_PRESET:
            banner_h = 72.0
            self._draw_chat_permission_banner(
                p,
                x + 16.0,
                base_top,
                w - 32.0,
                banner_h,
                permission,
                bool(snapshot.get("can_grant_full_access", True)),
            )
        view_x = x + 16.0
        view_w = w - 32.0
        view_y = base_top + (banner_h + 10.0 if banner_h else 0.0)
        input_y = y + h - 76.0
        helper_y = input_y - 18.0
        view_bottom = helper_y - 8.0
        view_h = max(80.0, view_bottom - view_y)

        if direct:
            config_error = snapshot.get("config_error")
            if chat_error:
                helper, helper_color = chat_error, pack(*ERROR)
            elif action_error:
                helper, helper_color = str(action_error), pack(*ERROR)
            elif not connected:
                helper, helper_color = "请先到左侧「AI 设置」保存后端的连接配置。", pack(*WARN)
            elif stream_error:
                helper, helper_color = str(stream_error) + (("\n" + str(snapshot.get("stop_notice"))) if snapshot.get("stop_notice") else ""), pack(*WARN)
            elif snapshot.get("stop_notice"):
                helper, helper_color = str(snapshot["stop_notice"]), pack(*WARN)
            elif stop_recent:
                helper, helper_color = "已请求停止当前 AI 回复…", pack(*WARN)
            elif running:
                activity = str(snapshot.get("activity") or "正在流式回复…")
                trace = snapshot.get("tool_trace") or []
                suffix = f"（已调用工具 {len(trace)} 次）" if trace else ""
                helper, helper_color = f"AI {activity}{suffix} 可点击「停止」取消；敏感启动只按你的批准执行。", p.text_secondary
            elif str(snapshot.get("tool_fallback") or ""):
                helper, helper_color = str(snapshot["tool_fallback"]), pack(*WARN)
            else:
                helper, helper_color = "Enter 发送 · 工具与批准规则生效；消息、查询结果和进度摘要会发送到你选择的 AI 服务", p.text_secondary
        elif chat_error:
            helper, helper_color = chat_error, pack(*ERROR)
        elif action_error:
            helper, helper_color = str(action_error), pack(*ERROR)
        elif not connected:
            helper, helper_color = "正在连接 DSH 游戏控制会话…", p.text_secondary
        elif permission != FULL_ACCESS_PRESET:
            helper, helper_color = "允许完全权限后即可发送指令。", pack(*WARN)
        elif stream_error:
            helper, helper_color = f"会话事件流：{stream_error}", pack(*WARN)
        elif stop_recent:
            helper, helper_color = "已请求停止，等待 Agent 停止任务并确认…", pack(*WARN)
        elif pending_input:
            helper, helper_color = "Agent 正在等待你在 DSH 专用会话中确认。", pack(*WARN)
        elif running:
            helper, helper_color = "Agent 运行中：新消息会插话；点「停止」可立即中断。", p.text_secondary
        else:
            helper, helper_color = "Enter 发送 · 输入指令，例如：打开游戏并观察当前画面", p.text_secondary
        p.text(
            "small",
            10.5,
            x + 18.0,
            helper_y,
            p.fit("small", 10.5, helper, w - 36.0),
            helper_color,
            0.92,
        )

        messages = list(snapshot.get("messages") or [])
        if direct and messages:
            trace_text = format_tool_activity(snapshot.get("tool_trace") or [])
            if trace_text:
                messages.append({"role": "assistant", "text": trace_text, "pending": False, "trace": True})
        items, content_h = self._chat_layout(p, messages, view_x, view_w - 8.0)
        max_scroll = max(0.0, content_h - view_h)
        key = "command_chat"
        if self.chat_follow:
            self.scroll[key] = max_scroll
        before = self.scroll.get(key, 0.0)
        scroll = self._scroll_by(key, view_x, view_y, view_w, view_h, content_h)
        if abs(scroll - before) > 0.01 and scroll < max_scroll - 0.5:
            self.chat_follow = False
        elif scroll >= max_scroll - 0.5:
            self.chat_follow = True

        old_input_clip = self.input_clip
        self.input_clip = (view_x, view_y, view_w, view_h)
        p.clip_push(view_x, view_y, view_w, view_h)
        try:
            if messages:
                self._draw_chat_messages(p, items, view_x, view_y, view_h, scroll)
            else:
                self._draw_chat_empty(
                    p,
                    x=view_x,
                    y=view_y,
                    w=view_w,
                    h=view_h,
                    connected=connected_ui,
                    permission=permission,
                    chat_ready=chat_ready,
                    chat_error=chat_error,
                    stream_error=stream_error,
                    running=running,
                    direct=direct,
                    provider_label=provider_label,
                    config_error=snapshot.get("config_error"),
                )
        finally:
            p.clip_pop()
            self.input_clip = old_input_clip
        self._scrollbar(p, view_x, view_y, view_w, view_h, content_h, scroll)

        input_bar_x = x + 16.0
        input_bar_w = w - 32.0
        send_w = 86.0
        field_x = input_bar_x + 10.0
        field_y = input_y + 7.0
        field_w = input_bar_w - 10.0 - send_w - 20.0
        field_h = 44.0
        line_h = p.measure("regular", CHAT_INPUT_SIZE, "国Ag")[1]
        input_pad_y = max(0.0, (field_h - line_h) * 0.5)
        field_border = p.accent_a(0.26 if not self.chat_input_active else 0.52)
        p.draw.add_rect_filled(
            ImVec2(input_bar_x, input_y),
            ImVec2(input_bar_x + input_bar_w, input_y + 58.0),
            pack(3, 11, 24, 0.88),
            14.0,
        )
        p.draw.add_rect(
            ImVec2(input_bar_x, input_y),
            ImVec2(input_bar_x + input_bar_w, input_y + 58.0),
            p.accent_a(0.28),
            14.0,
            1.0,
            0,
        )
        p.draw.add_rect_filled(
            ImVec2(field_x, field_y),
            ImVec2(field_x + field_w, field_y + field_h),
            pack(2, 9, 20, 0.86),
            10.0,
        )
        p.draw.add_rect(
            ImVec2(field_x, field_y),
            ImVec2(field_x + field_w, field_y + field_h),
            field_border,
            10.0,
            1.0,
            0,
        )

        if not self.chat_input and (not self.chat_input_active or not chat_ready):
            if direct and not connected_ui:
                placeholder = "请先在「AI 设置」配置并保存 AI 后端"
            elif direct:
                placeholder = "输入消息，例如：请帮我查询当前篇章各关的进度…"
            elif not connected_ui:
                placeholder = "等待 DSH 游戏控制服务…"
            elif permission != FULL_ACCESS_PRESET:
                placeholder = "允许完全权限后即可输入指令"
            else:
                placeholder = "输入指令，例如：打开游戏并观察当前画面"
            p.text(
                "regular",
                CHAT_INPUT_SIZE,
                field_x + 10.0,
                field_y + input_pad_y,
                p.fit("regular", CHAT_INPUT_SIZE, placeholder, field_w - 20.0),
                p.text_muted,
                0.95,
                shadow=False,
            )

        scale = self.dpi_scale
        enter_pressed = bool(
            self.chat_input_active and imgui.is_key_pressed(imgui.Key.enter)
        )
        input_active_now = False
        imgui.push_font(self.fonts.get("regular"), CHAT_INPUT_SIZE * scale * p.font_scale)
        imgui.push_item_width(field_w * scale)
        imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0.0)
        imgui.push_style_var(imgui.StyleVar_.frame_rounding, 10.0 * scale)
        imgui.push_style_var(imgui.StyleVar_.frame_padding, ImVec2(10.0 * scale, input_pad_y * scale))
        imgui.push_style_color(imgui.Col_.frame_bg, 0)
        imgui.push_style_color(imgui.Col_.frame_bg_hovered, 0)
        imgui.push_style_color(imgui.Col_.frame_bg_active, 0)
        imgui.push_style_color(imgui.Col_.border, 0)
        imgui.push_style_color(imgui.Col_.border_shadow, 0)
        imgui.push_style_color(imgui.Col_.text, p.text_primary if chat_ready else p.text_muted)
        imgui.push_style_color(imgui.Col_.input_text_cursor, p.accent_color)
        imgui.push_style_color(imgui.Col_.text_selected_bg, p.accent_a(0.35))
        try:
            imgui.set_cursor_pos(ImVec2(field_x * scale, field_y * scale))
            if self.chat_focus_requested:
                if chat_ready:
                    imgui.set_keyboard_focus_here()
                self.chat_focus_requested = False
            flags = int(imgui.InputTextFlags_.enter_returns_true)
            if not chat_ready:
                flags |= int(imgui.InputTextFlags_.read_only)
            _changed, value = imgui.input_text("##frostline-chat-input", self.chat_input, flags)
            self.chat_input = value
            input_active_now = bool(imgui.is_item_active())
            self.chat_input_active = input_active_now
        finally:
            imgui.pop_style_color(8)
            imgui.pop_style_var(3)
            imgui.pop_item_width()
            imgui.pop_font()

        if input_active_now:
            p.draw.add_rect(
                ImVec2(field_x, field_y),
                ImVec2(field_x + field_w, field_y + field_h),
                p.accent_a(0.45 if chat_ready else 0.24),
                10.0,
                1.0,
                0,
            )

        if enter_pressed and chat_ready and self.chat_input.strip():
            self._send_chat_message()

        send_x = input_bar_x + input_bar_w - 10.0 - send_w
        can_send = bool(chat_ready and self.chat_input.strip())
        send_hovered = self._hovered(send_x, field_y, send_w, field_h)
        send_clicked = self._clicked(send_x, field_y, send_w, field_h)
        p.draw.add_rect_filled(
            ImVec2(send_x, field_y),
            ImVec2(send_x + send_w, field_y + field_h),
            p.accent_a(0.18 + (0.10 if send_hovered else 0.0) if can_send else 0.0),
            10.0,
        )
        if not can_send:
            p.draw.add_rect_filled(
                ImVec2(send_x, field_y),
                ImVec2(send_x + send_w, field_y + field_h),
                pack(150, 180, 210, 0.07),
                10.0,
            )
        p.draw.add_rect(
            ImVec2(send_x, field_y),
            ImVec2(send_x + send_w, field_y + field_h),
            p.accent_a(0.42 + (0.25 if send_hovered else 0.0) if can_send else 0.12),
            10.0,
            1.0,
            0,
        )
        send_text = "发送"
        send_text_font = 12.0
        send_text_w = p.measure("small", send_text_font, send_text)[0]
        send_text_y = field_y + (field_h - p.measure("small", send_text_font, send_text)[1]) * 0.5
        p.text(
            "small",
            send_text_font,
            send_x + (send_w - send_text_w) * 0.5,
            send_text_y,
            send_text,
            p.text_white if (can_send and send_hovered) else p.text_secondary if can_send else p.text_muted,
        )
        if can_send and send_hovered:
            self._hand(True)
        if send_clicked and can_send:
            self._send_chat_message()
            self._hand(True)

    def _draw_overview(self, p: Painter) -> None:
        overview = self.snapshot["overview"]
        chapter = overview["chapter"]
        summary = overview.get("current_chapter") or chapter
        current = chapter.get("current")
        cats = summary.get("categories", [])
        self._draw_hero_left(p, 252.0, 148.0, 598.0, 152.0, chapter, summary, cats)
        self._draw_hero_right(p, 866.0, 148.0, 394.0, 152.0, current)
        board_y = 316.0
        board_h = 760.0 - board_y
        p.panel(252.0, board_y, 1008.0, board_h, 18.0, alpha=min(0.56, self.glass * 0.88), glow=False)
        p.text("tech", 9.4, 270.0, board_y + 15.0, "STAGE BOARD", p.text_secondary, 0.8)
        p.text("small", 11.0, 372.0, board_y + 13.0, "关卡进度", p.text_secondary, 0.9)
        right_text = f"{chapter.get('title', '')} · 节点 {chapter.get('node_count', 0)} / 条目 {chapter.get('entry_count', 0)}"
        p.text(
            "small",
            10.0,
            1242.0 - p.measure("small", 10.0, right_text)[0],
            board_y + 14.0,
            right_text,
            p.text_muted,
            0.85,
        )
        self._draw_stage_board(
            p,
            "overview_board",
            268.0,
            board_y + 42.0,
            976.0,
            board_h - 54.0,
            chapter.get("sections", []),
            chapter.get("kind", "activity"),
            bool(summary.get("has_records")),
            chapter.get("current"),
            bool(chapter.get("has_records")),
        )

    def _draw_hero_left(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        chapter: dict[str, Any],
        summary: dict[str, Any],
        cats: list[dict[str, Any]],
    ) -> None:
        p.panel(x, y, w, h, 18.0, glow=False)
        p.text("small", 10.5, x + 18.0, y + 14.0, "当前篇章", p.text_secondary, 0.9)
        p.text("tech", 8.5, x + 70.0, y + 17.0, "CURRENT CHAPTER", p.text_muted, 0.7)
        prefix = chapter.get("prefix") or ""
        title_x = x + 18.0
        if prefix:
            badge_w = max(34.0, p.measure("tech", 10.0, prefix)[0] + 14.0)
            p.draw.add_rect_filled(
                ImVec2(title_x, y + 34.0),
                ImVec2(title_x + badge_w, y + 56.0),
                p.accent_a(0.15),
                7.0,
            )
            p.draw.add_rect(
                ImVec2(title_x, y + 34.0),
                ImVec2(title_x + badge_w, y + 56.0),
                p.accent_a(0.45),
                7.0,
                1.0,
                0,
            )
            p.text("tech", 10.0, title_x + 7.0, y + 38.0, prefix, p.accent_color, 1.0)
            title_x += badge_w + 8.0
        p.text(
            "bold",
            25.0,
            title_x,
            y + 29.0,
            p.fit("bold", 25.0, str(chapter.get("title", "未命名篇章")), x + w - 142.0 - title_x),
            p.text_white,
        )
        p.text(
            "small",
            11.2,
            x + 18.0,
            y + 68.0,
            f"节点 {chapter.get('node_count', 0)} / 条目 {chapter.get('entry_count', 0)}  ·  " + ("内置原创演示" if self._is_demo_snapshot() else "自动识别"),
            p.text_secondary,
            0.9,
        )
        # prominent clear fraction, top right
        cleared = summary.get("cleared_entries", 0)
        total = summary.get("entry_count", 0)
        p.text("small", 10.4, x + w - 102.0, y + 13.0, "已通关", p.text_secondary, 0.85)
        p.text("bold", 22.0, x + w - 102.0, y + 27.0, f"{cleared} / {total}", p.text_white)
        p.bar(x + w - 102.0, y + 57.0, 82.0, 4.0, cleared, total, color=p.accent_color)

        # category progress row
        full_width = w - 36.0
        gap = 10.0
        if cats:
            col_w = (full_width - (len(cats) - 1) * gap) / len(cats)
            for index, category in enumerate(cats):
                cx = x + 18.0 + index * (col_w + gap)
                label = CATEGORY_LABELS.get(category.get("key", ""), category.get("key", ""))
                cleared_cat = category.get("cleared", 0)
                total_cat = category.get("total", 0)
                p.text("small", 10.2, cx, y + 94.0, label, p.text_secondary, 0.88)
                value = f"{cleared_cat} / {total_cat}" if summary.get("has_records") else str(total_cat)
                p.text("tech", 9.0, cx + col_w - p.measure("tech", 9.0, value)[0], y + 95.0, value, p.text_white, 0.85)
                p.bar(
                    cx,
                    y + 116.0,
                    col_w,
                    4.0,
                    cleared_cat if summary.get("has_records") else 0,
                    total_cat,
                    color=p.text_success if summary.get("has_records") and total_cat and cleared_cat >= total_cat else p.accent_color,
                )

    def _draw_hero_right(self, p: Painter, x: float, y: float, w: float, h: float, current: dict[str, Any] | None) -> None:
        glow = bool(self.settings["glow"])
        if current:
            failed = not current.get("cleared") and current.get("attempt_status") == "failed"
            cleared = bool(current.get("cleared"))
            border_color = pack(*SUCCESS, 0.55) if cleared else pack(*ERROR, 0.50) if failed else p.accent_a(0.55)
            p.panel(
                x,
                y,
                w,
                h,
                radius=18.0,
                alpha=min(0.62, self.glass + 0.02),
                glow=glow,
                accent_border=False,
            )
            p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), border_color, 18.0, 1.0, 0)
            label = "当前目标" if not cleared else "最近通关"
            if failed:
                label = "当前目标"
            p.text("small", 10.5, x + 18.0, y + 14.0, label, p.text_secondary, 0.9)
            p.text("tech", 8.5, x + 70.0, y + 17.0, "CURRENT TARGET", p.text_muted, 0.7)
            # Cleared cards show the actual rating; the target ring remains
            # for a stage that has not been cleared yet.
            stars = current.get("stars")
            if cleared and isinstance(stars, int) and 1 <= stars <= 3:
                star_text = "★" * stars + "☆" * (3 - stars)
                star_y = y + 49.0
                star_w = p.measure("small", 19.0, star_text)[0]
                star_x = x + w - 18.0 - star_w
                filled = "★" * stars
                p.text("small", 19.0, star_x, star_y, filled, pack(*WARN), 1.0)
                if stars < 3:
                    p.text(
                        "small",
                        19.0,
                        star_x + p.measure("small", 19.0, filled)[0],
                        star_y,
                        "☆" * (3 - stars),
                        p.text_muted,
                        0.75,
                    )
                caption = "STAR RATING"
                p.text(
                    "tech",
                    7.5,
                    x + w - 18.0 - p.measure("tech", 7.5, caption)[0],
                    y + 79.0,
                    caption,
                    p.text_muted,
                    0.72,
                )
            elif cleared:
                caption = "星级未记录"
                p.text(
                    "small",
                    9.6,
                    x + w - 18.0 - p.measure("small", 9.6, caption)[0],
                    y + 58.0,
                    caption,
                    p.text_muted,
                    0.8,
                )
            else:
                ring_color = pack(*ERROR, 0.28) if failed else p.accent_a(0.28)
                p.icon_target(x + w - 46.0, y + h * 0.55, 24.0, ring_color, 1.1)
                if glow and self.settings["smooth"]:
                    pulse = 0.5 + 0.5 * math.sin(self.now * 2.5)
                    p.draw.add_circle(
                        ImVec2(x + w - 46.0, y + h * 0.55),
                        33.0 + pulse * 4.0,
                        p.accent_a(0.12 * (1.0 - pulse * 0.35)),
                        28,
                        1.2,
                    )
            code = str(current.get("code", ""))
            code_w = max(52.0, p.measure("tech", 10.5, code)[0] + 14.0)
            p.draw.add_rect_filled(
                ImVec2(x + 18.0, y + 37.0),
                ImVec2(x + 18.0 + code_w, y + 59.0),
                pack(7, 22, 41, 0.72),
                7.0,
            )
            p.draw.add_rect(
                ImVec2(x + 18.0, y + 37.0),
                ImVec2(x + 18.0 + code_w, y + 59.0),
                p.accent_a(0.35),
                7.0,
                1.0,
                0,
            )
            p.text("tech", 10.5, x + 25.0, y + 41.0, code, p.text_white, 0.95)
            mode = MODE_LABELS.get(current.get("mode", "normal"), current.get("mode", ""))
            p.text("small", 10.0, x + 18.0 + code_w + 8.0, y + 41.0, mode, p.text_secondary, 0.9)
            p.text(
                "bold",
                20.0,
                x + 18.0,
                y + 65.0,
                p.fit("bold", 20.0, str(current.get("name", "")), w - 92.0),
                p.text_white,
            )
            attempt_status = current.get("attempt_status")
            if cleared:
                result_text = "已通关"
                result_color = pack(*SUCCESS)
                if current.get("cleared_source") == "manual" and attempt_status != "cleared":
                    label = "手动补录 · "
                else:
                    label = f"最近通关 {format_time(current.get('cleared_at') or current.get('at'))} · "
            else:
                result_text = (
                    "通关" if attempt_status == "cleared" else "失败" if attempt_status == "failed" else "结果未知"
                )
                result_color = (
                    pack(*SUCCESS)
                    if attempt_status == "cleared"
                    else pack(*ERROR)
                    if attempt_status == "failed"
                    else pack(*WARN)
                )
                label = f"最新尝试 {format_time(current.get('at'))} · "
            p.text("small", 10.5, x + 18.0, y + 98.0, label, p.text_secondary, 0.9)
            p.text("small", 10.5, x + 18.0 + p.measure("small", 10.5, label)[0], y + 98.0, result_text, result_color, 1.0)
            attempts = current.get("attempts", 0)
            if attempts:
                attempt_caption = f"第 {attempts} 次尝试"
            elif current.get("cleared_source") == "manual":
                attempt_caption = "来自已验证结算截图"
            else:
                attempt_caption = "暂无运行记录"
            p.text("small", 10.0, x + 18.0, y + 118.0, attempt_caption, p.text_muted, 0.9)
        else:
            p.panel(x, y, w, h, radius=18.0, glow=False)
            p.text("small", 10.5, x + 18.0, y + 14.0, "当前目标", p.text_secondary, 0.9)
            p.text("tech", 8.5, x + 70.0, y + 17.0, "CURRENT TARGET", p.text_muted, 0.7)
            p.icon_target(x + w - 46.0, y + h * 0.55, 24.0, p.text_muted, 1.1)
            p.text("small", 13.0, x + 18.0, y + 66.0, "还没有可显示的 MAA 战斗记录", p.text_secondary, 0.9)
            p.text("tech", 9.0, x + 18.0, y + 92.0, "WAITING FOR A RUN", p.text_muted, 0.7)

    # ------------------------------------------------------------- stage board
    def _stage_layout(
        self, sections: list[dict[str, Any]], width: float
    ) -> tuple[list[dict[str, Any]], float, int, float, float]:
        gap = 12.0
        card_h = 88.0
        header_h = 30.0
        section_gap = 18.0
        columns = max(1, min(4, int((width + gap) // (200.0 + gap))))
        card_w = (width - (columns - 1) * gap) / columns
        items: list[dict[str, Any]] = []
        cursor_y = 0.0
        for section in sections:
            stages = section.get("stages") or []
            items.append({"type": "header", "y": cursor_y, "section": section})
            cursor_y += header_h
            for row_start in range(0, len(stages), columns):
                row = stages[row_start : row_start + columns]
                for col, stage in enumerate(row):
                    items.append(
                        {
                            "type": "card",
                            "y": cursor_y,
                            "x": col * (card_w + gap),
                            "w": card_w,
                            "h": card_h,
                            "stage": stage,
                        }
                    )
                cursor_y += card_h + gap
            cursor_y += section_gap - gap
        return items, cursor_y, columns, header_h, card_h

    def _draw_stage_board(
        self,
        p: Painter,
        key: str,
        x: float,
        y: float,
        w: float,
        h: float,
        sections: list[dict[str, Any]],
        chapter_kind: str,
        has_records: bool,
        chapter_current: dict[str, Any] | None,
        chapter_has_records: bool,
        *,
        scroll_reset: bool = False,
    ) -> None:
        if scroll_reset:
            self.scroll[key] = 0.0
        items, layout_h, _columns, _header_h, _card_h = self._stage_layout(sections, w)
        top_offset = 0.0 if chapter_has_records else 28.0
        content_h = layout_h + top_offset + 8.0
        scroll = self._scroll_by(key, x, y, w, h, content_h)
        old_input_clip = self.input_clip
        self.input_clip = (x, y, w, h)
        p.clip_push(x, y, w, h)
        try:
            if not chapter_has_records:
                note = (
                    "演示篇章：这里刻意展示尚未开始的虚构关卡，未记录任何通关。"
                    if self._is_demo_snapshot()
                    else "此篇章还没有 MAA 战斗记录。已通关的剧情/教学模式可在手动补录文件中维护。"
                )
                p.text("small", 10.2, x, y + 4.0 - scroll, note, p.text_muted, 0.9)
            for item in items:
                iy = y + top_offset + item["y"] - scroll
                if iy > y + h + 30 or iy + item.get("h", 40.0) < y - 30:
                    continue
                if item["type"] == "header":
                    self._draw_section_header(p, x, iy, w, item["section"], chapter_kind)
                else:
                    self._draw_stage_card(
                        p,
                        x + item["x"],
                        iy,
                        item["w"],
                        item["h"],
                        item["stage"],
                        chapter_kind,
                        bool(chapter_has_records),
                    )
        finally:
            p.clip_pop()
            self.input_clip = old_input_clip
        self._scrollbar(p, x, y, w, h, content_h, scroll)

    def _draw_section_header(self, p: Painter, x: float, y: float, w: float, section: dict[str, Any], chapter_kind: str) -> None:
        key = section.get("key", "other")
        label = SECTION_LABELS.get(key, key)
        if key == "main" and chapter_kind == "mainline":
            label = "主线关卡"
        p.draw.add_rect_filled(ImVec2(x, y + 5.0), ImVec2(x + 3.0, y + 18.0), p.accent_a(0.85), 1.5)
        p.text("bold", 13.0, x + 11.0, y + 2.0, label, p.text_white)
        count = len(section.get("stages") or [])
        count_text = f"{count} 关"
        p.text("small", 9.5, x + w - p.measure("small", 9.5, count_text)[0], y + 5.0, count_text, p.text_muted, 0.85)

    def _variant_rows(self, stage: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        rows: list[tuple[str, dict[str, Any]]] = []
        for mode in ("normal", "raid", "hard"):
            variant = stage.get(mode)
            if variant:
                rows.append((mode, variant))
        for variant in stage.get("extras") or []:
            rows.append(("extra", variant))
        return rows

    def _draw_stage_card(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        stage: dict[str, Any],
        chapter_kind: str,
        chapter_has_records: bool,
    ) -> None:
        rows = self._variant_rows(stage)
        complete = bool(rows) and all(row[1].get("cleared") for row in rows)
        current = stage.get("current")
        fill_alpha = min(0.48, max(0.20, self.glass * 0.78))
        if complete:
            p.draw.add_rect_filled(
                ImVec2(x, y), ImVec2(x + w, y + h), pack(*SUCCESS, 0.045), 11.0
            )
        if current:
            pulse = 0.5 + 0.5 * math.sin(self.now * 2.4) if self.settings["smooth"] and self.settings["glow"] else 1.0
            if self.settings["glow"]:
                p.draw.add_rect_filled(
                    ImVec2(x - 5.0, y - 5.0),
                    ImVec2(x + w + 5.0, y + h + 5.0),
                    p.accent_a(0.035 + 0.03 * pulse),
                    14.0,
                )
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(7, 17, 32, fill_alpha), 11.0)
        p.draw.add_rect(
            ImVec2(x, y),
            ImVec2(x + w, y + h),
            p.accent_a(0.55) if current else pack(*SUCCESS, 0.22) if complete else pack(160, 208, 242, 0.12),
            11.0,
            1.0 if not current else 1.4,
            0,
        )
        if current:
            pulse = 0.5 + 0.5 * math.sin(self.now * 2.4) if self.settings["smooth"] and self.settings["glow"] else 1.0
            if self.settings["glow"]:
                p.draw.add_rect(
                    ImVec2(x, y),
                    ImVec2(x + w, y + h),
                    p.accent_a(0.15 + 0.25 * pulse),
                    11.0,
                    2.0,
                    0,
                )
        if rows:
            p.draw.add_line(
                ImVec2(x + 10.0, y + 1.0),
                ImVec2(x + w - 10.0, y + 1.0),
                pack(220, 245, 255, 0.10),
                1.0,
            )
        code = str(stage.get("code", ""))
        code_w = max(43.0, p.measure("tech", 10.2, code)[0] + 14.0)
        code_color = p.accent_color if current else p.text_secondary
        p.draw.add_rect_filled(
            ImVec2(x + 10.0, y + 10.0),
            ImVec2(x + 10.0 + code_w, y + 30.0),
            pack(5, 16, 30, 0.64),
            6.0,
        )
        p.draw.add_rect(
            ImVec2(x + 10.0, y + 10.0),
            ImVec2(x + 10.0 + code_w, y + 30.0),
            p.accent_a(0.38) if current else pack(170, 210, 245, 0.13),
            6.0,
            1.0,
            0,
        )
        p.text("tech", 10.2, x + 17.0, y + 13.0, code, code_color, 0.95)
        name_x = x + 10.0 + code_w + 8.0
        name_right = x + w - 24.0
        p.text(
            "regular",
            11.8,
            name_x,
            y + 12.0,
            p.fit("regular", 11.8, str(stage.get("name", "")), max(20.0, name_right - name_x)),
            p.text_white,
            0.95,
        )
        if current:
            p.dot(x + w - 15.0, y + 18.0, 3.0, p.accent_a(0.95))
            p.draw.add_circle(ImVec2(x + w - 15.0, y + 18.0), 6.0, p.accent_a(0.20), 20, 1.0)
        elif complete:
            p.icon_check(x + w - 16.0, y + 18.0, 12.0, p.text_success, 1.3)

        show_mode = len(rows) > 1
        chip_x = x + 10.0
        chip_y = y + h - 31.0
        chip_font_size = 9.8
        for index, (mode, variant) in enumerate(rows[:3]):
            is_current = bool(current and current.get("mode") == mode)
            state_key, state_label, state_color = self._variant_state(
                variant, is_current, chapter_has_records, current is not None
            )
            label = (f"{MODE_LABELS.get(mode, mode)} · " if show_mode else "") + state_label
            if variant.get("cleared") and variant.get("stars") in (2, 3):
                label += f" {int(variant['stars'])}★"
            text_w = p.measure("small", chip_font_size, label)[0]
            chip_w = text_w + 16.0
            if chip_x + chip_w > x + w - 10.0:
                break
            p.draw.add_rect_filled(
                ImVec2(chip_x, chip_y),
                ImVec2(chip_x + chip_w, chip_y + 19.0),
                with_alpha(state_color, 0.14 if state_key in ("cleared", "current", "failed", "unknown") else 0.09),
                9.5,
            )
            p.draw.add_rect(
                ImVec2(chip_x, chip_y),
                ImVec2(chip_x + chip_w, chip_y + 19.0),
                with_alpha(state_color, 0.30 if state_key in ("cleared", "current") else 0.14),
                9.5,
                1.0,
                0,
            )
            p.text("small", chip_font_size, chip_x + 8.0, chip_y + 3.0, label, state_color, 0.95)
            chip_x += chip_w + 5.0
        if not rows:
            p.text("small", 10.0, x + 10.0, chip_y + 3.0, "无记录", p.text_muted, 0.85)

    def _variant_state(
        self,
        variant: dict[str, Any],
        is_current: bool,
        chapter_has_records: bool,
        chapter_has_current: bool,
    ) -> tuple[str, str, int]:
        if variant.get("cleared"):
            return "cleared", "已通关", pack(*SUCCESS)
        if is_current:
            return "current", "当前关卡", self.painter_accent()
        if variant.get("attempts", 0) > 0:
            if variant.get("last_attempt_status") == "unknown":
                return "unknown", "结果未知", pack(*WARN)
            return "failed", "未通关", pack(*ERROR)
        if chapter_has_current and chapter_has_records:
            return "idle", "未开始", pack(*TEXT_3)
        return "idle", "未记录", pack(*TEXT_3)

    def painter_accent(self) -> int:
        accent = ACCENT_BY_ID.get(self.settings["accent"], ACCENTS[0])["rgb"]
        return pack(*accent)

    # ------------------------------------------------------------------ chapters
    def _draw_chapters(self, p: Painter) -> None:
        overview = self.snapshot["overview"]
        overview_meta = overview.get("overview", {})
        chapters = overview.get("chapters", {})
        events = chapters.get("events") or []
        mainline = chapters.get("mainline") or []
        current_key = overview.get("current_chapter_key")

        # left chapter browser
        lx, ly, lw, lh = 252.0, 148.0, 300.0, 612.0
        p.panel(lx, ly, lw, lh, 18.0, alpha=min(0.58, self.glass * 0.9))
        p.text("small", 10.5, lx + 18.0, ly + 14.0, "篇章列表", p.text_secondary, 0.9)
        p.text("tech", 8.8, lx + 18.0, ly + 33.0, "CHAPTERS", p.text_muted, 0.75)
        list_x = lx + 14.0
        list_y = ly + 50.0
        list_w = lw - 28.0
        list_h = lh - 64.0

        def chapter_items() -> list[dict[str, Any]]:
            result: list[dict[str, Any]] = []
            result.append({"type": "group", "label": "活动篇章", "count": f"{len(events)} / {overview_meta.get('activity_chapters', 0)}"})
            result.append({"type": "note", "text": "以下为原创虚构演示篇章，不是游戏数据" if self._is_demo_snapshot() else "只列出当前活动和有运行记录的活动"})
            for summary in events:
                result.append({"type": "chapter", "summary": summary})
            result.append({"type": "group", "label": "主线篇章", "count": str(len(mainline))})
            for summary in mainline:
                result.append({"type": "chapter", "summary": summary})
            return result

        items = chapter_items()
        # compute heights
        cursor = 0.0
        for item in items:
            if item["type"] == "group":
                cursor += 34.0
            elif item["type"] == "note":
                cursor += 22.0
            else:
                cursor += 56.0
        content_h = cursor + 6.0
        scroll = self._scroll_by("chapter_list", list_x, list_y, list_w, list_h, content_h)
        old_input_clip = self.input_clip
        self.input_clip = (list_x, list_y, list_w, list_h)
        p.clip_push(list_x, list_y, list_w, list_h)
        try:
            cursor = 0.0
            for item in items:
                if item["type"] == "group":
                    if list_y + cursor - scroll + 34.0 >= list_y:
                        p.text(
                            "small",
                            11.0,
                            list_x + 2.0,
                            list_y + cursor - scroll + 7.0,
                            item["label"],
                            p.text_secondary,
                            0.9,
                        )
                        count_text = item["count"]
                        p.text(
                            "tech",
                            8.7,
                            list_x + list_w - p.measure("tech", 8.7, count_text)[0],
                            list_y + cursor - scroll + 8.0,
                            count_text,
                            p.text_muted,
                            0.85,
                        )
                    cursor += 34.0
                elif item["type"] == "note":
                    if list_y + cursor - scroll + 22.0 >= list_y:
                        p.text(
                            "small",
                            9.3,
                            list_x + 2.0,
                            list_y + cursor - scroll + 3.0,
                            item["text"],
                            p.text_muted,
                            0.8,
                        )
                    cursor += 22.0
                else:
                    iy = list_y + cursor - scroll
                    self._draw_chapter_item(
                        p,
                        list_x,
                        iy,
                        list_w,
                        52.0,
                        item["summary"],
                        item["summary"].get("key") == current_key,
                        item["summary"].get("key") == (self.selected_key or overview.get("selected_chapter_key")),
                        list_y,
                        list_h,
                    )
                    cursor += 56.0
        finally:
            p.clip_pop()
            self.input_clip = old_input_clip
        self._scrollbar(p, list_x, list_y, list_w, list_h, content_h, scroll)

        # right detail
        rx, ry, rw, rh = 566.0, 148.0, 694.0, 612.0
        detail = self.snapshot["chapter"]["chapter"]
        chapter = detail
        self._draw_chapter_detail(p, rx, ry, rw, rh, chapter, current_key, bool(overview_meta.get("current_chapter_key")))

    def _draw_chapter_item(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        summary: dict[str, Any],
        is_current: bool,
        selected: bool,
        clip_y: float,
        clip_h: float,
    ) -> None:
        visible = y + h > clip_y and y < clip_y + clip_h
        if not visible:
            return
        hovered = self._hovered(x, y, w, h)
        clicked = self._clicked(x, y, w, h)
        if selected:
            p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.14), 10.0)
            p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.35), 10.0, 1.0, 0)
        elif hovered:
            p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(255, 255, 255, 0.055), 10.0)
        if selected:
            p.draw.add_rect_filled(ImVec2(x, y + 10.0), ImVec2(x + 3.0, y + h - 10.0), p.accent_a(0.95), 1.5)
        prefix = summary.get("prefix") or ""
        if summary.get("kind") != "mainline" and prefix:
            prefix_w = max(28.0, p.measure("tech", 8.8, prefix)[0] + 10.0)
            p.draw.add_rect_filled(
                ImVec2(x + 9.0, y + 8.0), ImVec2(x + 9.0 + prefix_w, y + 25.0), pack(5, 17, 32, 0.62), 5.0
            )
            p.text("tech", 8.8, x + 14.0, y + 10.0, prefix, p.accent_color if selected else p.text_secondary, 0.9)
            title_x = x + 9.0 + prefix_w + 6.0
        else:
            title_x = x + 10.0
        title_w = x + w - 14.0 - title_x
        p.text(
            "bold",
            12.0,
            title_x,
            y + 9.0,
            p.fit("bold", 12.0, str(summary.get("title", "")), title_w),
            p.text_white if selected else p.text_primary,
        )
        if is_current:
            p.draw.add_rect_filled(ImVec2(x + w - 39.0, y + 7.0), ImVec2(x + w - 10.0, y + 22.0), p.accent_a(0.16), 7.0)
            p.text("small", 8.8, x + w - 34.0, y + 9.0, "当前", p.accent_color, 0.9)
        sub = f"节点 {summary.get('node_count', 0)} / 条目 {summary.get('entry_count', 0)}"
        p.text("small", 9.4, x + 10.0, y + 28.0, sub, p.text_muted, 0.85)
        if summary.get("has_records"):
            cleared = summary.get("cleared_entries", 0)
            total = summary.get("entry_count", 0)
            p.text(
                "tech",
                8.4,
                x + w - 10.0 - p.measure("tech", 8.4, f"{cleared}/{total}")[0],
                y + 29.0,
                f"{cleared}/{total}",
                p.text_secondary,
                0.85,
            )
            p.bar(x + 10.0, y + h - 8.0, w - 22.0, 3.0, cleared, total, color=p.accent_color)
        if hovered:
            self._hand(True)
        if clicked:
            self.selected_key = summary.get("key")
            self.worker.set_selected(self.selected_key)
            self.scroll["chapter_board"] = 0.0
            self._hand(True)

    def _draw_chapter_detail(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        chapter: dict[str, Any],
        current_key: str | None,
        _has_current: bool,
    ) -> None:
        p.panel(x, y, w, h, 18.0, alpha=min(0.56, self.glass * 0.88))
        is_current_chapter = chapter.get("key") == current_key
        prefix = chapter.get("prefix") or ""
        kicker = f"{'主线篇章' if chapter.get('kind') == 'mainline' else '活动篇章'}"
        if chapter.get("kind") != "mainline" and prefix:
            kicker += f" · {prefix}"
        p.text("small", 9.5, x + 18.0, y + 13.0, kicker, p.text_secondary, 0.8)
        p.text("bold", 22.0, x + 18.0, y + 30.0, p.fit("bold", 22.0, str(chapter.get("title", "")), w - 140.0), p.text_white)
        if is_current_chapter:
            p.draw.add_rect_filled(ImVec2(x + w - 68.0, y + 18.0), ImVec2(x + w - 20.0, y + 38.0), p.accent_a(0.16), 8.0)
            p.text("small", 9.4, x + w - 61.0, y + 21.0, "当前", p.accent_color, 0.9)
        else:
            bx, by, bw, bh = x + w - 108.0, y + 16.0, 90.0, 28.0
            hovered = self._hovered(bx, by, bw, bh)
            clicked = self._clicked(bx, by, bw, bh)
            p.draw.add_rect_filled(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.10), 8.0)
            p.draw.add_rect(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.24), 8.0, 1.0, 0)
            p.text("small", 10.0, bx + 16.0, by + 6.0, "回到当前", p.text_secondary if not hovered else p.text_white)
            if hovered:
                self._hand(True)
            if clicked:
                self.selected_key = None
                self.worker.set_selected(None)
                self.scroll["chapter_board"] = 0.0
        p.text(
            "small",
            10.5,
            x + 18.0,
            y + 64.0,
            f"节点 {chapter.get('node_count', 0)} / 条目 {chapter.get('entry_count', 0)}  ·  已通关 {chapter.get('cleared_entries', 0)}",
            p.text_secondary,
            0.9,
        )
        # category progress
        cats = chapter.get("categories") or []
        if cats:
            inner_w = w - 36.0
            gap = 12.0
            col_w = (inner_w - (len(cats) - 1) * gap) / len(cats)
            for index, category in enumerate(cats):
                cx = x + 18.0 + index * (col_w + gap)
                label = CATEGORY_LABELS.get(category.get("key", ""), category.get("key", ""))
                total = category.get("total", 0)
                cleared = category.get("cleared", 0)
                p.text("small", 10.0, cx, y + 90.0, label, p.text_secondary, 0.88)
                value = f"{cleared} / {total}" if chapter.get("has_records") else str(total)
                p.text("tech", 8.8, cx + col_w - p.measure("tech", 8.8, value)[0], y + 91.0, value, p.text_white, 0.85)
                p.bar(cx, y + 110.0, col_w, 4.0, cleared if chapter.get("has_records") else 0, total, color=self._painter_bar_color(p, category, chapter))
        sx = x + 16.0
        sy = y + 126.0
        sw = w - 32.0
        sh = h - 142.0
        self._draw_stage_board(
            p,
            "chapter_board",
            sx,
            sy,
            sw,
            sh,
            chapter.get("sections", []),
            chapter.get("kind", "activity"),
            bool(chapter.get("has_records")),
            chapter.get("current"),
            bool(chapter.get("has_records")),
        )

    def _painter_bar_color(self, p: Painter, category: dict[str, Any], chapter: dict[str, Any]) -> int:
        if chapter.get("has_records") and category.get("total") and category.get("cleared", 0) >= category.get("total"):
            return p.text_success
        return p.accent_color

    # ------------------------------------------------------------------ theme page
    def _draw_ai_text_field(
        self,
        p: Painter,
        key: str,
        value: str,
        x: float,
        y: float,
        w: float,
        *,
        password: bool = False,
        placeholder: str = "",
    ) -> str:
        field_h = 38.0
        hovered = self._hovered(x, y, w, field_h)
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + field_h), pack(2, 9, 20, 0.88), 10.0)
        p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + field_h), p.accent_a(0.48 if hovered else 0.26), 10.0, 1.0, 0)
        if not value and placeholder:
            p.text("small", 10.4, x + 11.0, y + 10.0, p.fit("small", 10.4, placeholder, w - 22.0), p.text_muted, 0.95, shadow=False)
        scale = self.dpi_scale
        font_size = 12.4
        line_h = p.measure("regular", font_size, "Ag")[1]
        pad_y = max(0.0, (field_h - line_h) * 0.5)
        imgui.push_font(self.fonts.get("regular"), font_size * scale * p.font_scale)
        imgui.push_item_width((w - 20.0) * scale)
        imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0.0)
        imgui.push_style_var(imgui.StyleVar_.frame_rounding, 10.0 * scale)
        imgui.push_style_var(imgui.StyleVar_.frame_padding, ImVec2(10.0 * scale, pad_y * scale))
        for color in (imgui.Col_.frame_bg, imgui.Col_.frame_bg_hovered, imgui.Col_.frame_bg_active, imgui.Col_.border, imgui.Col_.border_shadow):
            imgui.push_style_color(color, 0)
        imgui.push_style_color(imgui.Col_.text, p.text_primary)
        imgui.push_style_color(imgui.Col_.input_text_cursor, p.accent_color)
        imgui.push_style_color(imgui.Col_.text_selected_bg, p.accent_a(0.35))
        try:
            imgui.set_cursor_pos(ImVec2(x * scale + 10.0 * scale, y * scale + pad_y * scale))
            flags = int(imgui.InputTextFlags_.password) if password else 0
            _changed, edited = imgui.input_text("##maa2-ai-" + key, value, flags)
            return str(edited)
        finally:
            imgui.pop_style_color(8)
            imgui.pop_style_var(3)
            imgui.pop_item_width()
            imgui.pop_font()

    def _draw_ai_provider_card(
        self,
        p: Painter,
        key: str,
        title: str,
        line1: str,
        line2: str,
        x: float,
        y: float,
        w: float,
        selected: bool,
        enabled: bool = True,
    ) -> bool:
        h = 88.0
        hovered = self._hovered(x, y, w, h) if enabled else False
        clicked = self._clicked(x, y, w, h) if enabled else False
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.16 if selected else 0.06 + (0.05 if hovered else 0.0)) if enabled or selected else pack(255, 255, 255, 0.035), 14.0)
        p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.62 if selected else 0.25 + (0.18 if hovered else 0.0)) if enabled or selected else pack(170, 190, 210, 0.18), 14.0, 1.4 if selected else 1.0, 0)
        p.dot(x + 20.0, y + 23.0, 4.0, p.accent_color if selected else p.text_secondary if enabled else p.text_muted)
        title_color = p.text_white if selected else p.text_primary if enabled else p.text_muted
        p.text("bold", 14.2, x + 32.0, y + 12.0, title, title_color)
        p.text("small", 10.2, x + 18.0, y + 38.0, p.fit("small", 10.2, line1, w - 36.0), p.text_secondary if enabled or selected else p.text_muted, 0.92)
        p.text("small", 9.6, x + 18.0, y + 59.0, p.fit("small", 9.6, line2, w - 36.0), p.text_muted, 0.9)
        if selected:
            p.text("tech", 8.2, x + w - 62.0, y + 15.0, "SELECTED", p.accent_color, 0.9)
        if hovered:
            self._hand(True)
        return clicked

    def _draw_ai_settings_page(self, p: Painter) -> None:
        x, y, w, h = 252.0, 148.0, 1008.0, 612.0
        p.panel(x, y, w, h, 18.0, alpha=min(0.62, self.glass * 0.95))
        p.text("tech", 9.4, x + 30.0, y + 20.0, "AI PROVIDER // BRING YOUR OWN MODEL", p.accent_color, 0.9)
        p.text("bold", 20.0, x + 30.0, y + 36.0, "选择你的 AI 后端", p.text_white)
        p.text("small", 10.4, x + 30.0, y + 66.0, "只读进度查询自动执行；Maa-Agent 启动必须由你在「指挥」页逐次批准。不会执行任意命令或写普通文件，DSH 不再是必需组件。", p.text_secondary, 0.92)
        direct_draft = self.ai_draft_provider == PROVIDER_OPENAI_COMPATIBLE
        dsh = self.dsh_snapshot if isinstance(getattr(self, "dsh_snapshot", None), dict) else {}
        dsh_state = str(dsh.get("state") or "not_checked")
        dsh_verifying = bool(dsh.get("verifying"))
        dsh_ready = dsh_state == "ready"
        dsh_probe_clickable = dsh_state in {"bridge_unverified", "bridge_not_ready", "unreachable"} and not dsh_verifying
        dsh_enabled = dsh_ready or dsh_probe_clickable
        if dsh_ready:
            dsh_title = "DSH（可选 · 已验证可用）"
            dsh_line1 = "可复用已有 DSH 登录会话，无需再填 Key；属于旧可选后端"
            dsh_line2 = "仅你点击选择并保存后启用；不会自动切换或授予完全权限"
        elif dsh_verifying:
            dsh_title = "DSH（正在只读验证本地桥…）"
            dsh_line1 = "检测到插件桥，正在本地验证；不会修改 profile 或自动切换"
            dsh_line2 = "验证完成前请继续使用自选直连模型"
        elif dsh_state == "bridge_unverified":
            dsh_title = "DSH（检测到本地桥，点击验证）"
            dsh_line1 = "只确认描述符格式与本机地址，尚未证明会话可用"
            dsh_line2 = "点击进行一次只读探活；验证成功后才可选择"
        elif dsh_state == "bridge_not_ready":
            dsh_title = "DSH（桥可达，会话尚未就绪）"
            dsh_line1 = str(dsh.get("label") or "DSH 专用会话尚未初始化完成")
            dsh_line2 = "点击可重试；不影响自选直连，不会自动授予权限"
        elif dsh_state == "unreachable":
            dsh_title = "DSH（当前不可用，点击重试）"
            dsh_line1 = str(dsh.get("label") or "本地桥当前无法连接")
            dsh_line2 = "不会自动启动 DSH；继续使用自选直连模型即可"
        elif dsh_state == "invalid_bridge":
            dsh_title = "DSH（桥描述无效，不可选）"
            dsh_line1 = "描述符不可读、格式无效或不是本机回环地址"
            dsh_line2 = "不会显示或使用其中令牌；不影响自选直连"
        elif dsh_state == "installed_no_bridge":
            dsh_title = "DSH（已安装，未检测到可用桥）"
            dsh_line1 = "发现 DSH 安装痕迹，但没有本仓库插件写的桥描述符"
            dsh_line2 = "Frostline 不自动注册插件或修改 profile；可选旧后端保持不可用"
        else:
            dsh_title = "DSH（未检测到）"
            dsh_line1 = "未发现 DSH 安装或插件桥；不是使用 Frostline 的前提"
            dsh_line2 = "请直接使用自选 OpenAI 兼容/本地模型，无需安装 DSH"
        if self._draw_ai_provider_card(p, "provider_openai", "OpenAI 兼容 API / 本地模型", "DeepSeek API、OpenAI、OpenRouter、Ollama、LM Studio、vLLM 等", "用户提供 Base URL、模型名和 API Key；本地回环服务可免 Key", x + 24.0, y + 94.0, 464.0, direct_draft):
            self.ai_draft_provider = PROVIDER_OPENAI_COMPATIBLE
            self._dsh_verify_requested = False
            self.ai_status = "已选择 OpenAI 兼容草稿；点击下方“保存 AI 配置”后生效。"
            self.ai_status_kind = "info"
        if self._draw_ai_provider_card(p, "provider_dsh", dsh_title, dsh_line1, dsh_line2, x + 520.0, y + 94.0, 464.0, not direct_draft, enabled=dsh_enabled):
            if dsh_ready:
                self.ai_draft_provider = PROVIDER_DSH
                self.ai_status = "已选择已验证可用的 DSH 可选草稿；还需点击「保存 DSH 选择」才会写入生效。"
                self.ai_status_kind = "info"
            else:
                self._request_dsh_for_use()

        active_provider = str(self.ai_config.get("provider") or PROVIDER_OPENAI_COMPATIBLE)
        active_label = "OpenAI 兼容（直接连接）" if active_provider == PROVIDER_OPENAI_COMPATIBLE else "DSH（可选后端）"
        p.text("small", 10.0, x + 30.0, y + 198.0, f"当前生效：{active_label}" + (f" · {self.ai_config.get('model', '')}" if active_provider == PROVIDER_OPENAI_COMPATIBLE and self.ai_config.get("model") else ""), p.text_secondary, 0.9)
        save_clicked = False
        test_clicked = False
        if direct_draft:
            self.ai_draft_base_url = self._draw_ai_text_field(p, "base_url", self.ai_draft_base_url, x + 32.0, y + 244.0, 944.0, placeholder="https://api.deepseek.com/v1 或 http://127.0.0.1:11434/v1")
            self.ai_draft_model = self._draw_ai_text_field(p, "model", self.ai_draft_model, x + 32.0, y + 310.0, 944.0, placeholder="例如 deepseek-chat、gpt-4.1-mini、llama3.2（以服务商实际模型名为准）")
            self.ai_api_key_input = self._draw_ai_text_field(p, "api_key", self.ai_api_key_input, x + 32.0, y + 376.0, 944.0, password=True, placeholder="输入 API Key；仅保存到 Windows 凭据管理器，配置文件不保存明文")
            save_clicked = self._draw_setup_button(p, "save_ai_direct", "保存 AI 配置", x + 32.0, y + 430.0, 170.0, 36.0)
            test_clicked = self._draw_setup_button(p, "test_ai_direct", "测试连接", x + 210.0, y + 430.0, 130.0, 36.0)
            discovering_local = str(self.local_model_snapshot.get("status") or "idle") == "searching"
            discover_clicked = self._draw_setup_button(p, "discover_local_models", "正在发现…" if discovering_local else "发现本机模型", x + 348.0, y + 430.0, 160.0, 36.0, enabled=not discovering_local)
            clear_clicked = False
            credential_target = str(self.ai_config.get("credential_target") or "")
            clear_armed = bool(self.ai_key_present and self.ai_key_clear_confirmation.is_pending("ai_key", credential_target, self.now))
            if self.ai_key_present:
                clear_label = "再次点击确认清除" if clear_armed else f"清除 Key · {credential_target[:8]}…"
                clear_clicked = self._draw_setup_button(p, "clear_ai_key", clear_label, x + 516.0, y + 430.0, 184.0, 36.0)
                p.text("small", 9.2, x + 710.0, y + 442.0, p.fit("small", 9.2, "远程须 HTTPS；http 仅回环；留空沿用", w - 734.0), p.text_muted, 0.9)
            else:
                p.text("small", 9.2, x + 516.0, y + 442.0, p.fit("small", 9.2, "远程必须 HTTPS；http 仅回环。留空 Key 沿用已存凭据。", w - 540.0), p.text_muted, 0.9)
            hint = "模型建议：支持 tools/function calling 的模型才能查询进度或请求受控启动；明确拒绝工具时自动降级为无工具纯聊天。"
            p.text("small", 9.2, x + 32.0, y + 472.0, p.fit("small", 9.2, hint, w - 64.0), pack(*WARN), 0.92)
        else:
            save_clicked = False
            test_clicked = False
            discover_clicked = False
            dsh_title_text = "DSH 已验证，可选择旧可选后端" if dsh_ready else "正在验证 DSH 本地桥…" if dsh_verifying else "DSH 当前未通过验证，不能保存为后端"
            p.text("bold", 15.0, x + 32.0, y + 242.0, dsh_title_text, p.text_white if dsh_ready else pack(*WARN))
            if dsh_ready:
                dsh_body = "只读验证成功。选择并保存后，「指挥」页才会连接 DSH 专用会话。复用 DSH 登录不等于授权游戏控制：只有你另行点击“允许完全权限”后，旧 Agent 才能访问本机命令、ADB 与模拟器。"
            else:
                dsh_body = f"{dsh.get('label', 'DSH 不可用')}。{dsh.get('detail', '')}\n\nFrostline 不会自动安装 DSH、注册插件、修改 profile 或复制登录凭据。请继续使用自选直连模型；如你已运行 DSH，可点击上方 DSH 卡片重试只读验证。"
            p.wrapped_text("regular", 10.8, x + 32.0, y + 274.0, dsh_body, p.text_secondary, 0.94, wrap_width=w - 64.0, shadow=False)
            save_clicked = self._draw_setup_button(p, "save_ai_dsh", "保存 DSH 选择" if dsh_ready else "DSH 未验证，不能保存", x + 32.0, y + 430.0, 206.0, 36.0, enabled=dsh_ready)
        if save_clicked:
            self._save_ai_draft()
        if test_clicked:
            self.ai_worker.test_connection()
            self.ai_status = "已发起连接测试；将请求 Base URL 下的 /models，不会发送聊天消息。"
            self.ai_status_kind = "info"
        if direct_draft and discover_clicked:
            self._start_local_model_discovery()
        if direct_draft and clear_clicked:
            if clear_armed:
                self._clear_ai_saved_key()
            else:
                self.ai_key_clear_confirmation.request("ai_key", credential_target, self.now)
                self.ai_status = (
                    "请再次点击「确认清除」以删除当前生效地址在 Windows 凭据管理器中保存的 API Key；"
                    "10 秒内有效。路由配置不会自动删除，Key 内容不会显示。"
                )
                self.ai_status_kind = "info"
        elif save_clicked or test_clicked or discover_clicked or not direct_draft:
            self.ai_key_clear_confirmation.cancel()

        status_y = y + 488.0
        if self.ai_status:
            color = pack(*SUCCESS) if self.ai_status_kind == "ok" else pack(*ERROR) if self.ai_status_kind == "error" else p.text_secondary
            p.wrapped_text("regular", 10.2, x + 32.0, status_y, self.ai_status, color, 0.95, wrap_width=w - 64.0)
            _, status_h = p.measure_wrapped("regular", 10.2, self.ai_status, w - 64.0)
            status_y += max(20.0, status_h + 7.0)
        if direct_draft:
            test_status = str(self.ai_snapshot.get("test_status") or "idle")
            test_message = str(self.ai_snapshot.get("test_message") or "")
            if test_message and test_status in ("ok", "error", "testing"):
                color = pack(*SUCCESS) if test_status == "ok" else pack(*ERROR) if test_status == "error" else p.text_secondary
                p.wrapped_text("regular", 10.2, x + 32.0, status_y, "连接测试：" + test_message, color, 0.95, wrap_width=w - 64.0)
        p.line(x + 30.0, y + h - 78.0, x + w - 30.0, y + h - 78.0, pack(160, 205, 238, 0.12), 1.0)
        p.text("small", 9.8, x + 32.0, y + h - 62.0, "工具边界：只读查询自动执行；Maa-Agent 启动须逐次人工批准并可独立停止；没有任意命令或普通文件写入工具。消息、工具结果与进度会发送至你选择的服务。", p.text_muted, 0.92)
        p.text("small", 9.8, x + 32.0, y + h - 36.0, "API Key 由 Windows 凭据管理器保护，不写入 ai_config.json、日志或快照；重新安装前请在系统中自行撤销旧 Key。", p.text_muted, 0.92)

    def _draw_health_page(self, p: Painter) -> None:
        x, y, w, h = 252.0, 148.0, 1008.0, 612.0
        p.panel(x, y, w, h, 18.0, alpha=min(0.62, self.glass * 0.95))
        p.text("tech", 9.4, x + 30.0, y + 18.0, "ENVIRONMENT // OFFLINE READ-ONLY HEALTH", p.accent_color, 0.9)
        report = build_health_report(
            snapshot=self.snapshot,
            ai_snapshot=self.ai_snapshot,
            ai_config=self.ai_config,
            ai_key_present=bool(getattr(self, "ai_key_present", False)),
            worker_error=self.worker_error,
            credential_error=getattr(self, "ai_key_check_error", "") or None,
            dsh_status=public_dsh_snapshot(getattr(self, "dsh_snapshot", None)),
        )
        overall_color = pack(*SUCCESS) if report["overall"] == "app_ready" else pack(*ERROR) if report["overall"] == "needs_attention" else pack(*WARN)
        p.text("bold", 19.0, x + 30.0, y + 35.0, "环境健康与能力边界", p.text_white)
        badge_w = p.measure("small", 9.8, report["label"])[0] + 26.0
        badge_x = x + w - 30.0 - badge_w
        p.draw.add_rect_filled(ImVec2(badge_x, y + 33.0), ImVec2(badge_x + badge_w, y + 56.0), with_alpha(overall_color, 0.12), 9.0)
        p.draw.add_rect(ImVec2(badge_x, y + 33.0), ImVec2(badge_x + badge_w, y + 56.0), with_alpha(overall_color, 0.42), 9.0, 1.0, 0)
        p.text("small", 9.8, badge_x + 13.0, y + 38.0, report["label"], overall_color, 0.96)
        p.text("small", 10.3, x + 30.0, y + 67.0, p.fit("small", 10.3, report["detail"], w - 60.0), p.text_secondary, 0.94)

        palette = {
            "ok": pack(*SUCCESS),
            "demo": pack(*WARN),
            "warning": pack(*WARN),
            "error": pack(*ERROR),
            "info": p.accent_color,
            "unverified": p.text_muted,
        }
        gap_x = 14.0
        gap_y = 6.0
        card_w = (w - 48.0 - gap_x) * 0.5
        card_h = 104.0
        top = y + 96.0
        for index, item in enumerate(report["items"][:8]):
            cx = x + 24.0 + (index % 2) * (card_w + gap_x)
            cy = top + (index // 2) * (card_h + gap_y)
            color = palette.get(item["status"], p.accent_color)
            p.draw.add_rect_filled(ImVec2(cx, cy), ImVec2(cx + card_w, cy + card_h), with_alpha(color, 0.065), 12.0)
            p.draw.add_rect(ImVec2(cx, cy), ImVec2(cx + card_w, cy + card_h), with_alpha(color, 0.34), 12.0, 1.0, 0)
            p.draw.add_circle_filled(ImVec2(cx + 17.0, cy + 19.0), 3.4, color)
            p.text("bold", 12.0, cx + 28.0, cy + 9.0, item["title"], p.text_white)
            status_w = p.measure("small", 9.1, item["badge"])[0]
            p.text("small", 9.1, cx + card_w - 14.0 - status_w, cy + 11.0, item["badge"], color, 0.98)
            p.wrapped_text("regular", 9.7, cx + 14.0, cy + 32.0, item["summary"], p.text_secondary, 0.95, wrap_width=card_w - 28.0, shadow=False)
            p.text("small", 9.0, cx + 14.0, cy + card_h - 21.0, p.fit("small", 9.0, item["action"], card_w - 28.0), color, 0.92)

        p.line(x + 28.0, y + h - 77.0, x + w - 28.0, y + h - 77.0, pack(160, 205, 238, 0.13), 1.0)
        p.text("small", 9.6, x + 30.0, y + h - 64.0, "本页只读取应用已加载的脱敏状态：不启动游戏/模拟器，不读取 Key 明文，不调用 doctor 或 ADB，不发送网络请求。", p.text_muted, 0.94)
        p.text("small", 9.6, x + 30.0, y + h - 38.0, "需要修改时：AI 与 Key 在「AI 设置」，本机进度数据在「数据」；外部 MAA/ADB 与真实模型效果仍须经授权后实际验收。", p.text_muted, 0.94)

    def _draw_theme_page(self, p: Painter) -> None:
        gx, gy, gw, gh = 252.0, 148.0, 650.0, 330.0
        p.panel(gx, gy, gw, gh, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, gx + 18.0, gy + 14.0, "背景主题", p.text_white)
        p.text(
            "small",
            10.0,
            gx + 18.0,
            gy + 37.0,
            p.fit("small", 10.0, "本地素材 · 把图片放进 assets/backgrounds", gw - 200.0),
            p.text_secondary,
            0.85,
        )
        # folder button in the header
        bx, by, bw, bh = gx + gw - 166.0, gy + 10.0, 148.0, 28.0
        hovered = self._hovered(bx, by, bw, bh)
        clicked = self._clicked(bx, by, bw, bh)
        p.draw.add_rect_filled(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.10 if not hovered else 0.18), 9.0)
        p.draw.add_rect(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.25), 9.0, 1.0, 0)
        p.icon_folder(bx + 11.0, by + 9.0, 13.0, p.accent_color, 1.2)
        p.text("small", 10.0, bx + 31.0, by + 5.0, "背景文件夹", p.text_white if hovered else p.text_secondary)
        if hovered:
            self._hand(True)
        if clicked:
            self._open_folder(ASSETS / "backgrounds")

        # scrollable theme gallery
        sx, sy, sw, sh = gx + 14.0, gy + 56.0, gw - 28.0, gh - 68.0
        gap = 12.0
        usable_w = sw - 8.0
        card_w = (usable_w - gap) / 2.0
        rows = max(1, (len(self.themes) + 1) // 2)
        card_h = max(166.0, sh - 6.0) if rows == 1 else 166.0
        content_h = rows * card_h + max(0, rows - 1) * gap + 6.0
        scroll = self._scroll_by("theme_gallery", sx, sy, sw, sh, content_h)
        old_input_clip = self.input_clip
        self.input_clip = (sx, sy, sw, sh)
        p.clip_push(sx, sy, sw, sh)
        try:
            for index, theme in enumerate(self.themes):
                col = index % 2
                row = index // 2
                cx = sx + col * (card_w + gap)
                cy = sy + row * (card_h + gap) - scroll
                if cy + card_h < sy - 2.0 or cy > sy + sh + 2.0:
                    continue
                self._draw_theme_card(p, cx, cy, card_w, card_h, theme)
        finally:
            p.clip_pop()
            self.input_clip = old_input_clip
        self._scrollbar(p, sx, sy, sw, sh, content_h, scroll)

        # accent + sliders
        ax, ay, aw, ah = 918.0, 148.0, 342.0, 330.0
        p.panel(ax, ay, aw, ah, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, ax + 18.0, ay + 14.0, "强调色", p.text_white)
        p.text("small", 10.0, ax + 18.0, ay + 37.0, "选择界面高光与进度条的颜色", p.text_secondary, 0.85)
        self._draw_accent_swatches(p, ax + 18.0, ay + 60.0, aw - 36.0)
        self._draw_slider(
            p,
            "dim",
            ax + 18.0,
            ay + 150.0,
            aw - 36.0,
            "背景压暗程度",
            float(self.settings["dim"]),
            0.0,
            0.75,
            fmt=lambda v: f"{int(round(v * 100))}%",
        )
        self._draw_slider(
            p,
            "glass",
            ax + 18.0,
            ay + 214.0,
            aw - 36.0,
            "面板不透明度",
            float(self.settings["glass"]),
            0.12,
            0.78,
            fmt=lambda v: f"{int(round(v * 100))}%",
        )
        p.text(
            "small",
            10.0,
            ax + 18.0,
            ay + 280.0,
            p.fit("small", 10.0, "数值越高，背景越暗、面板越实，文字越清楚。", aw - 36.0),
            p.text_secondary,
            0.9,
        )

        # effects panel
        ex, ey, ew, eh = 252.0, 494.0, 1008.0, 266.0
        p.panel(ex, ey, ew, eh, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, ex + 18.0, ey + 14.0, "动效与窗口", p.text_white)
        p.text("small", 10.0, ex + 18.0, ey + 37.0, "调整字号、粒子、辉光和窗口行为", p.text_secondary, 0.85)
        toggle_x = ex + 18.0
        toggle_y = ey + 60.0
        self._draw_toggle(p, "particles", toggle_x, toggle_y, "飘雪粒子", bool(self.settings["particles"]), "在背景上保留缓慢飘落的冰晶")
        self._draw_toggle(p, "glow", toggle_x, toggle_y + 46.0, "面板辉光", bool(self.settings["glow"]), "当前目标与选中卡片带有柔和光晕")
        self._draw_toggle(p, "smooth", toggle_x, toggle_y + 92.0, "平滑动画", bool(self.settings["smooth"]), "关闭后状态切换立即完成")
        self._draw_toggle(p, "always_on_top", toggle_x, toggle_y + 138.0, "窗口置顶", bool(self.settings["always_on_top"]), "让这个窗口保持在其他窗口上方", on_change=self._set_topmost_setting)
        self._draw_slider(
            p,
            "particle_density",
            ex + 510.0,
            ey + 58.0,
            ew - 528.0,
            "粒子密度",
            float(self.settings["particle_density"]),
            0.0,
            1.0,
            fmt=lambda v: f"{int(round(v * 100))}%",
        )
        self._draw_slider(
            p,
            "effects",
            ex + 510.0,
            ey + 122.0,
            ew - 528.0,
            "动效强度",
            float(self.settings["effects"]),
            0.0,
            1.0,
            fmt=lambda v: f"{int(round(v * 100))}%",
        )
        self._draw_slider(
            p,
            "font_scale",
            ex + 510.0,
            ey + 182.0,
            ew - 528.0,
            "界面字号",
            float(self.settings["font_scale"]),
            0.85,
            1.30,
            fmt=lambda v: f"{int(round(v * 100))}%",
        )
        p.text("small", 9.2, ex + 510.0, ey + 236.0, "立即生效并自动保存", p.text_muted, 0.85)

    def _draw_theme_card(self, p: Painter, x: float, y: float, w: float, h: float, theme: dict[str, Any]) -> None:
        hovered = self._hovered(x, y, w, h)
        clicked = self._clicked(x, y, w, h)
        selected = theme["id"] == self.settings["theme"]
        if selected and self.settings["glow"]:
            p.draw.add_rect_filled(ImVec2(x - 4.0, y - 4.0), ImVec2(x + w + 4.0, y + h + 4.0), p.accent_a(0.05), 16.0)
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(7, 18, 33, 0.42 + (0.08 if hovered else 0.0)), 13.0)
        p.draw.add_rect(
            ImVec2(x, y),
            ImVec2(x + w, y + h),
            p.accent_a(0.55) if selected else p.accent_a(0.20) if hovered else pack(168, 210, 242, 0.12),
            13.0,
            1.0 if not selected else 1.5,
            0,
        )
        image = self._theme_image(theme["id"], preview=True)
        image_x, image_y, image_w, image_h = x + 8.0, y + 8.0, w - 16.0, h - 48.0
        draw = p.draw
        if image is not None:
            texture_id, image_w_px, image_h_px = image
            if image_w_px > 0 and image_h_px > 0:
                u0, v0, u1, v1 = cover_uv(image_w_px, image_h_px, image_w, image_h)
                draw.add_image_rounded(
                    imgui.ImTextureRef(texture_id),
                    ImVec2(image_x, image_y),
                    ImVec2(image_x + image_w, image_y + image_h),
                    ImVec2(u0, v0),
                    ImVec2(u1, v1),
                    pack(255, 255, 255, 0.95),
                    9.0,
                    0,
                )
        else:
            draw.add_rect_filled(ImVec2(image_x, image_y), ImVec2(image_x + image_w, image_y + image_h), pack(12, 30, 55, 0.7), 9.0)
        # bottom label strip
        p.text("bold", 13.0, x + 12.0, y + h - 37.0, str(theme.get("title", theme["id"])), p.text_white)
        p.text("tech", 8.5, x + 12.0, y + h - 19.0, str(theme.get("subtitle", "")), p.accent_color, 0.85)
        if selected:
            p.draw.add_rect_filled(ImVec2(x + w - 32.0, y + h - 39.0), ImVec2(x + w - 11.0, y + h - 18.0), p.accent_a(0.22), 10.5)
            p.icon_check(x + w - 21.5, y + h - 28.5, 11.0, p.accent_color, 1.2)
        if hovered:
            self._hand(True)
        if clicked:
            self._set_theme(theme["id"])
            self._hand(True)

    def _draw_accent_swatches(self, p: Painter, x: float, y: float, width: float) -> None:
        gap = 10.0
        item_w = (width - 3.0 * gap) / 4.0
        for index, accent in enumerate(ACCENTS):
            cx = x + index * (item_w + gap)
            selected = accent["id"] == self.settings["accent"]
            hovered = self._hovered(cx, y, item_w, 62.0)
            clicked = self._clicked(cx, y, item_w, 62.0)
            if selected:
                p.draw.add_circle(ImVec2(cx + item_w * 0.5, y + 18.0), 18.0, p.accent_a(0.30), 24, 1.3)
            color = pack(*accent["rgb"])
            p.draw.add_circle_filled(ImVec2(cx + item_w * 0.5, y + 18.0), 12.0, color)
            if hovered:
                p.draw.add_circle(ImVec2(cx + item_w * 0.5, y + 18.0), 15.0, with_alpha(color, 0.5), 24, 1.0)
            p.text("small", 9.8, cx + item_w * 0.5 - p.measure("small", 9.8, accent["title"])[0] * 0.5, y + 36.0, accent["title"], p.text_white if selected else p.text_secondary, 0.9)
            p.text("tech", 8.2, cx + item_w * 0.5 - p.measure("tech", 8.2, accent["subtitle"])[0] * 0.5, y + 50.0, accent["subtitle"], p.text_muted, 0.8)
            if hovered:
                self._hand(True)
            if clicked:
                self._set_accent(accent["id"])
                self._hand(True)

    def _draw_toggle(
        self,
        p: Painter,
        key: str,
        x: float,
        y: float,
        label: str,
        value: bool,
        description: str,
        on_change: Any | None = None,
    ) -> None:
        width = 242.0
        height = 42.0
        hovered = self._hovered(x, y, width, height)
        clicked = self._clicked(x, y, width, height)
        if clicked:
            new_value = not value
            self.settings[key] = new_value
            self.settings_dirty = True
            if on_change is not None:
                on_change(new_value)
        target = 1.0 if value else 0.0
        animation = self.toggle_anim.get(key, target)
        if clicked:
            animation = self.toggle_anim.get(key, target)
        # switch track
        switch_w, switch_h = 38.0, 20.0
        sx = x + width - switch_w - 6.0
        sy = y + 3.0
        track = mix(p.accent, (150, 180, 210), 0.72) if not value else p.accent
        p.draw.add_rect_filled(ImVec2(sx, sy), ImVec2(sx + switch_w, sy + switch_h), with_alpha(pack(*track), 0.34 if not value else 0.75), 10.0)
        knob_x = sx + 10.0 + animation * (switch_w - 20.0)
        p.draw.add_circle_filled(ImVec2(knob_x, sy + switch_h * 0.5), 7.0, p.text_white if value else p.text_secondary)
        p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + width, y + height), pack(255, 255, 255, 0.035 if not hovered else 0.07), 10.0)
        p.text("bold", 12.0, x + 12.0, y + 1.0, label, p.text_white if hovered else p.text_primary, 0.95)
        p.text("small", 9.2, x + 12.0, y + 21.0, description, p.text_muted, 0.82)
        if hovered:
            self._hand(True)

    def _draw_slider(
        self,
        p: Painter,
        key: str,
        x: float,
        y: float,
        width: float,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        fmt: Any,
    ) -> None:
        hovered = self._hovered(x, y, width, 50.0)
        active = self.active_slider == key
        if active:
            if not self.down:
                self.active_slider = None
                self.settings_dirty = True
            else:
                ratio = clamp01((self.mx - x) / max(1.0, width))
                value = minimum + (maximum - minimum) * ratio
                self.settings[key] = value
                self.settings_dirty = True
        elif self._clicked(x, y, width, 50.0):
            self.active_slider = key
            ratio = clamp01((self.mx - x) / max(1.0, width))
            value = minimum + (maximum - minimum) * ratio
            self.settings[key] = value
            self.settings_dirty = True
        ratio = clamp01((value - minimum) / max(1e-6, maximum - minimum))
        p.text("small", 10.5, x, y, label, p.text_secondary, 0.9)
        value_text = fmt(value)
        p.text("tech", 9.2, x + width - p.measure("tech", 9.2, value_text)[0], y + 1.0, value_text, p.text_secondary, 0.85)
        track_y = y + 27.0
        track_h = 4.0
        p.draw.add_rect_filled(ImVec2(x, track_y), ImVec2(x + width, track_y + track_h), pack(180, 210, 240, 0.14), 2.0)
        p.draw.add_rect_filled(ImVec2(x, track_y), ImVec2(x + max(track_h, width * ratio), track_y + track_h), p.accent_a(0.9), 2.0)
        handle_x = x + width * ratio
        p.draw.add_circle_filled(ImVec2(handle_x, track_y + 2.0), 6.0, p.text_white)
        p.draw.add_circle(ImVec2(handle_x, track_y + 2.0), 8.0, p.accent_a(0.5 if (hovered or active) else 0.25), 20, 1.1)
        if hovered or active:
            self._hand(True)

    def _open_folder(self, path: Path) -> None:
        if not path.exists():
            return
        try:
            if IS_WINDOWS:
                os.startfile(str(path))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception:
            pass

    def _pick_setup_value(self, kind: str) -> None:
        try:
            if kind == "stage":
                initial = str(Path(self.setup_stage).parent) if self.setup_stage else str(ROOT)
                picked = pick_json_file("选择本地关卡表 stage_table.json（只读，由你提供）", initial, self.hwnd)
                if picked:
                    self.setup_stage = picked
                    self.setup_status = "已选择关卡表，请继续选择运行目录并保存。"
                    self.setup_status_kind = "info"
            elif kind == "runtime":
                picked = pick_folder("选择 MAA 运行目录（其下应有 runs 文件夹）", self.setup_runtime or None, self.hwnd)
                if picked:
                    self.setup_runtime = picked
                    self.setup_status = "已选择运行目录，请保存并重新读取。"
                    self.setup_status_kind = "info"
            elif kind == "manual":
                picked = pick_json_file("选择手动补录 JSON（可选）", str(Path(self.setup_manual).parent) if self.setup_manual else str(ROOT), self.hwnd)
                if picked:
                    self.setup_manual = picked
                    self.setup_status = "已选择手动补录文件，请保存并重新读取。"
                    self.setup_status_kind = "info"
        except Exception as error:  # dialog/OS failure stays inside the app
            self.setup_status = f"打开选择窗口失败：{error}"
            self.setup_status_kind = "error"

    def _save_setup_and_reload(self) -> None:
        try:
            save_selection(CONFIG_PATH, self.setup_stage, self.setup_runtime, self.setup_manual or None)
        except (OSError, ValueError) as error:
            self.setup_status = f"保存配置失败：{error}"
            self.setup_status_kind = "error"
            return
        try:
            old_worker = self.worker
            old_worker.stop()
            old_worker.join(timeout=1.0)
            loaded_config = load_config(ROOT)
            self.config = {**default_data_paths(ROOT), **{key: value for key, value in loaded_config.items() if value not in (None, "")}}
            self.runtime_dir = Path(self.config["runtime_dir"])
            self.job_library = JobLibrary(self.runtime_dir)
            self.selected_key = None
            self.snapshot = None
            self.worker_error = None
            self.fade_start = None
            self.start_time = self.now
            self.setup_status = "配置已保存；正在后台验证并读取真实进度，有效时会自动替换演示，无需重启。"
            self.setup_status_kind = "info"
            self.worker = DataWorker(ROOT, interval=float(self.settings["refresh_interval"]))
            self.worker.set_auto_refresh(bool(self.settings["auto_refresh"]))
            self.worker.start()
        except Exception as error:
            self.setup_status = f"配置已保存，但重新读取失败：{error}"
            self.setup_status_kind = "error"

    def _draw_setup_button(self, p: Painter, key: str, label: str, x: float, y: float, w: float, h: float, enabled: bool = True) -> bool:
        hovered = self._hovered(x, y, w, h) if enabled else False
        clicked = self._clicked(x, y, w, h) if enabled else False
        if enabled:
            p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.22 if hovered else 0.12), 9.0)
            p.draw.add_rect(ImVec2(x, y), ImVec2(x + w, y + h), p.accent_a(0.62 if hovered else 0.34), 9.0, 1.0, 0)
            if hovered:
                self._hand(True)
        else:
            p.draw.add_rect_filled(ImVec2(x, y), ImVec2(x + w, y + h), pack(255, 255, 255, 0.035), 9.0)
        label_w = p.measure("small", 10.2, label)[0]
        p.text("small", 10.2, x + (w - label_w) * 0.5, y + (h - 17.0) * 0.5, label, p.text_white if enabled else p.text_muted, 0.96)
        return clicked

    def _is_demo_snapshot(self) -> bool:
        return bool(self.snapshot is not None and self.snapshot.get("source_mode") == "demo")

    def _draw_data_unavailable(self, p: Painter) -> None:
        """First-run guidance; in demo mode this is also the optional real-data setup page."""
        demo = self._is_demo_snapshot()
        x, y, w, h = 252.0, 148.0, 1008.0, 612.0
        p.panel(x, y, w, h, 18.0, alpha=min(0.62, self.glass * 0.95))
        p.draw.add_rect_filled(ImVec2(x + 28.0, y + 32.0), ImVec2(x + 33.0, y + 58.0), p.accent_a(0.9), 2.0)
        heading = "原创演示已就绪 · 可随时接入真实数据" if demo else "界面已启动，等待本地进度数据"
        p.text("bold", 21.0, x + 48.0, y + 28.0, heading, p.text_white)
        description = (
            "当前全部篇章、名称、时间、星级与通关数均为原创虚构示例，不是你的游戏记录。安装即用的演示不需要联网或游戏数据；检测到真实本地数据后会自动切换。"
            if demo
            else "原创夜航主题和界面可用；目前没有读到关卡表。配好本地数据后会自动显示进度，无需联网。"
        )
        p.text("small", 11.0, x + 48.0, y + 68.0, description, p.text_secondary, 0.95)
        p.line(x + 32.0, y + 104.0, x + w - 32.0, y + 104.0, pack(170, 210, 245, 0.14), 1.0)

        if demo:
            reason = self.snapshot.get("real_problem") or "未自动发现真实关卡表和运行目录；继续显示演示，并在每次刷新时重试。"
        else:
            reason = self.worker_error or "正在读取本地数据…"
        label = "WHY THE ORIGINAL DEMO IS SHOWN" if demo else "DIAGNOSTIC"
        p.text("tech", 9.4, x + 36.0, y + 128.0, label, pack(*WARN), 0.9)
        p.wrapped_text("regular", 10.8, x + 36.0, y + 148.0, reason, p.text_primary, 0.95, wrap_width=w - 76.0)

        p.text("tech", 9.4, x + 36.0, y + 222.0, "IN-APP LOCAL DATA SETUP · USER-SUPPLIED, READ ONLY", p.accent_color, 0.95)
        button_y = y + 248.0
        pick_stage = self._draw_setup_button(p, "pick_stage", "选择关卡表…", x + 38.0, button_y, 196.0, 34.0)
        pick_runtime = self._draw_setup_button(p, "pick_runtime", "选择运行目录…", x + 246.0, button_y, 196.0, 34.0)
        pick_manual = self._draw_setup_button(p, "pick_manual", "手动补录（可选）…", x + 454.0, button_y, 216.0, 34.0)
        can_save = bool(self.setup_stage.strip() and self.setup_runtime.strip())
        save_clicked = self._draw_setup_button(p, "save_setup", "保存并重新读取", x + 682.0, button_y, 230.0, 34.0, can_save)
        if pick_stage:
            self._pick_setup_value("stage")
        elif pick_runtime:
            self._pick_setup_value("runtime")
        elif pick_manual:
            self._pick_setup_value("manual")
        elif save_clicked:
            self._save_setup_and_reload()

        rows_y = button_y + 48.0
        for label, value in (
            ("关卡表（必需）", self.setup_stage),
            ("MAA 运行目录（必需）", self.setup_runtime),
            ("手动补录文件（可选）", self.setup_manual),
        ):
            p.text("small", 10.0, x + 38.0, rows_y, label, p.text_muted, 0.92)
            p.text("small", 10.0, x + 184.0, rows_y, p.fit("small", 10.0, value or "尚未选择", w - 228.0), p.text_secondary if value else p.text_muted, 0.94)
            rows_y += 24.0

        if self.setup_status:
            color = pack(*SUCCESS) if self.setup_status_kind == "ok" else pack(*ERROR) if self.setup_status_kind == "error" else p.text_secondary
            p.wrapped_text("regular", 10.4, x + 38.0, y + 356.0, self.setup_status, color, 0.95, wrap_width=w - 80.0)
        p.wrapped_text(
            "regular", 10.0, x + 38.0, y + 408.0,
            "点击选择只会填入待保存路径；按「保存并重新读取」才会写入本安装目录的 config.json。之后会自动刷新，无需重启。也可以手工配置 config.json 或 MAA2_HOME（见 README）。公开安装包不附带游戏关卡表、官方美术或 Wiki 活动标题表，请只接入你有权使用的数据。",
            p.text_secondary, 0.92, wrap_width=w - 80.0,
        )

        p.line(x + 32.0, y + h - 92.0, x + w - 32.0, y + h - 92.0, pack(170, 210, 245, 0.12), 1.0)
        p.text("small", 10.4, x + 38.0, y + h - 70.0, "当前界面不会修改你的游戏数据；配置无效时它仍在后台自动重试。", p.text_muted, 0.95)
        p.text("small", 10.4, x + 38.0, y + h - 44.0, "左侧「主题」页现在就可以试用原创夜航和界面设置；「指挥」页需要另行配置 DSH 才能发送游戏指令。", p.text_muted, 0.95)

    # ------------------------------------------------------------------ data page
    def _draw_data_page(self, p: Painter) -> None:
        if self._is_demo_snapshot():
            self._draw_data_unavailable(p)
            return
        sources = self.snapshot.get("chapter", {}).get("sources", {})
        overview = self.snapshot.get("overview", {})
        meta = overview.get("overview", {})
        guard_warnings = self.snapshot.get("guard_warnings") or []
        warnings = list(guard_warnings) + (self.snapshot.get("chapter", {}).get("warnings") or []) + (
            overview.get("warnings") or []
        )
        lx, ly, lw, lh = 252.0, 148.0, 486.0, 292.0
        p.panel(lx, ly, lw, lh, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, lx + 18.0, ly + 14.0, "数据源", p.text_white)
        p.text("small", 10.0, lx + 18.0, ly + 37.0, "全部来自本机文件，只读访问", p.text_secondary, 0.85)
        rows = [
            ("关卡表", str(self.config.get("stage_table_path", ""))),
            ("运行记录", str(Path(self.config.get("runtime_dir", "")) / "runs")),
            ("手动补录", str(self.config.get("manual_state_path", ""))),
        ]
        row_y = ly + 68.0
        for label, value in rows:
            p.text("small", 9.6, lx + 18.0, row_y, label, p.text_muted, 0.85)
            p.text("small", 9.8, lx + 78.0, row_y - 1.0, p.fit("small", 9.8, value, lw - 96.0), p.text_secondary, 0.9)
            row_y += 42.0
        p.line(lx + 18.0, row_y - 4.0, lx + lw - 18.0, row_y - 4.0, pack(180, 215, 245, 0.12), 1.0)
        p.text("small", 9.6, lx + 18.0, row_y + 10.0, "运行记录数", p.text_muted, 0.85)
        p.text("bold", 18.0, lx + 120.0, row_y + 5.0, str(meta.get("run_count", 0)), p.text_white)
        p.text("small", 9.6, lx + 270.0, row_y + 10.0, "最近更新", p.text_muted, 0.85)
        p.text("tech", 9.6, lx + 350.0, row_y + 10.0, format_time(self.snapshot.get("loaded_at"), True), p.text_secondary, 0.9)
        if warnings:
            warning_text = "；".join(
                str(item.get("message", "")) if isinstance(item, dict) else str(item) for item in warnings
            )
            p.text(
                "small",
                9.0,
                lx + 18.0,
                ly + lh - 25.0,
                p.fit("small", 9.0, "提示：" + warning_text, lw - 36.0),
                pack(*ERROR) if guard_warnings else pack(*WARN),
                0.95,
            )

        # refresh panel
        rx, ry, rw, rh = 754.0, 148.0, 506.0, 292.0
        p.panel(rx, ry, rw, rh, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, rx + 18.0, ry + 14.0, "刷新", p.text_white)
        p.text("small", 10.0, rx + 18.0, ry + 37.0, "面板会自动读取新的 MAA 运行结果", p.text_secondary, 0.85)
        self._draw_toggle(
            p,
            "auto_refresh",
            rx + 18.0,
            ry + 63.0,
            "自动刷新",
            bool(self.settings["auto_refresh"]),
            "后台每隔几秒读取一次文件",
            on_change=self._set_auto_refresh,
        )
        self._draw_slider(
            p,
            "refresh_interval",
            rx + 18.0,
            ry + 122.0,
            rw - 36.0,
            "刷新间隔",
            float(self.settings["refresh_interval"]),
            1.5,
            15.0,
            fmt=lambda v: f"{v:.1f}s",
        )
        if abs(float(self.worker.interval) - float(self.settings["refresh_interval"])) > 0.01:
            self.worker.set_interval(float(self.settings["refresh_interval"]))
        bx, by, bw, bh = rx + 18.0, ry + 181.0, 166.0, 34.0
        hovered = self._hovered(bx, by, bw, bh)
        clicked = self._clicked(bx, by, bw, bh)
        p.draw.add_rect_filled(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.13 if not hovered else 0.21), 10.0)
        p.draw.add_rect(ImVec2(bx, by), ImVec2(bx + bw, by + bh), p.accent_a(0.34), 10.0, 1.0, 0)
        p.icon_refresh(bx + 20.0, by + bh * 0.5, 6.0, p.accent_a(0.95), 1.35)
        p.text("small", 11.0, bx + 38.0, by + 8.0, "立即刷新", p.text_white if hovered else p.text_secondary)
        if hovered:
            self._hand(True)
        if clicked:
            self.worker.request_refresh()
            self.refresh_flash = self.now
        bx2 = rx + 200.0
        hovered2 = self._hovered(bx2, by, bw + 12.0, bh)
        clicked2 = self._clicked(bx2, by, bw + 12.0, bh)
        p.draw.add_rect_filled(ImVec2(bx2, by), ImVec2(bx2 + bw + 12.0, by + bh), pack(255, 255, 255, 0.05 if not hovered2 else 0.09), 10.0)
        p.draw.add_rect(ImVec2(bx2, by), ImVec2(bx2 + bw + 12.0, by + bh), pack(170, 210, 240, 0.16), 10.0, 1.0, 0)
        p.text("small", 10.2, bx2 + 16.0, by + 8.0, "打开项目文件夹", p.text_secondary)
        if hovered2:
            self._hand(True)
        if clicked2:
            self._open_folder(ROOT)

        self._draw_job_library(p)

    def _job_delete_confirmed(self, action: str, target: str) -> bool:
        if not bool(self.settings.get("confirm_job_delete", True)):
            self.job_delete_confirmation.cancel()
            return True
        return self.job_delete_confirmation.request(action, target, self.now)

    def _draw_job_library(self, p: Painter) -> None:
        """Bottom panel of the Data page: permanent per-job/all-job deletion."""
        x, y, w, h = 252.0, 458.0, 1008.0, 302.0
        p.panel(x, y, w, h, 18.0, alpha=min(0.56, self.glass * 0.9))
        p.text("bold", 15.0, x + 18.0, y + 14.0, "作业库", p.text_white)
        jobs = self.job_library.list_jobs()
        busy = bool(self.job_library.active_run() or (self.chat_snapshot or {}).get("running"))
        confirm_delete = bool(self.settings.get("confirm_job_delete", True))
        if busy:
            self.job_delete_confirmation.cancel()
        delete_hint = "需再次点击确认，永久删除不进回收站" if confirm_delete else "手动永久删除（不进回收站）"
        subtitle = f"下载 / 修改过的 Copilot 作业 · {delete_hint}；旧截图每关结束后自动清理"
        if busy:
            subtitle += " · 运行中，删除暂不可用"
        p.text(
            "small",
            10.0,
            x + 18.0,
            y + 37.0,
            p.fit("small", 10.0, subtitle, w - 260.0),
            p.text_secondary,
            0.85,
        )
        bulk_w, bulk_h = 124.0, 28.0
        bulk_x, bulk_y = x + w - 18.0 - bulk_w, y + 9.0
        bulk_enabled = bool(jobs) and not busy
        total_bytes = sum(int(job.get("size", 0)) for job in jobs)
        summary = f"{len(jobs)} 个 · {total_bytes / 1024.0:.0f} KB"
        p.text(
            "tech",
            9.2,
            bulk_x - 12.0 - p.measure("tech", 9.2, summary)[0],
            y + 18.0,
            summary,
            p.text_secondary,
            0.85,
        )
        bulk_hover = self._hovered(bulk_x, bulk_y, bulk_w, bulk_h) if bulk_enabled else False
        bulk_clicked = self._clicked(bulk_x, bulk_y, bulk_w, bulk_h) if bulk_enabled else False
        if bulk_enabled:
            p.draw.add_rect_filled(
                ImVec2(bulk_x, bulk_y),
                ImVec2(bulk_x + bulk_w, bulk_y + bulk_h),
                pack(120, 32, 48, 0.34 if bulk_hover else 0.18),
                8.0,
            )
            p.draw.add_rect(
                ImVec2(bulk_x, bulk_y),
                ImVec2(bulk_x + bulk_w, bulk_y + bulk_h),
                pack(*ERROR, 0.60 if bulk_hover else 0.34),
                8.0,
                1.0,
                0,
            )
            if bulk_hover:
                self._hand(True)
        else:
            p.draw.add_rect_filled(
                ImVec2(bulk_x, bulk_y),
                ImVec2(bulk_x + bulk_w, bulk_y + bulk_h),
                pack(255, 255, 255, 0.03),
                8.0,
            )
        bulk_pending = confirm_delete and not busy and self.job_delete_confirmation.is_pending("all", "all", self.now)
        bulk_label = "运行中" if busy else "确认清空全部" if bulk_pending else "一键删除全部"
        p.text(
            "small",
            9.4,
            bulk_x + (bulk_w - p.measure("small", 9.4, bulk_label)[0]) * 0.5,
            bulk_y + 6.0,
            bulk_label,
            pack(*ERROR) if bulk_enabled else p.text_muted,
            0.95,
        )
        if bulk_clicked:
            if not self._job_delete_confirmed("all", "all"):
                self.job_status = {
                    "text": f"请再次点击「确认清空全部」以永久删除这 {len(jobs)} 个作业（不进入回收站，{int(JOB_DELETE_CONFIRM_SECONDS)} 秒内有效）。",
                    "kind": "info",
                    "until": self.now + JOB_DELETE_CONFIRM_SECONDS,
                }
            else:
                deleted, failures = self.job_library.delete_all_jobs()
                jobs = self.job_library.list_jobs(force=True)
                if failures:
                    self.job_status = {
                        "text": f"已永久删除 {deleted} 个，{len(failures)} 个失败：{failures[0]}",
                        "kind": "error" if deleted == 0 else "info",
                        "until": self.now + 5.0,
                    }
                else:
                    self.job_status = {
                        "text": f"已永久删除全部 {deleted} 个作业（不进入回收站）。",
                        "kind": "ok",
                        "until": self.now + 5.0,
                    }

        sx, sy, sw, sh = x + 18.0, y + 62.0, w - 36.0, h - 96.0
        row_h = 40.0
        content_h = max(sh, row_h * max(1, len(jobs)))
        scroll = self._scroll_by("job_library", sx, sy, sw, sh, content_h)
        old_input_clip = self.input_clip
        self.input_clip = (sx, sy, sw, sh)
        p.clip_push(sx, sy, sw, sh)
        try:
            if not jobs:
                p.text(
                    "small",
                    10.5,
                    sx + 12.0,
                    sy + 24.0,
                    "还没有下载或修改过的 Copilot 作业。",
                    p.text_muted,
                    0.9,
                )
            for index, job in enumerate(jobs):
                ry = sy + index * row_h - scroll
                if ry + row_h < sy - 2.0 or ry > sy + sh + 2.0:
                    continue
                hovered = self._hovered(sx, ry, sw, row_h - 3.0)
                p.draw.add_rect_filled(
                    ImVec2(sx, ry),
                    ImVec2(sx + sw, ry + row_h - 3.0),
                    pack(5, 17, 33, 0.40 if hovered else 0.26 if index % 2 == 0 else 0.16),
                    8.0,
                )
                name = str(job.get("name", ""))
                p.text(
                    "small",
                    10.8,
                    sx + 12.0,
                    ry + 8.0,
                    p.fit("small", 10.8, name, 360.0),
                    p.text_white,
                    0.96,
                )
                stage = str(job.get("stage_name", "") or "未标关卡")
                p.text(
                    "small",
                    9.2,
                    sx + 390.0,
                    ry + 10.0,
                    p.fit("small", 9.2, stage, 255.0),
                    p.text_muted,
                    0.9,
                )
                p.text(
                    "tech",
                    8.7,
                    sx + 660.0,
                    ry + 11.0,
                    format_time(job.get("mtime"), True),
                    p.text_secondary,
                    0.86,
                )
                p.text(
                    "tech",
                    8.7,
                    sx + 770.0,
                    ry + 11.0,
                    f"{float(job.get('size', 0)) / 1024.0:.1f} KB",
                    p.text_secondary,
                    0.78,
                )

                bx, by, bw, bh = sx + sw - 86.0, ry + 4.0, 80.0, 28.0
                if busy:
                    p.draw.add_rect_filled(ImVec2(bx, by), ImVec2(bx + bw, by + bh), pack(255, 255, 255, 0.035), 8.0)
                    label = "运行中"
                    label_color = p.text_muted
                else:
                    label_hover = self._hovered(bx, by, bw, bh)
                    clicked = self._clicked(bx, by, bw, bh)
                    fill = pack(120, 32, 48, 0.20) if not label_hover else pack(130, 38, 54, 0.52)
                    border = pack(*ERROR, 0.60 if label_hover else 0.30)
                    p.draw.add_rect_filled(ImVec2(bx, by), ImVec2(bx + bw, by + bh), fill, 8.0)
                    p.draw.add_rect(ImVec2(bx, by), ImVec2(bx + bw, by + bh), border, 8.0, 1.0, 0)
                    row_pending = confirm_delete and self.job_delete_confirmation.is_pending("single", job["path"], self.now)
                    label = "确认删除" if row_pending else "删除"
                    label_color = p.text_white if row_pending else p.text_secondary
                    if label_hover:
                        self._hand(True)
                    if clicked:
                        if not self._job_delete_confirmed("single", job["path"]):
                            self.job_status = {
                                "text": f"请再次点击「确认删除」以永久删除：{name}（不进入回收站，{int(JOB_DELETE_CONFIRM_SECONDS)} 秒内有效）。",
                                "kind": "info",
                                "until": self.now + JOB_DELETE_CONFIRM_SECONDS,
                            }
                            # The armed row shows its confirmation label on the next frame.
                            continue
                        ok, message = self.job_library.delete_job(job["path"])
                        self.job_status = {
                            "text": (message + "：" if ok else "删除失败：") + name,
                            "kind": "ok" if ok else "error",
                            "until": self.now + 4.5,
                        }
                        if ok:
                            jobs = self.job_library.list_jobs(force=True)
                        break
                label_w = p.measure("small", 9.2, label)[0]
                p.text("small", 9.2, bx + (bw - label_w) * 0.5, by + 7.0, label, label_color, 0.95)
        finally:
            p.clip_pop()
            self.input_clip = old_input_clip
        self._scrollbar(p, sx, sy, sw, sh, content_h, scroll)

        status = self.job_status
        if status and self.now <= float(status.get("until", 0.0)):
            if status.get("kind") == "ok":
                color = pack(*SUCCESS)
            elif status.get("kind") == "error":
                color = pack(*ERROR)
            else:
                color = p.text_secondary
            p.text(
                "small",
                9.4,
                x + 18.0,
                y + h - 25.0,
                p.fit("small", 9.4, str(status.get("text", "")), w - 36.0),
                color,
                0.95,
            )
        else:
            self.job_status = None
            footer = job_delete_footer(confirm_delete)
            p.text(
                "small",
                9.4,
                x + 18.0,
                y + h - 25.0,
                p.fit("small", 9.4, footer, w - 36.0),
                p.text_muted,
                0.8,
            )

    def _set_auto_refresh(self, enabled: bool) -> None:
        self.worker.set_auto_refresh(enabled)
        self.settings_dirty = True

    # ------------------------------------------------------------------ splash
    def _draw_splash(self, p: Painter, alpha: float) -> None:
        width, height = self.width, self.height
        draw = p.draw
        draw.add_rect_filled(ImVec2(0, 0), ImVec2(width, height), pack(2, 8, 17, 0.94 * alpha), 0.0)
        p.gradient_rect(0.0, 0.0, width, height, (8, 22, 42, 0.0), (20, 45, 80, 0.10 * alpha), vertical=True)
        cx = width * 0.5
        cy = height * 0.5
        p.draw.add_circle(ImVec2(cx, cy - 56.0), 38.0, p.accent_a(0.14 * alpha), 40, 1.2)
        self._draw_brand_icon(p, cx - 28.0, cy - 84.0, 56.0, alpha)
        p.text("bold", 31.0, cx - p.measure("bold", 31.0, "FROSTLINE")[0] * 0.5, cy + 4.0, "FROSTLINE", p.text_white, alpha)
        p.text(
            "tech",
            9.2,
            cx - p.measure("tech", 9.2, "ARKNIGHTS // OPERATIONS")[0] * 0.5,
            cy + 47.0,
            "ARKNIGHTS // OPERATIONS",
            p.text_secondary,
            0.85 * alpha,
        )
        if self.worker_error and self.snapshot is None:
            message = "读取数据失败，仍在自动重试"
            color = pack(*ERROR)
        elif self.snapshot is None:
            message = "正在读取作战档案"
            color = p.text_secondary
        else:
            message = "同步完成"
            color = p.text_secondary
        p.text("small", 11.5, cx - p.measure("small", 11.5, message)[0] * 0.5, cy + 96.0, message, color, 0.9 * alpha)
        # thin animated loading line
        line_w = 150.0
        line_x = cx - line_w * 0.5
        line_y = cy + 122.0
        draw.add_line(ImVec2(line_x, line_y), ImVec2(line_x + line_w, line_y), pack(180, 220, 250, 0.12 * alpha), 1.5)
        if self.snapshot is None:
            phase = (self.now * 0.45) % 1.0
            lead = line_x + line_w * phase
            draw.add_line(ImVec2(max(line_x, lead - 42.0), line_y), ImVec2(lead, line_y), p.accent_a(0.85 * alpha), 2.0)
        else:
            draw.add_line(ImVec2(line_x, line_y), ImVec2(line_x + line_w, line_y), p.accent_a(0.7 * alpha), 2.0)

def cover_uv(image_w: float, image_h: float, target_w: float, target_h: float) -> tuple[float, float, float, float]:
    if image_w <= 0 or image_h <= 0 or target_w <= 0 or target_h <= 0:
        return 0.0, 0.0, 1.0, 1.0
    image_aspect = image_w / image_h
    target_aspect = target_w / target_h
    if image_aspect > target_aspect:
        crop = target_aspect / image_aspect
        u0 = (1.0 - crop) * 0.5
        return u0, 0.0, u0 + crop, 1.0
    crop = image_aspect / target_aspect
    v0 = (1.0 - crop) * 0.5
    return 0.0, v0, 1.0, v0 + crop


def self_test() -> dict[str, Any]:
    """Non-GUI packaged-runtime check; reads only and never opens a window."""
    import platform

    result: dict[str, Any] = {
        "ok": False,
        "version": VERSION,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "executable": str(Path(sys.executable).name),
        "project_dir": str(ROOT),
        "confirm_job_delete_default": DEFAULT_SETTINGS["confirm_job_delete"],
        "default_theme": DEFAULT_SETTINGS["theme"],
        "settings_existed_before_test": SETTINGS_PATH.exists(),
    }
    try:
        themes = discover_themes()
        result["themes"] = [str(item["id"]) for item in themes]
        result["theme_assets_present"] = all((ASSETS / str(item["file"])).is_file() for item in themes)
        result["icon_present"] = (ASSETS / "app_icon.ico").is_file() and (ASSETS / "app_icon.png").is_file()
        result["original_default_first"] = bool(themes) and themes[0].get("id") == "nightfall"
        data: dict[str, Any] = {"available": False}
        try:
            store = ProgressStore(load_config(ROOT))
            state = store.get_state()
            chapter = state["chapter"]
            current = chapter.get("current") or {}
            runtime_dir = Path(store.config["runtime_dir"])
            data = {
                "available": True,
                "title": chapter.get("title"),
                "cleared": chapter.get("cleared_entries"),
                "total": chapter.get("entry_count"),
                "current_code": current.get("code"),
                "current_mode": current.get("mode"),
                "run_count": state.get("overview", {}).get("run_count"),
                "guard_warnings": len(recent_guard_warnings(runtime_dir)),
            }
        except Exception as error:  # A clean first run has no user-supplied game data yet.
            data = {"available": False, "reason": str(error)}
        result["data"] = data
        demo = build_demo_snapshot(now=time.time())
        demo_chapter = demo["chapter"]["chapter"]
        demo_current = demo_chapter.get("current") or {}
        result["demo"] = {
            "available": demo.get("source_mode") == "demo",
            "notice": DEMO_NOTICE,
            "title": demo_chapter.get("title"),
            "cleared": demo_chapter.get("cleared_entries"),
            "total": demo_chapter.get("entry_count"),
            "current_code": demo_current.get("code"),
            "chapters": demo["overview"]["overview"]["total_chapters"],
            "requires_network": False,
            "is_real_progress": False,
        }
        maa_backend = MaaAgentBackend.discover(ROOT)
        result["ai"] = {
            "providers": ["openai_compatible", "dsh"],
            "direct_chat": True,
            "streaming": True,
            "readonly_tools": ["get_progress_overview", "list_chapters", "get_current_chapter_stages"],
            "approval_gated_tools": ["maa_start_copilot"],
            "automatic_safety_tools": ["maa_poll_run", "maa_cancel_run"],
            "write_tools_without_approval": False,
            "approval_required_for_start": True,
            "maa_agent_available_in_runtime": maa_backend.available,
            "key_storage": "Windows Credential Manager (user generic credential)",
        }
        result["ok"] = bool(
            result["theme_assets_present"]
            and result["icon_present"]
            and result["original_default_first"]
            and result["confirm_job_delete_default"] is True
            and result["demo"]["available"]
            and "虚构" in result["demo"]["notice"]
        )
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        report = self_test()
        # ASCII escapes keep redirected output portable even when an isolated
        # bundled interpreter has no UTF-8 console environment settings.
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["ok"] else 1
    start_page = None
    start_chapter = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--page" and index + 1 < len(argv):
            start_page = argv[index + 1]
            index += 2
            continue
        if arg == "--chapter" and index + 1 < len(argv):
            start_chapter = argv[index + 1]
            index += 2
            continue
        if arg == "--skip-splash":
            os.environ["FROSTLINE_SKIP_SPLASH"] = "1"
            index += 1
            continue
        index += 1

    # The DSH panel button and the desktop shortcut can launch this again; keep
    # one Frostline process/window and bring it back instead of stacking
    # duplicates. The named mutex closes the race between two rapid launches
    # before the first window exists; the title lookup also covers windows
    # created by an older process generation.
    if IS_WINDOWS:
        existing = win_find_window(WINDOW_TITLE)
        if existing:
            win_restore_and_focus(existing)
            return 0
        if not win_acquire_single_instance():
            for _ in range(30):
                existing = win_find_window(WINDOW_TITLE)
                if existing:
                    win_restore_and_focus(existing)
                    break
                time.sleep(0.15)
            return 0

    os.chdir(ROOT)
    hello_imgui.set_assets_folder(str(ASSETS))
    app = FrostlineApp(start_page=start_page, start_chapter=start_chapter)
    if os.environ.get("FROSTLINE_SKIP_SPLASH") == "1":
        app.fade_start = 0.0

    params = hello_imgui.RunnerParams()
    params.app_window_params.window_title = WINDOW_TITLE
    params.app_window_params.window_geometry.size = (BASE_W, BASE_H)
    params.app_window_params.window_geometry.position_mode = hello_imgui.WindowPositionMode.monitor_center
    params.app_window_params.borderless = True
    params.app_window_params.borderless_movable = False
    params.app_window_params.borderless_closable = False
    params.app_window_params.borderless_resizable = False
    params.app_window_params.resizable = False
    params.app_window_params.top_most = bool(app.settings["always_on_top"])
    params.imgui_window_params.default_imgui_window_type = hello_imgui.DefaultImGuiWindowType.no_default_window
    params.imgui_window_params.show_menu_bar = False
    params.imgui_window_params.show_status_bar = False
    params.fps_idling.enable_idling = False
    params.ini_disable = True
    params.callbacks.load_additional_fonts = app.load_fonts
    params.callbacks.post_init = app.post_init
    params.callbacks.show_gui = app.show_gui
    params.callbacks.before_exit = app.before_exit
    immapp.run(params)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
