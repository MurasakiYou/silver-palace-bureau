<#
.SYNOPSIS
  Build a Silver Palace Bureau release: coffee-bot.exe, the staged mods, the installer, the portable zip,
  the manual-install zip and SHA256SUMS.txt, all in build\dist.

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

# 1. coffee-bot.exe (one folder, so antivirus has less to complain about than a self-extracting exe)
& .venv\Scripts\pyinstaller.exe --noconfirm --clean --log-level WARN --onedir --name coffee-bot `
  --paths $repo --add-data "$repo\automation\templates;templates" `
  --distpath build\pyi\dist --workpath build\pyi\work --specpath build\pyi scripts\coffee_bot_entry.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
Move-Item build\pyi\dist\coffee-bot (Join-Path $res 'bot')

# 2. mods: every <mod>\build (or <pack>\<variant>\build) the builders left in build\mods
$mods = Join-Path $res 'mods'
Get-ChildItem build\mods -Recurse -Filter SHA256SUMS.json |
  Where-Object { $_.Directory.Name -eq 'build' -and $_.FullName -notmatch '\\tmp' } | ForEach-Object {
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
    Copy-Item $_.FullName $keep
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

# 4. installer + portable zip
Push-Location app
npm run dist
if ($LASTEXITCODE) { throw 'electron-builder failed' }
Pop-Location

# 5. manual install: the mod files alone, for people who do not want the Bureau
$manual = Join-Path $repo 'build\manual'
Remove-Item $manual -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item $mods $manual -Recurse
Get-ChildItem $manual -Recurse -Filter SHA256SUMS.json | Remove-Item
Get-ChildItem $manual -Recurse -Directory -Filter previous | Remove-Item -Recurse -Force
Remove-Item (Join-Path $manual 'release.json')
Copy-Item docs\manual-install.txt (Join-Path $manual 'README.txt')
Compress-Archive -Path "$manual\*" -DestinationPath (Join-Path $dist "Silver-Palace-Bureau-mods-manual-install.zip") -Force

# 6. checksums
Get-ChildItem $dist -File -Include *.exe, *.zip -Recurse | Where-Object { $_.DirectoryName -eq $dist } | ForEach-Object {
  "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
} | Set-Content (Join-Path $dist 'SHA256SUMS.txt') -Encoding utf8NoBOM
Get-ChildItem $dist -File | Where-Object Extension -in '.exe', '.zip', '.txt' | Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
