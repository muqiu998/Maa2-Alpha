# Frostline Windows offline installer builder

This directory builds `Maa2Frostline-Setup-0.2.0-preview.14.exe`, a self-contained **Frostline desktop viewer** installer. It is an unsigned technical-preview build, not yet an approved public release.

## Scope

- Installs only the Frostline progress viewer for the current Windows user (default `%LOCALAPPDATA%\Programs\Maa2Frostline`); no administrator rights and no network download.
- Embeds a trimmed local CPython 3.12.3 runtime plus the already-installed `imgui-bundle 1.93.101` wheel. Only runtime binaries loaded by the app/self-test are allowlisted (OpenSSL/libffi plus required CPython extensions); unused Tcl/Tk, SQLite, test and optional extensions are excluded. PyInstaller, Inno Setup, NSIS and online package indexes are not used.
- Payload `LICENSES/` includes CPython's LICENSE, imgui-bundle notices and OpenSSL/XZ third-party texts (`packaging/windows/licenses/`). This is a candidate notice set requiring final legal/SBOM sign-off, not a signed clearance.
- Ships only explicitly allowlisted original Frostline assets and project code/licences. It never copies `settings.json`, `config.json`, `ai_config.json`, `ai_audit.jsonl*`, `themes.local*`, logs, chat bridge descriptors, official/local theme artwork, game stage tables or run/debug data.
- Current payload bundles portable Maa-Agent source and dependencies under `maa-agent/` and shared `Lib/site-packages` (MaaFw/MAAgentBinary/NumPy/Pillow/StrEnum), excluding editable venv/pip/records/caches/credentials. External official MAA/maa-cli, Core resources, emulator/ADB configuration remain user prerequisites. Installer is ~163 MB unsigned; third-party notices/SBOM for these bundled components still need final legal sign-off.
- Earlier `0.2.0-preview.2` introduced `ai_settings.py`, `ai_worker.py` and `readonly_tools.py`: an OpenAI-compatible/local-model direct backend with OS-protected API keys, streaming, stop and redacted errors, plus whitelisted read-only progress tools. That historical stage had no write/game-control tools; later previews added per-action approval for `maa_start_copilot`, read-only status/poll, explicit safety cancellation scripts and sanitized local audit. DSH remains an optional backend. There is no arbitrary shell, ordinary file-writing or model-supplied executable tool.
- `0.2.0-preview.14` adds `tool_activity.py` and refines the direct-AI UI: model tool-calling guidance, current read-only/approval boundaries instead of stale read-only-only wording, and an amber in-memory per-turn tool activity bubble distinguishing automatic read-only queries, user-approved control and safety-stop requests without showing arguments/results. Test modules that import the imgui-dependent main program now skip explicitly when the optional runtime dependency is absent; core logic still runs.
- Does not install the DSH host/plugin, official MAA/maa-cli resources, an emulator, or game data. The DSH plugin and MAA integration remain separate components. A first run without user data opens with the original Nightfall theme and a full, clearly labeled fictional demo; real progress appears automatically when a valid local workspace/per-user dataset is present, or optionally through the in-app picker or manual `config.json`/`MAA2_HOME` paths.
- No code signing certificate is available in this repository. Windows may show an unknown-publisher warning. Do not describe these internal artifacts as signed production releases.

## Build

From an existing developer environment with Frostline's `.venv` and `imgui-bundle` installed:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1
```

`build_windows.py` stages/archives the payload; the PowerShell wrapper invokes the local .NET Framework C# compiler (`csc.exe`) directly because this environment denies compiler output to Python-spawned children. 7-Zip, when discoverable through `SEVEN_ZIP_EXE` or a common installation directory, is used only to integrity-test the payload. Outputs go to the internal `release/out/` folder, outside the tracked component.

Artifacts:

- `Maa2Frostline-Setup-0.2.0-preview.14.exe` — WinForms setup with embedded payload, Start Menu shortcut and per-user uninstall registration; when copied as `Uninstall.exe` it removes its own install directory and shortcuts.
- `Maa2Frostline-payload-0.2.0-preview.14.zip` — deterministic staging archive.
- `frostline-installer-build-report.json` — sizes, exact component versions and SHA-256 values for this build.

Build outputs are not bit-for-bit reproducible across compilers/timestamps; the report records the exact tested hashes.

## Installer modes

- Normal double-click opens the installer UI (choose folder, optional desktop shortcut, optional launch, per-user uninstall entry).
- At startup the wizard probes whether the normal per-user `%LOCALAPPDATA%\Programs` parent accepts directory creation. On a locked-down machine where an unsigned app is denied that path, it automatically selects `<folder containing setup>\Maa2FrostlineInstalled`, pre-checks **Portable install: skip Start Menu shortcut and uninstall registration**, disables the desktop-shortcut option, and explains the fallback. You can still edit the folder or override detection. On a normal trusted/signed installation the standard per-user default remains. The same `Frostline.exe` then runs without system registration; removal is simply closing the app and deleting that folder. Installer failures before registration roll back freshly created target folders; failures are logged beside the setup EXE as `Maa2Frostline-installer.log`.
- On first run without game data (0.1.0-alpha.1+), Frostline fades from the splash directly into a complete **original fictional demo**: five original chapters, mixed cleared/failed/unknown/pending cards and 15/17 cleared in the sample expedition. `demo_data.py` generates it in memory with no network, game files or writes to real records. A visible header badge, sidebar status and footer say `原创演示 · 非真实进度` / `ORIGINAL DEMO / FICTIONAL`; it is never presented as the player's real progress.
- The read-only worker keeps looking for real data on every refresh. A valid real stage table/runtime automatically replaces the demo without restart. Nested portable copies inside a complete local workspace are discovered within five ancestor levels; only explicit `data/stage_table.json` plus `maa-agent/.runtime` layouts qualify. Optional in-app native pickers for user-supplied stage table/runtime/manual JSON remain on the Data page in demo mode; **Save and reload** validates paths, atomically merges `config.json` and restarts the worker. Public packages never include official game data.
- Silent isolated install for testing without shortcuts, registry changes or switching on the bridge:

```powershell
Maa2Frostline-Setup-0.1.0-alpha.exe --silent --install-dir=<fresh test directory> --no-shortcuts --no-registry --no-launch --log=<log path>
```

- Installed runtime smoke test without opening a window or changing settings:

```powershell
<installed>\python.exe <installed>\main.py --self-test
```

With `ARK_STAGE_TABLE`, `ARK_RUNTIME_DIR` and `ARK_MANUAL_STATE` pointing at local data, the self-test reads progress only. Without real data it must still report `ok: true` with `data.available: false`, `demo.available: true` (explicitly fictional and offline), original Nightfall theme, default confirmation enabled, and must not create `settings.json`.
- Uninstall: run installed `Uninstall.exe`, or `Uninstall.exe --silent`. It removes its own folder and the Start Menu/desktop shortcuts and per-user registry key. Settings/data outside that folder are untouched.

## Release status

Automated package checks do not replace real-window visual QA on the installed artifact, interactive setup/launch testing, signing, final third-party notice/SBOM review, or full-suite installation. Those gates remain tracked in `release/ALPHA-BOARD.md`.
