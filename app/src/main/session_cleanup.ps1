<#
.SYNOPSIS
  Cleans a Bureau mod session out of the game folder once Silver Palace exits.
  Started hidden and detached by the Bureau (mod-session.js handoffCleanupOnExit) when it quits
  while a modded session is still running.
.EXAMPLE
  powershell -File session_cleanup.ps1 -GameDir 'C:\Games\Silver Palace' `
    -StateFile session.json -ArchiveLog everlight.log
#>
param(
    [Parameter(Mandatory)][string]$GameDir,
    [Parameter(Mandatory)][string]$StateFile,
    [Parameter(Mandatory)][string]$ArchiveLog,
    [switch]$SkipWait
)
$ErrorActionPreference = 'Stop'

if (-not $SkipWait) {
    # Polling, not WaitForExit(): the elevated game process denies a handle to this one.
    while (Get-Process -Name 'SilverPalaceClient*' -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 2 }
    Start-Sleep -Seconds 1
}

$bin = Join-Path $GameDir 'SilverPalace\Binaries\Win64'
$state = if (Test-Path -LiteralPath $StateFile) { Get-Content -Raw -LiteralPath $StateFile | ConvertFrom-Json } else { $null }

foreach ($log in (Join-Path $bin 'Everlight\Everlight.log'), (Join-Path $bin 'Everlight.log')) {
    if (Test-Path -LiteralPath $log) {
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ArchiveLog) | Out-Null
            Copy-Item -LiteralPath $log -Destination $ArchiveLog -Force
        } catch { Write-Warning "Could not archive Everlight.log: $_" }
        break
    }
}

$targets = (Join-Path $bin 'Everlight'), (Join-Path $bin 'Everlight.log'), (Join-Path $bin 'CHKSUM'),
    (Join-Path $GameDir 'SilverPalace\Content\Paks\BureauMods')
$done = $false
for ($attempt = 1; $attempt -le 5 -and -not $done; $attempt++) {
    try {
        # Wrapper DLLs sit next to game files: remove only the ones whose hash the Bureau recorded.
        foreach ($f in @($state.deployedFiles)) {
            if ($f -and (Test-Path -LiteralPath $f.path) -and (Get-FileHash -Algorithm SHA256 -LiteralPath $f.path).Hash -eq $f.sha256) {
                Remove-Item -LiteralPath $f.path -Force
            }
        }
        foreach ($p in $targets) {
            if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
        }
        $done = $true
    } catch {
        Write-Warning "Cleanup attempt $attempt failed: $_"
        Start-Sleep -Seconds 1
    }
}
if (-not $done) { exit 1 }

if ($state) {
    $state.active = $false
    $state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $StateFile -Encoding utf8
}
Write-Output 'Mod session cleaned - game folder is stock.'
