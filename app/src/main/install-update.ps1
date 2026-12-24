param(
    [string]$Exe, [string]$Name, [string]$Digest,
    [ValidatePattern('^\d{1,6}\.\d{1,6}\.\d{1,6}$')][string]$Version,
    [ValidateSet('en','zh')][string]$Language,
    [string]$LogFile, [int]$ParentId
)
$ErrorActionPreference = 'Stop'
$env:PSModulePath = Join-Path $PSHOME 'Modules'
if ((Split-Path -Leaf $PSCommandPath) -ne 'install.ps1' -or
    (Split-Path -Leaf $PSScriptRoot) -notlike 'bureau-update-*' -or
    $Name -ne 'Silver-Palace-Bureau-Setup.exe') { throw 'Invalid staging directory' }
$package = Join-Path $PSScriptRoot $Name
$ready = Join-Path $PSScriptRoot 'ready'
$cancel = Join-Path $PSScriptRoot 'cancel'
$go = Join-Path $PSScriptRoot 'go'
function Write-UpdateLog([string]$Message) {
    try {
        [IO.File]::AppendAllText($LogFile, "$([DateTime]::UtcNow.ToString('o')) Update $Version $Message`r`n")
    } catch {}
}
$zh = $Language -eq 'zh'
if ($zh) {
    $title = '白银城事务局'
    $steps = @("正在关闭$title…", "正在安装$title v$Version…", "正在重启$title…")
    $failure = '更新失败。请查看 bureau.log，或手动下载安装程序。'
    $timeout = '更新超时。请检查安装程序是否仍在运行。'
    $close = '关闭'
} else {
    $title = 'Silver Palace Bureau'
    $steps = @("Closing $title…", "Installing $title v$Version…", "Restarting $title…")
    $failure = 'Update failed. Check bureau.log or download the installer manually.'
    $timeout = 'Update timed out. Check whether the installer is still running.'
    $close = 'Close'
}

$code = 1
try {
    $parent = [Diagnostics.Process]::GetProcessById($ParentId)
    # Hold the verified file read-only until setup has started.
    $lock = [IO.File]::OpenRead($package)
    if ((Get-FileHash -InputStream $lock).Hash -ne $Digest) { throw 'Invalid update' }
    Add-Type -AssemblyName PresentationFramework
    [xml]$layout = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        Title="$title" WindowStyle="None" ResizeMode="NoResize" WindowStartupLocation="CenterScreen"
        Width="468" SizeToContent="Height" Background="#0D1422" FontFamily="Segoe UI, Microsoft YaHei UI"
        Foreground="#F4F1EA" UseLayoutRounding="True" Topmost="True">
  <Border BorderBrush="#C8AE7D" BorderThickness="1" Padding="26,22">
    <StackPanel>
      <DockPanel TextBlock.Foreground="#E3C994">
        <TextBlock Name="Clock" DockPanel.Dock="Right" FontSize="14" VerticalAlignment="Center"/>
        <TextBlock FontSize="18" FontWeight="SemiBold" Text="◇  $title"/>
      </DockPanel>
      <TextBlock Name="Status" Margin="0,20,0,14" FontSize="15" TextWrapping="Wrap"/>
      <ProgressBar Name="Bar" Height="5" IsIndeterminate="True" BorderThickness="0"
                   Foreground="#E3C994" Background="#313A49"/>
      <Button Name="Dismiss" Visibility="Collapsed" Content="$close" HorizontalAlignment="Right"
              Background="#E3C994" Foreground="#0D1422" BorderThickness="0" Padding="22,6"/>
    </StackPanel>
  </Border>
</Window>
"@
    $window = [Windows.Markup.XamlReader]::Load([Xml.XmlNodeReader]::new($layout))
    $status = $window.FindName('Status')
    $clock = $window.FindName('Clock')
    $dismiss = $window.FindName('Dismiss')
    $dismiss.Add_Click({ $window.Close() })
    $timer = [Windows.Threading.DispatcherTimer]::new()
    $timer.Interval = [TimeSpan]::FromMilliseconds(150)
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    $stage = 0
    function Set-Step([int]$Index) {
        $script:stage = $Index
        $status.Text = $steps[$Index]
        $elapsed.Restart()
        $clock.Text = "0$($Index+1) / 03    00:00"
        Write-UpdateLog "step $($Index+1)"
    }
    $window.Add_Closing({ param($sender,$eventArgs) $eventArgs.Cancel = $timer.IsEnabled })
    $timer.Add_Tick({
        try {
            $clock.Text = "0$($stage+1) / 03    " + $elapsed.Elapsed.ToString('mm\:ss')
            $seconds = $elapsed.Elapsed.TotalSeconds
            switch ($stage) {
                0 {
                    if ($seconds -gt 45) { throw [TimeoutException]::new('Bureau did not close') }
                    if (!$parent.HasExited) { return }
                    Set-Step 1
                    # Wait for setup itself, never its descendants. Relaunch explicitly.
                    $script:setup = Start-Process -FilePath $package -ArgumentList '/S','--updated' -WorkingDirectory $PSScriptRoot -PassThru -WindowStyle Hidden
                    $lock.Dispose()
                }
                1 {
                    if ($seconds -gt 900) { throw [TimeoutException]::new('Installer timed out') }
                    if (!$setup.HasExited) { return }
                    if ($setup.ExitCode -ne 0) { throw "Installer exit code $($setup.ExitCode)" }
                    Set-Step 2
                    $script:app = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path -Parent $Exe) -ArgumentList '--updated' -PassThru
                }
                2 {
                    if ($seconds -lt 1.5) { return }
                    if ($app.HasExited -and $app.ExitCode -ne 0) { throw "Restart exit code $($app.ExitCode)" }
                    $timer.Stop()
                    $script:code = 0
                    $window.Close()
                }
            }
        } catch {
            $timer.Stop()
            Write-UpdateLog "failed at line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)"
            $status.Text = if ($_.Exception -is [TimeoutException]) { $timeout } else { $failure }
            $window.FindName('Bar').Visibility = 'Collapsed'
            $dismiss.Visibility = 'Visible'
            $window.Topmost = $false
        }
    })
    [IO.File]::WriteAllText($ready, '')
    while (![IO.File]::Exists($go)) {
        if ([IO.File]::Exists($cancel)) { exit 0 }
        if ($elapsed.Elapsed.TotalSeconds -gt 60 -or ($parent.HasExited -and ![IO.File]::Exists($go))) { throw 'Update cancelled' }
        Start-Sleep -Milliseconds 50
    }
    Set-Step 0
    $timer.Start()
    [void]$window.ShowDialog()
} catch {
    Write-UpdateLog "failed at line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)"
} finally {
    if ($lock) { $lock.Dispose() }
    foreach ($item in @($package,$ready,$go,$cancel,$PSCommandPath)) {
        Remove-Item -LiteralPath $item -Force -ErrorAction SilentlyContinue
    }
    Set-Location -LiteralPath ([IO.Path]::GetTempPath())
    [Environment]::CurrentDirectory = [IO.Path]::GetTempPath()
    try { [IO.Directory]::Delete($PSScriptRoot) } catch {}
}
exit $code
