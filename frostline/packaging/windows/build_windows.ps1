param()
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$out = (Resolve-Path (Join-Path $root '..\release\out')).Path
$build = Join-Path $out 'frostline-installer-build'
$stage = Join-Path $build 'payload'
$python = Join-Path $root '.venv\Scripts\python.exe'
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$version = '0.2.0-preview.13'
$payload = Join-Path $out "Maa2Frostline-payload-$version.zip"
$installer = Join-Path $out "Maa2Frostline-Setup-$version.exe"
$icon = Join-Path $root 'assets\app_icon.ico'

Write-Host '[1/5] Stage allowlisted runtime, sources, original assets and licenses'
& $python (Join-Path $here 'build_windows.py')
if ($LASTEXITCODE -ne 0) { throw "staging failed: $LASTEXITCODE" }

Write-Host '[2/5] Compile native Frostline launcher'
& $csc /nologo /target:winexe /optimize+ /codepage:65001 /platform:anycpu "/win32icon:$icon" /r:System.Windows.Forms.dll "/out:$build\Frostline.exe" (Join-Path $here 'FrostlineLauncher.cs')
if ($LASTEXITCODE -ne 0) { throw "launcher compile failed: $LASTEXITCODE" }
Copy-Item -LiteralPath (Join-Path $build 'Frostline.exe') -Destination (Join-Path $stage 'Frostline.exe') -Force

Write-Host '[3/5] Deterministic payload archive'
& $python (Join-Path $here 'build_windows.py') --archive-only
if ($LASTEXITCODE -ne 0) { throw "archive failed: $LASTEXITCODE" }

Write-Host '[4/5] Compile WinForms setup with embedded payload, icon and uninstaller mode'
& $csc /nologo /target:winexe /optimize+ /codepage:65001 /platform:anycpu "/win32icon:$icon" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll "/resource:$payload,payload.zip" "/out:$installer" (Join-Path $here 'Maa2FrostlineSetup.cs')
if ($LASTEXITCODE -ne 0) { throw "installer compile failed: $LASTEXITCODE" }

Write-Host '[5/5] Hash and integrity report'
& $python (Join-Path $here 'build_windows.py') --report-only
if ($LASTEXITCODE -ne 0) { throw "report failed: $LASTEXITCODE" }
$sevenCandidates = @($env:SEVEN_ZIP_EXE, 'C:\Program Files\7-Zip\7z.exe', 'C:\Program Files (x86)\7-Zip\7z.exe', 'C:\7\7-Zip\7z.exe')
$seven = $sevenCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if ($seven) {
    & $seven t $payload -bd | Select-Object -Last 5
    if ($LASTEXITCODE -ne 0) { throw "7-Zip integrity test failed: $LASTEXITCODE" }
}
