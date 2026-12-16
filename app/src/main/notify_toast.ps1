<#
.SYNOPSIS
  Show a DPI-aware, Bureau-themed auto-dismissing desktop toast in the bottom-right corner
  above the taskbar. Never steals focus, never shows in Alt+Tab/taskbar, and closes after fading out.
#>
param(
    [string]$Title = "Silver Palace — The Bureau",
    [string]$Message = "Silver Palace closed. The Bureau has quit.",
    [int]$DurationMs = 4500,
    [string]$IconPng = "",
    [string]$LogFile = ""
)

$ErrorActionPreference = "Stop"
function Write-ToastEvent([string]$EventText) {
    if (!$LogFile) { return }
    try {
        $stamp = [DateTime]::UtcNow.ToString("o")
        [IO.File]::AppendAllText($LogFile, "$stamp notify pid=$PID $EventText`r`n")
    } catch {}
}
trap {
    Write-ToastEvent "failed at line $($_.InvocationInfo.ScriptLineNumber) ($($_.Exception.GetType().Name))"
    exit 1
}
Write-ToastEvent "started"
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

# Ensure WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW so the toast never steals focus or enters Alt+Tab
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BureauToastWin32 {
    public const int GWL_EXSTYLE = -20;
    public const int WS_EX_TOOLWINDOW = 0x00000080;
    public const int WS_EX_NOACTIVATE = 0x08000000;
    [DllImport("user32.dll", SetLastError = true)]
    public static extern int GetWindowLong(IntPtr hWnd, int nIndex);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
}
"@

$safeTitle = [System.Security.SecurityElement]::Escape($Title.ToUpperInvariant())
$safeMsg   = [System.Security.SecurityElement]::Escape($Message)

$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        Topmost="True"
        ShowInTaskbar="False"
        ShowActivated="False"
        ResizeMode="NoResize"
        SizeToContent="Height"
        Width="372"
        Opacity="0">
  <Border x:Name="Card"
          Margin="12"
          CornerRadius="6"
          Background="#F50D1422"
          BorderBrush="#B8C8AE7D"
          BorderThickness="1"
          ClipToBounds="True">
    <Border.Effect>
      <DropShadowEffect Color="#000000" BlurRadius="22" ShadowDepth="6" Opacity="0.55"/>
    </Border.Effect>
    <Grid>
      <Grid.RowDefinitions>
        <RowDefinition Height="2"/>
        <RowDefinition Height="Auto"/>
        <RowDefinition Height="2"/>
      </Grid.RowDefinitions>

      <!-- Subtle champagne-gold top hairline -->
      <Border Grid.Row="0">
        <Border.Background>
          <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
            <GradientStop Color="#00C8AE7D" Offset="0.0"/>
            <GradientStop Color="#E8D5B076" Offset="0.5"/>
            <GradientStop Color="#00C8AE7D" Offset="1.0"/>
          </LinearGradientBrush>
        </Border.Background>
      </Border>

      <!-- Content -->
      <Grid Grid.Row="1" Margin="16,13,16,14">
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="Auto"/>
          <ColumnDefinition Width="*"/>
        </Grid.ColumnDefinitions>

        <!-- Star crest badge -->
        <Border Grid.Column="0" Width="32" Height="32" CornerRadius="16"
                Background="#1EC8AE7D" BorderBrush="#66C8AE7D" BorderThickness="1"
                VerticalAlignment="Top" Margin="0,1,12,0">
          <Canvas Width="20" Height="20" HorizontalAlignment="Center" VerticalAlignment="Center">
            <Path Fill="#E2C896" Data="M 10,1 L 12.2,7.8 L 19,10 L 12.2,12.2 L 10,19 L 7.8,12.2 L 1,10 L 7.8,7.8 Z"/>
          </Canvas>
        </Border>

        <StackPanel Grid.Column="1" VerticalAlignment="Center">
          <TextBlock Text="$safeTitle"
                     Foreground="#D8BE8A"
                     FontFamily="Segoe UI Semibold"
                     FontSize="10.5"
                     Margin="0,0,0,4"/>
          <TextBlock Text="$safeMsg"
                     Foreground="#F1EDE4"
                     FontFamily="Segoe UI"
                     FontSize="13"
                     LineHeight="18.5"
                     TextWrapping="Wrap"/>
        </StackPanel>
      </Grid>

      <!-- Auto-dismiss progress bar -->
      <Border Grid.Row="2" Background="#1AC8AE7D" HorizontalAlignment="Stretch">
        <Border x:Name="ProgressBar" Height="2" HorizontalAlignment="Left" Width="348" Background="#C8AE7D"/>
      </Border>
    </Grid>
  </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader ([xml]$xaml)
$script:win = [Windows.Markup.XamlReader]::Load($reader)
$script:progress = $script:win.FindName("ProgressBar")
$script:duration = [Math]::Max(500, $DurationMs)

$script:win.Add_SourceInitialized({
    $helper = New-Object System.Windows.Interop.WindowInteropHelper($script:win)
    $style = [BureauToastWin32]::GetWindowLong($helper.Handle, [BureauToastWin32]::GWL_EXSTYLE)
    [void][BureauToastWin32]::SetWindowLong(
        $helper.Handle,
        [BureauToastWin32]::GWL_EXSTYLE,
        $style -bor [BureauToastWin32]::WS_EX_TOOLWINDOW -bor [BureauToastWin32]::WS_EX_NOACTIVATE
    )
})

$script:closing = $false
$script:startFadeOut = {
    if ($script:closing) { return }
    $script:closing = $true
    $fadeOut = New-Object System.Windows.Media.Animation.DoubleAnimation
    $fadeOut.To = 0.0
    $fadeOut.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(260))
    $fadeOut.Add_Completed({ $script:win.Close() })
    $script:win.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $fadeOut)
}

$script:win.Add_MouseLeftButtonUp({ & $script:startFadeOut })

$script:win.Add_Loaded({
    $work = [System.Windows.SystemParameters]::WorkArea
    $targetLeft = $work.Right - $script:win.ActualWidth - 10
    $targetTop  = $work.Bottom - $script:win.ActualHeight - 10
    $script:win.Left = $targetLeft
    $script:win.Top  = $targetTop + 14

    $ease = New-Object System.Windows.Media.Animation.CubicEase
    $ease.EasingMode = [System.Windows.Media.Animation.EasingMode]::EaseOut

    $fadeIn = New-Object System.Windows.Media.Animation.DoubleAnimation
    $fadeIn.From = 0.0; $fadeIn.To = 1.0
    $fadeIn.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(220))
    $fadeIn.Add_Completed({
        Write-ToastEvent "fade-in complete visible=$($script:win.IsVisible) opacity=$($script:win.Opacity)"
    })
    $script:win.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $fadeIn)

    $slideIn = New-Object System.Windows.Media.Animation.DoubleAnimation
    $slideIn.From = $targetTop + 14; $slideIn.To = $targetTop
    $slideIn.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(240))
    $slideIn.EasingFunction = $ease
    $script:win.BeginAnimation([System.Windows.Window]::TopProperty, $slideIn)

    if ($script:progress) {
        $barAnim = New-Object System.Windows.Media.Animation.DoubleAnimation
        $barAnim.From = 348.0; $barAnim.To = 0.0
        $barAnim.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds($script:duration))
        $script:progress.BeginAnimation([System.Windows.FrameworkElement]::WidthProperty, $barAnim)
    }

    $script:timer = New-Object System.Windows.Threading.DispatcherTimer
    $script:timer.Interval = [TimeSpan]::FromMilliseconds($script:duration)
    $script:timer.Add_Tick({
        $script:timer.Stop()
        & $script:startFadeOut
    })
    $script:timer.Start()
})

[void]$script:win.ShowDialog()
Write-ToastEvent "closed"
