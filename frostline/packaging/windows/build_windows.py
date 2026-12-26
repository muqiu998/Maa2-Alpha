#!/usr/bin/env python3
"""Build a self-contained Frostline installer using only local runtimes/tools.

Requires Windows, the Frostline development venv with imgui-bundle installed,
and the .NET Framework C# compiler. No network access or PyInstaller needed.
Only explicitly allowlisted original assets are staged; local settings, themes,
logs, bridge descriptors and restricted artwork are never copied.
"""
from __future__ import annotations

import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORKSPACE = ROOT.parent
OUT = WORKSPACE / "release" / "out"
BUILD = OUT / "frostline-installer-build"
STAGE = BUILD / "payload"
VERSION = "0.2.0-preview.5"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
EXE_NAME = f"Maa2Frostline-Setup-{VERSION}.exe"
PAYLOAD_NAME = f"Maa2Frostline-payload-{VERSION}.zip"
EXCLUDED_STDLIB = {"site-packages", "test", "idlelib", "tkinter", "ensurepip", "lib2to3", "pydoc_data", "turtledemo", "venv", "__pycache__", "turtlegraphics"}
# Frozen minimal runtime binaries. Actual module-loading during --self-test
# drives this allowlist; unused Tk/Tcl, SQLite, test and optional extensions are
# not copied into the public-facing payload.
DLL_ALLOWLIST = {
    "libcrypto-3.dll", "libffi-8.dll", "libssl-3.dll",
    "_asyncio.pyd", "_bz2.pyd", "_ctypes.pyd", "_hashlib.pyd", "_lzma.pyd",
    "_overlapped.pyd", "_queue.pyd", "_socket.pyd", "_ssl.pyd", "_wmi.pyd",
    "select.pyd", "unicodedata.pyd",
}
ORIGINAL_ASSETS = [
    "assets/app_icon.ico",
    "assets/app_icon.png",
    "assets/app_icon_small.png",
    "assets/backgrounds/nightfall.jpg",
    "assets/theme_nightfall.png",
]
APP_FILES = ["main.py", "ui.py", "progress.py", "worker.py", "chat_worker.py", "ai_settings.py", "ai_worker.py", "readonly_tools.py", "approvals.py", "maa_control.py", "audit_log.py", "job_library.py", "run_health.py", "data_setup.py", "demo_data.py", "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "config.example.json"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compile_cs(arguments: list[str], cwd: Path) -> None:
    command = [str(CSC), "/nologo", "/optimize+", "/codepage:65001", "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll", "/target:winexe", "/platform:anycpu", *arguments]
    completed = subprocess.run(command, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if completed.returncode != 0:
        raise RuntimeError(completed.stdout.decode("utf-8", errors="replace"))


def ignore_python_cache(directory: str, names: list[str]) -> set[str]:
    ignored = {name for name in names if name == "__pycache__" or name.endswith((".pyc", ".pyo"))}
    if Path(directory).resolve() == Path(python_base / "Lib").resolve():
        ignored.update(name for name in names if name in EXCLUDED_STDLIB)
    return ignored


def deterministic_zip(source: Path, target: Path) -> None:
    files = sorted((path for path in source.rglob("*") if path.is_file()), key=lambda path: path.relative_to(source).as_posix())
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as archive:
        for path in files:
            arcname = path.relative_to(source).as_posix()
            info = zipfile.ZipInfo(arcname, date_time=(2026, 12, 23, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.platform != "win32" or not CSC.is_file():
        raise SystemExit("This offline builder requires Windows and the .NET Framework C# compiler.")
    OUT.mkdir(parents=True, exist_ok=True)
    python_base = Path(sys.base_prefix).resolve()
    final_exe = OUT / EXE_NAME
    final_payload = OUT / PAYLOAD_NAME
    if "--archive-only" in sys.argv:
        deterministic_zip(STAGE, final_payload)
        print(f"archived {sum(1 for p in STAGE.rglob('*') if p.is_file())} payload files -> {final_payload}")
        return 0
    if "--report-only" in sys.argv:
        if not final_exe.is_file() or not final_payload.is_file():
            raise FileNotFoundError("installer/payload outputs are missing")
        files = [path for path in STAGE.rglob("*") if path.is_file()]
        report = {
            "product": "Maa2 Frostline",
            "version": VERSION,
            "builtAtUtc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "builder": "offline CPython runtime + installed imgui-bundle + .NET Framework csc; no PyInstaller/Inno/network",
            "python": platform.python_version(),
            "imguiBundle": version("imgui-bundle"),
            "payloadFiles": len(files),
            "payloadUncompressedBytes": sum(path.stat().st_size for path in files),
            "payloadZipBytes": final_payload.stat().st_size,
            "payloadZipSha256": sha256(final_payload),
            "installerBytes": final_exe.stat().st_size,
            "installerSha256": sha256(final_exe),
            "includeAssets": ORIGINAL_ASSETS,
            "excludedFromStaging": ["settings.json", "ai_config.json", "config.json", "themes.local.json", "themes.local metadata", "logs", "ds-chat-bridge.json", "Windows credential-store secrets", "official/local themes", "runtime/game data", "developer credentials"],
        }
        (OUT / "frostline-installer-build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if BUILD.exists():
        resolved = BUILD.resolve()
        if OUT.resolve() not in resolved.parents:
            raise RuntimeError(f"refusing to clean unexpected build directory: {resolved}")
        shutil.rmtree(BUILD)
    STAGE.mkdir(parents=True)
    for path in (final_exe, final_payload):
        if path.exists():
            path.unlink()

    # 1. Local CPython runtime, trimmed stdlib and only the required installed wheel.
    python_base = Path(sys.base_prefix).resolve()
    for filename in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(python_base / filename, STAGE / filename)
    (STAGE / "DLLs").mkdir()
    for filename in sorted(DLL_ALLOWLIST):
        source_dll = python_base / "DLLs" / filename
        if not source_dll.is_file():
            raise FileNotFoundError(f"allowlisted runtime binary missing: {filename}")
        shutil.copy2(source_dll, STAGE / "DLLs" / filename)
    shutil.copytree(python_base / "Lib", STAGE / "Lib", ignore=ignore_python_cache)
    site_source = ROOT / ".venv" / "Lib" / "site-packages"
    site_target = STAGE / "Lib" / "site-packages"
    site_target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(site_source / "imgui_bundle", site_target / "imgui_bundle", ignore=ignore_python_cache)
    dist_info = next(site_source.glob("imgui_bundle-*.dist-info"))
    shutil.copytree(dist_info, site_target / dist_info.name, ignore=ignore_python_cache)
    (STAGE / "python312._pth").write_text(".\nLib\nLib\\site-packages\nDLLs\n", encoding="utf-8")
    licenses = STAGE / "LICENSES"
    licenses.mkdir()
    shutil.copy2(python_base / "LICENSE.txt", licenses / f"Python-{platform.python_version()}-LICENSE.txt")
    shutil.copytree(dist_info / "licenses", licenses / f"imgui-bundle-{version('imgui-bundle')}-licenses")
    shutil.copytree(HERE / "licenses", licenses / "runtime-third-party")
    (licenses / "README-runtime-notices.txt").write_text(
        "Maa2 Frostline 0.2.0-preview.5 bundled runtime notices\r\n"
        "=====================================================\r\n"
        "Python 3.12.3: Python-3.12.3-LICENSE.txt covers CPython and includes terms for bundled libffi, bzip2 and other components.\r\n"
        "OpenSSL 3.0.13 (libcrypto-3.dll, libssl-3.dll): runtime-third-party/OpenSSL-LICENSE-Apache-2.0.txt (Apache License 2.0).\r\n"
        "XZ Utils (statically linked in _lzma.pyd): runtime-third-party/XZ-Utils-COPYING.txt and COPYING-0BSD.txt.\r\n"
        "imgui-bundle 1.93.101: LICENSES/imgui-bundle-1.93.101-licenses contains licenses/notices shipped by the installed distribution.\r\n"
        "Maa2 Frostline application code and original assets: AGPL-3.0-only (see LICENSE).\r\n"
        "This notice was assembled for an unsigned internal release candidate and still requires final legal/SBOM sign-off.\r\n",
        encoding="utf-8",
    )

    # 2. Allowlisted Frostline sources and original assets only (never settings/local themes).
    for relative in APP_FILES + ORIGINAL_ASSETS:
        source = ROOT / relative
        if not source.is_file():
            raise FileNotFoundError(f"allowlisted app file missing: {relative}")
        destination = STAGE / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    print(f"staged {sum(1 for path in STAGE.rglob('*') if path.is_file())} payload files -> {STAGE}")
    print("Next: packaging/windows/build_windows.ps1 compiles launcher/installer via csc (a direct PowerShell child; Python-spawned csc is denied output access in this environment).")
    return 0


if __name__ == "__main__":
    # ignore callback closes over this module global during copytree
    python_base = Path(sys.base_prefix).resolve()
    raise SystemExit(main())
