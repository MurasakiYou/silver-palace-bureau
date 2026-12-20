param([string]$Exe, [string]$Name, [string]$Digest, [switch]$StageOnly)
$ErrorActionPreference = "Stop"
$env:PSModulePath = Join-Path $PSHOME 'Modules'
$root = Split-Path -Parent $Exe
$package = Join-Path $PSScriptRoot $Name
if ((Get-FileHash -LiteralPath $package).Hash -ne $Digest) { throw 'Invalid update' }
if ($StageOnly) { exit 0 }
Start-Sleep -Milliseconds 500
try {
    $setup = Start-Process -FilePath $package -ArgumentList '/S','--updated','--force-run' -Wait -PassThru -WindowStyle Hidden
    if ($setup.ExitCode) { throw 'Installation failed' }
} catch {
    $_ | Out-File (Join-Path $PSScriptRoot "failure.txt")
    if (Test-Path -LiteralPath $Exe) { Start-Process -FilePath $Exe -WorkingDirectory $root -ArgumentList '--update-failed' }
    exit 1
}
Remove-Item -LiteralPath $package
