"""First-run data-source selection: validation, atomic config save and native dialogs."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import secrets
from typing import Any


def _clean_path(value: str | os.PathLike[str]) -> str:
    text = str(value).strip().strip('"').strip()
    if not text:
        raise ValueError("路径不能为空")
    return str(Path(text).expanduser().resolve())


def validate_selection(
    stage_table: str | os.PathLike[str] | None,
    runtime_dir: str | os.PathLike[str] | None,
    manual_state_path: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
    """Validate paths chosen by the user; the game data remains user-supplied."""
    if not stage_table:
        raise ValueError("请选择关卡表 stage_table.json")
    if not runtime_dir:
        raise ValueError("请选择 MAA 运行目录（其下包含 runs）")
    stage = Path(_clean_path(stage_table))
    runtime = Path(_clean_path(runtime_dir))
    if not stage.is_file():
        raise ValueError(f"关卡表文件不存在：{stage}")
    try:
        loaded = json.loads(stage.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"关卡表不是有效 JSON：{error}") from error
    if not isinstance(loaded, dict) or not loaded:
        raise ValueError("关卡表 JSON 顶层应为非空对象")
    if not runtime.is_dir():
        raise ValueError(f"MAA 运行目录不存在：{runtime}")
    result = {"stage_table_path": str(stage), "runtime_dir": str(runtime)}
    if manual_state_path:
        manual = Path(_clean_path(manual_state_path))
        if not manual.is_file():
            raise ValueError(f"手动补录文件不存在：{manual}")
        try:
            manual_data = json.loads(manual.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"手动补录不是有效 JSON：{error}") from error
        if not isinstance(manual_data, (dict, list)):
            raise ValueError("手动补录 JSON 顶层应为对象或数组")
        result["manual_state_path"] = str(manual)
    return result


def save_selection(
    config_path: Path | str,
    stage_table: str | os.PathLike[str] | None,
    runtime_dir: str | os.PathLike[str] | None,
    manual_state_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Atomically merge validated paths into the installation's config.json."""
    target = Path(config_path)
    validated = validate_selection(stage_table, runtime_dir, manual_state_path)
    existing: dict[str, Any] = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            existing = {}
    existing.update(validated)
    temp = target.with_name(f".{target.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(existing, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
    return existing


# ------------------------------------------------------------------ Win32 dialogs
if os.name == "nt":
    _comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

    class _OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", ctypes.c_void_p),
            ("hInstance", ctypes.c_void_p),
            ("lpstrFilter", ctypes.c_void_p),
            ("lpstrCustomFilter", ctypes.c_void_p),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", ctypes.c_void_p),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", ctypes.c_void_p),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", ctypes.c_void_p),
            ("lpstrTitle", ctypes.c_void_p),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", ctypes.c_void_p),
            ("lCustData", wintypes.LPARAM),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", ctypes.c_void_p),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    class _BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", ctypes.c_void_p),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", ctypes.c_void_p),
            ("lpszTitle", ctypes.c_void_p),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    _comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
    _comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    _comdlg32.CommDlgExtendedError.restype = wintypes.DWORD
    _shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BROWSEINFOW)]
    _shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    _shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    _shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _user32.GetActiveWindow.restype = ctypes.c_void_p


def _owner_handle(owner: int | None) -> int:
    if owner:
        return int(owner)
    return int(_user32.GetActiveWindow() or 0)


def pick_json_file(title: str, initial_path: str | None = None, owner: int | None = None) -> str | None:
    """Native Windows Open dialog. Returns an existing JSON path, or None on cancel."""
    if os.name != "nt":
        raise OSError("原生文件选择仅支持 Windows")
    _ole32.CoInitializeEx(None, 0x2)
    buffer = ctypes.create_unicode_buffer(32768)
    filter_text = "JSON 数据 (*.json)\0*.json\0所有文件 (*.*)\0*.*\0\0"
    filter_buffer = ctypes.create_unicode_buffer(filter_text)
    title_buffer = ctypes.create_unicode_buffer(title)
    initial_buffer = ctypes.create_unicode_buffer(initial_path or "")
    fields = _OPENFILENAMEW()
    fields.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    fields.hwndOwner = _owner_handle(owner)
    fields.lpstrFilter = ctypes.addressof(filter_buffer)
    fields.nFilterIndex = 1
    fields.lpstrFile = ctypes.addressof(buffer)
    fields.nMaxFile = len(buffer)
    fields.lpstrTitle = ctypes.addressof(title_buffer)
    if initial_path:
        fields.lpstrInitialDir = ctypes.addressof(initial_buffer)
    fields.Flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008 | 0x00000004  # EXPLORER|FILEMUSTEXIST|PATHMUSTEXIST|NOCHANGEDIR|HIDEREADONLY
    extension_buffer = ctypes.create_unicode_buffer("json")
    fields.lpstrDefExt = ctypes.addressof(extension_buffer)
    if not _comdlg32.GetOpenFileNameW(ctypes.byref(fields)):
        code = int(_comdlg32.CommDlgExtendedError() or 0)
        if code:
            raise OSError(f"Windows 文件选择对话框错误 0x{code:X}")
        return None
    return buffer.value or None


def pick_folder(title: str, initial_path: str | None = None, owner: int | None = None) -> str | None:
    """Native Windows folder picker. Returns an existing directory, or None on cancel."""
    if os.name != "nt":
        raise OSError("原生文件夹选择仅支持 Windows")
    _ole32.CoInitializeEx(None, 0x2)
    display = ctypes.create_unicode_buffer(260)
    title_buffer = ctypes.create_unicode_buffer(title)
    info = _BROWSEINFOW()
    info.hwndOwner = _owner_handle(owner)
    info.pszDisplayName = ctypes.addressof(display)
    info.lpszTitle = ctypes.addressof(title_buffer)
    info.ulFlags = 0x0001 | 0x0040 | 0x0010  # RETURNONLYFSDIRS|NEWDIALOGSTYLE|EDITBOX
    # The classic Win32 folder picker does not take an initial directory directly.
    pidl = _shell32.SHBrowseForFolderW(ctypes.byref(info))
    if not pidl:
        return None
    try:
        path_buffer = ctypes.create_unicode_buffer(32768)
        if not _shell32.SHGetPathFromIDListW(pidl, path_buffer):
            raise OSError("无法读取所选文件夹路径")
        return path_buffer.value or None
    finally:
        _ole32.CoTaskMemFree(pidl)
