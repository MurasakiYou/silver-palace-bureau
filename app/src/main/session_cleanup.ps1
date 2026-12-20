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

if ($state.active -ne $true -or $state.gameDir -ne $GameDir) { exit 0 }

$signature = Join-Path $bin 'Everlight\Configuration\Everlight.sig'
$mods = Join-Path $GameDir 'SilverPalace\Content\Paks\BureauMods'
$ownsLoader = !(Test-Path -LiteralPath $signature) -or ($state.deployedFiles | Where-Object {
    $_.path -eq $signature -and $_.sha256 -eq (Get-FileHash -LiteralPath $signature).Hash
})

foreach ($log in (Join-Path $bin 'Everlight\Everlight.log'), (Join-Path $bin 'Everlight.log')) {
    if ($ownsLoader -and $state.ownLog -and (Test-Path -LiteralPath $log)) {
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ArchiveLog) | Out-Null
            Copy-Item -LiteralPath $log -Destination $ArchiveLog -Force
            if ((Get-FileHash -LiteralPath $log).Hash -eq (Get-FileHash -LiteralPath $ArchiveLog).Hash) {
                Remove-Item -LiteralPath $log -Force
            }
        } catch { Write-Warning "Could not archive Everlight.log: $_" }
        break
    }
}

$targets = (Join-Path $bin 'Everlight\Configuration'), (Join-Path $bin 'Everlight'),
    (Join-Path $GameDir 'SilverPalace\Content\Paks\BureauMods')
$done = $false
for ($attempt = 1; $attempt -le 5 -and -not $done; $attempt++) {
    try {
        # Wrapper DLLs sit next to game files: remove only the ones whose hash the Bureau recorded.
        foreach ($f in @($state.deployedFiles)) {
            if (!$ownsLoader -and [IO.Path]::GetDirectoryName($f.path) -ne $mods) { continue }
            if ($f -and (Test-Path -LiteralPath $f.path) -and (Get-FileHash -Algorithm SHA256 -LiteralPath $f.path).Hash -eq $f.sha256) {
                Remove-Item -LiteralPath $f.path -Force
            }
        }
        foreach ($p in $targets) {
            if ($p -ne $mods -and (!$ownsLoader -or !($state.deployedFiles | Where-Object { $_.path.StartsWith("$p\") }))) { continue }
            if ([IO.Directory]::Exists($p) -and ![IO.Directory]::GetFileSystemEntries($p).Length) { [IO.Directory]::Delete($p) }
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
