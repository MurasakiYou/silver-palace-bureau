<#
.SYNOPSIS
  Build a Silver Palace Bureau release: helper.exe, the staged mods, the installer
  and SHA256SUMS.txt, all in build\dist.

.DESCRIPTION
  Run the mod builders first (docs/building.md): they write build\mods\<mod>\build. This script copies
  those builds into build\resources\mods, adds the manifests of every earlier release (release-manifests\)
  as <build>\previous\<version>\SHA256SUMS.json so the Bureau can recognise and update old installs,
  records the game version the mods were built for, then packages everything.

.EXAMPLE
  pwsh -File scripts\release.ps1
#>
param([string]$GameDir = $env:SP_GAME_DIR)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
Set-Location $repo
$version = (Get-Content app\package.json -Raw | ConvertFrom-Json).version
$res = Join-Path $repo 'build\resources'
$dist = Join-Path $repo 'build\dist'
Remove-Item $res, $dist -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $res, $dist | Out-Null

# 1. helper.exe: all screen helpers (one folder, so antivirus
#    has less to complain about than a self-extracting exe). assets\ holds what is cut from the game and not kept in
#    git: assets\combat\{rmb,shift,hud_casual,bg01,bg02}.png, assets\gambit (docs/building.md).
foreach ($f in 'combat\rmb.png', 'combat\shift.png', 'combat\hud_casual.png', 'combat\hud_lockon.png', 'combat\xbox_lt.png', 'combat\ps_lt.png', 'combat\xbox_lb.png', 'combat\ps_lb.png', 'combat\ps_a.png', 'combat\xbox_a.png', 'gambit\rules.json') {
  if (-not (Test-Path "$repo\assets\$f")) { throw "assets\$f is missing (docs/building.md)" }
}
& .venv\Scripts\python.exe -c "from rapidocr import RapidOCR; RapidOCR()"  # fetches the OCR models before bundling
if ($LASTEXITCODE) { throw 'RapidOCR failed' }
foreach ($file in 'app/src/main/curio.json', 'app/src/renderer/js/kits.js') {
  if (-not (Test-Path $file)) { throw "Missing $file" }
}
& .venv\Scripts\pyinstaller.exe --noconfirm --clean --log-level WARN --onedir --name helper `
  --add-data "$repo\app\src\main\curio.json;app\src\main" `
  --paths $repo --add-data "$repo\automation\templates;templates" --add-data "$repo\assets;assets" --add-data "$repo\automation\gambit\*.lua;automation\gambit" `
  --add-data "$repo\app\src\main\notify_toast.ps1;app\src\main" `
  --add-data "$repo\app\src\renderer\assets\tray.png;app\src\renderer\assets" --collect-data rapidocr `
  --distpath build\pyi\dist --workpath build\pyi\work --specpath build\pyi scripts\helper_entry.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
Move-Item build\pyi\dist\helper (Join-Path $res 'bot')

# 2. mods: every <mod>\build (or <pack>\<variant>\build) the builders left in build\mods
$mods = Join-Path $res 'mods'
Get-ChildItem build\mods -Directory | ForEach-Object { $_; Get-ChildItem $_ -Directory | Where-Object Name -notlike 'tmp*' } |
  ForEach-Object { Join-Path $_.FullName 'build\SHA256SUMS.json' } | Where-Object { Test-Path $_ } | Get-Item | ForEach-Object {
    $rel = $_.Directory.FullName.Substring((Resolve-Path build\mods).Path.Length + 1)
    $to = Join-Path $mods $rel
    New-Item -ItemType Directory -Force $to | Out-Null
    $files = (Get-Content $_.FullName -Raw | ConvertFrom-Json).files.PSObject.Properties.Name
    foreach ($f in @('SHA256SUMS.json') + $files) { Copy-Item (Join-Path $_.Directory.FullName $f) $to }
    # manifests of earlier releases, so their installed files can be recognised, updated and removed
    Get-ChildItem release-manifests -Directory -ErrorAction SilentlyContinue | Where-Object Name -ne $version | ForEach-Object {
      $old = Join-Path $_.FullName "$rel\SHA256SUMS.json"
      if (Test-Path $old) {
        $prev = Join-Path $to "previous\$($_.Name)"
        New-Item -ItemType Directory -Force $prev | Out-Null
        Copy-Item $old $prev
      }
    }
    $keep = Join-Path "release-manifests\$version" $rel
    New-Item -ItemType Directory -Force $keep | Out-Null
    # Recognition only needs filenames and hashes. Omit per-asset builder diagnostics.
    $manifest = Get-Content $_.FullName -Raw | ConvertFrom-Json
    if ($manifest.packages) {
      $manifest.PSObject.Properties.Remove('packages')
      $manifest | ConvertTo-Json -Depth 12 | Set-Content (Join-Path $keep 'SHA256SUMS.json') -Encoding utf8NoBOM
    } else {
      Copy-Item $_.FullName $keep
    }
  }

# 3. the game version these mods were built for: the newest hot-update folder
if (-not $GameDir) {
  $keys = 'HKLM:\SOFTWARE\WOW6432Node', 'HKLM:\SOFTWARE', 'HKCU:\SOFTWARE' | ForEach-Object { "$_\Microsoft\Windows\CurrentVersion\Uninstall\SilverPalaceLauncherGlobal" }
  $GameDir = Join-Path (Get-ItemProperty $keys -ErrorAction SilentlyContinue | Select-Object -First 1).InstallLocation 'Silver Palace'
}
$builtFor = Get-ChildItem (Join-Path $GameDir 'SilverPalace\Saved\PersistentDownloadDir\Paks') -Directory |
  ForEach-Object { if ($_.Name -match '-(\d+\.\d+\.\d+\.\d+)-') { [version]$Matches[1] } } | Sort-Object | Select-Object -Last 1
@{ version = $version; builtFor = "$builtFor"; builtAt = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd') } |
  ConvertTo-Json | Set-Content (Join-Path $mods 'release.json') -Encoding utf8NoBOM
"mods built for Silver Palace $builtFor"

# 4. Windows installer
Push-Location app
npm run dist
if ($LASTEXITCODE) { throw 'electron-builder failed' }
Pop-Location

# 5. installer checksum
$installer = Get-Item -LiteralPath (Join-Path $dist 'Silver-Palace-Bureau-Setup.exe')
$sums = Join-Path $dist 'SHA256SUMS.txt'
"$((Get-FileHash $installer.FullName -Algorithm SHA256).Hash.ToLower())  $($installer.Name)" |
  Set-Content -LiteralPath $sums -Encoding utf8NoBOM
Get-Item -LiteralPath $installer.FullName, $sums | Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
