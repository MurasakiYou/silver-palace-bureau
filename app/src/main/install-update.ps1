param([string]$Exe, [string]$Name, [string]$Digest, [switch]$StageOnly)
$ErrorActionPreference = "Stop"
$env:PSModulePath = Join-Path $PSHOME 'Modules'
$root = Split-Path -Parent $Exe
$package = Join-Path $PSScriptRoot $Name
$stage = Join-Path $PSScriptRoot 'stage'
$backup = Join-Path $PSScriptRoot 'previous'
$portable = $Name.EndsWith('.zip')
if ((Get-FileHash -LiteralPath $package).Hash -ne $Digest) { throw 'Invalid update' }
if ($StageOnly) {
    if (!$portable) { exit 0 }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($package, $stage)
    if (!(Test-Path -LiteralPath (Join-Path $stage 'Silver Palace Bureau.exe'))) { throw 'Missing application' }
    New-Item -ItemType Directory -Path $backup | Out-Null
    exit 0
}
Start-Sleep -Milliseconds 500
$replaced = @()
try {
    if (!$portable) {
        $setup = Start-Process -FilePath $package -ArgumentList '/S','--updated','--force-run' -Wait -PassThru -WindowStyle Hidden
        if ($setup.ExitCode) { throw 'Installation failed' }
    } else {
        foreach ($item in Get-ChildItem -LiteralPath $stage -Force) {
            $target = Join-Path $root $item.Name
            if (Test-Path -LiteralPath $target) {
                Move-Item -LiteralPath $target -Destination $backup
            }
            $replaced += $item.Name
            Move-Item -LiteralPath $item.FullName -Destination $root
        }
        Start-Process -FilePath $Exe -WorkingDirectory $root
    }
} catch {
    $_ | Out-File (Join-Path $PSScriptRoot "failure.txt")
    [array]::Reverse($replaced)
    foreach ($entry in $replaced) {
        $target = Join-Path $root $entry
        $old = Join-Path $backup $entry
        if (Test-Path -LiteralPath $target) { Move-Item -LiteralPath $target -Destination $stage }
        if (Test-Path -LiteralPath $old) { Move-Item -LiteralPath $old -Destination $root }
    }
    if (Test-Path -LiteralPath $Exe) { Start-Process -FilePath $Exe -WorkingDirectory $root -ArgumentList '--update-failed' }
    exit 1
}
Remove-Item -LiteralPath $package
