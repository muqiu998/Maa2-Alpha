# Frostline Windows offline installer builder

This directory builds `Maa2Frostline-Setup-0.1.0-alpha.exe`, a self-contained **Frostline desktop viewer** installer. It is an unsigned technical-preview build, not yet an approved public release.

## Scope

- Installs only the Frostline progress viewer for the current Windows user (default `%LOCALAPPDATA%\Programs\Maa2Frostline`); no administrator rights and no network download.
- Embeds a trimmed local CPython 3.12.3 runtime plus the already-installed `imgui-bundle 1.93.101` wheel. Only runtime binaries loaded by the app/self-test are allowlisted (OpenSSL/libffi plus required CPython extensions); unused Tcl/Tk, SQLite, test and optional extensions are excluded. PyInstaller, Inno Setup, NSIS and online package indexes are not used.
- Payload `LICENSES/` includes CPython's LICENSE, imgui-bundle notices and OpenSSL/XZ third-party texts (`packaging/windows/licenses/`). This is a candidate notice set requiring final legal/SBOM sign-off, not a signed clearance.
- Ships only explicitly allowlisted original Frostline assets and project code/licences. It never copies `settings.json`, `config.json`, `themes.local*`, logs, chat bridge descriptors, official/local theme artwork, game stage tables or run/debug data.
- Does not install the DSH plugin, Maa-Agent, MAA resources, an emulator, or game data. The DSH plugin and MAA integration remain separate components. A first run without user data opens with the original Nightfall theme and reports that the stage table is not configured; users must supply their own permitted `stage_table.json` through `config.json` or `MAA2_HOME`/`ARK_*` paths.
- No code signing certificate is available in this repository. Windows may show an unknown-publisher warning. Do not describe these internal artifacts as signed production releases.

## Build

From an existing developer environment with Frostline's `.venv` and `imgui-bundle` installed:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1
```

`build_windows.py` stages/archives the payload; the PowerShell wrapper invokes the local .NET Framework C# compiler (`csc.exe`) directly because this environment denies compiler output to Python-spawned children. 7-Zip, when discoverable through `SEVEN_ZIP_EXE` or a common installation directory, is used only to integrity-test the payload. Outputs go to the internal `release/out/` folder, outside the tracked component.

Artifacts:

- `Maa2Frostline-Setup-0.1.0-alpha.exe` — WinForms setup with embedded payload, Start Menu shortcut and per-user uninstall registration; when copied as `Uninstall.exe` it removes its own install directory and shortcuts.
- `Maa2Frostline-payload-0.1.0-alpha.zip` — deterministic staging archive.
- `frostline-installer-build-report.json` — sizes, exact component versions and SHA-256 values for this build.

Build outputs are not bit-for-bit reproducible across compilers/timestamps; the report records the exact tested hashes.

## Installer modes

- Normal double-click opens the installer UI (choose folder, optional desktop shortcut, optional launch, per-user uninstall entry).
- At startup the wizard probes whether the normal per-user `%LOCALAPPDATA%\Programs` parent accepts directory creation. On a locked-down machine where an unsigned app is denied that path, it automatically selects `<folder containing setup>\Maa2FrostlineInstalled`, pre-checks **Portable install: skip Start Menu shortcut and uninstall registration**, disables the desktop-shortcut option, and explains the fallback. You can still edit the folder or override detection. On a normal trusted/signed installation the standard per-user default remains. The same `Frostline.exe` then runs without system registration; removal is simply closing the app and deleting that folder. Installer failures before registration roll back freshly created target folders; failures are logged beside the setup EXE as `Maa2Frostline-installer.log`.
- On first run without game data, Frostline now fades from the splash into its original Nightfall UI instead of retrying forever. The guidance offers in-app native pickers for user-supplied `stage_table.json`, the MAA runtime folder and optional manual-state JSON; **Save and reload** validates paths, atomically merges `config.json` and restarts its read-only worker without restarting the app. Manual JSON/`MAA2_HOME` setup remains documented. Privacy-safe public screenshots should still be captured on a clean profile.
- Silent isolated install for testing without shortcuts, registry changes or switching on the bridge:

```powershell
Maa2Frostline-Setup-0.1.0-alpha.exe --silent --install-dir=<fresh test directory> --no-shortcuts --no-registry --no-launch --log=<log path>
```

- Installed runtime smoke test without opening a window or changing settings:

```powershell
<installed>\python.exe <installed>\main.py --self-test
```

With `ARK_STAGE_TABLE`, `ARK_RUNTIME_DIR` and `ARK_MANUAL_STATE` pointing at local data, the self-test reads progress only. Without them it must still report `ok: true` with `data.available: false`, original Nightfall theme, default confirmation enabled, and must not create `settings.json`.
- Uninstall: run installed `Uninstall.exe`, or `Uninstall.exe --silent`. It removes its own folder and the Start Menu/desktop shortcuts and per-user registry key. Settings/data outside that folder are untouched.

## Release status

Automated package checks do not replace real-window visual QA on the installed artifact, interactive setup/launch testing, signing, final third-party notice/SBOM review, or full-suite installation. Those gates remain tracked in `release/ALPHA-BOARD.md`.
