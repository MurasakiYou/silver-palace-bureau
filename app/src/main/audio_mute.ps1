# Mutes or unmutes one program's audio sessions on every active output device, the way the Volume Mixer
# does (Windows Core Audio, ISimpleAudioVolume). The Bureau's "Mute in background" runs it resident.
#   powershell -File audio_mute.ps1 -Once -Action status|mute|unmute [-ProcessName <name>]
#   resident (no -Once): prints "ready", then answers each stdin line mute / unmute / status / quit with one line:
#     ok muted=<sessions>, ok unmuted=<sessions>, ok sessions=<n> muted=<m> or error <message>.
# Resident mode unmutes what it muted before it exits, also when stdin closes (the Bureau quit or crashed):
# Windows remembers an app's mute for its next launch.
param(
  [string]$ProcessName = "SilverPalaceClient-Win64-Shipping",
  [switch]$Once,
  [ValidateSet("mute", "unmute", "status")][string]$Action = "status"
)
$ErrorActionPreference = "Stop"
$ProcessName = $ProcessName -replace '\.exe$', ''

# C# 5 syntax: Windows PowerShell 5.1 compiles it with the old csc.
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace BureauAudio {
  [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator {}

  [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDeviceEnumerator {
    void EnumAudioEndpoints(int dataFlow, int stateMask, out IMMDeviceCollection devices);
  }

  [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDeviceCollection {
    void GetCount(out int count);
    void Item(int index, out IMMDevice device);
  }

  [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDevice {
    void Activate(ref Guid iid, int clsCtx, IntPtr activationParams, [MarshalAs(UnmanagedType.IUnknown)] out object iface);
  }

  [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionManager2 {
    void GetAudioSessionControl(IntPtr sessionGuid, int flags, out IntPtr control);
    void GetSimpleAudioVolume(IntPtr sessionGuid, int flags, out IntPtr volume);
    void GetSessionEnumerator(out IAudioSessionEnumerator sessions);
  }

  [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionEnumerator {
    void GetCount(out int count);
    void GetSession(int index, out IAudioSessionControl2 session);
  }

  // Vtable order matters: the IAudioSessionControl methods come first and are never called here.
  [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionControl2 {
    [PreserveSig] int GetState(out int state);
    [PreserveSig] int GetDisplayName(out IntPtr name);
    [PreserveSig] int SetDisplayName(IntPtr name, IntPtr context);
    [PreserveSig] int GetIconPath(out IntPtr path);
    [PreserveSig] int SetIconPath(IntPtr path, IntPtr context);
    [PreserveSig] int GetGroupingParam(out Guid group);
    [PreserveSig] int SetGroupingParam(IntPtr group, IntPtr context);
    [PreserveSig] int RegisterAudioSessionNotification(IntPtr client);
    [PreserveSig] int UnregisterAudioSessionNotification(IntPtr client);
    [PreserveSig] int GetSessionIdentifier(out IntPtr id);
    [PreserveSig] int GetSessionInstanceIdentifier(out IntPtr id);
    [PreserveSig] int GetProcessId(out int pid);
  }

  [ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ISimpleAudioVolume {
    void SetMasterVolume(float level, ref Guid context);
    void GetMasterVolume(out float level);
    void SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, ref Guid context);
    void GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
  }

  public static class Sessions {
    // action 0 = read, 1 = mute, 2 = unmute. Returns { sessions of these pids, of which muted }.
    public static int[] Run(int[] pids, int action) {
      int sessions = 0, muted = 0;
      var wanted = new HashSet<int>(pids);
      if (wanted.Count == 0) return new int[] { 0, 0 };
      var devices = default(IMMDeviceCollection);
      ((IMMDeviceEnumerator)new MMDeviceEnumerator()).EnumAudioEndpoints(0, 1, out devices); // eRender, DEVICE_STATE_ACTIVE
      int deviceCount;
      devices.GetCount(out deviceCount);
      var iid = typeof(IAudioSessionManager2).GUID;
      for (int d = 0; d < deviceCount; d++) {
        IMMDevice device;
        object manager;
        IAudioSessionEnumerator list;
        int count;
        devices.Item(d, out device);
        device.Activate(ref iid, 0x17, IntPtr.Zero, out manager); // CLSCTX_ALL
        ((IAudioSessionManager2)manager).GetSessionEnumerator(out list);
        list.GetCount(out count);
        for (int i = 0; i < count; i++) {
          IAudioSessionControl2 session;
          int pid;
          list.GetSession(i, out session);
          if (session.GetProcessId(out pid) < 0 || !wanted.Contains(pid)) continue;
          var volume = (ISimpleAudioVolume)session;
          var context = Guid.Empty;
          bool isMuted;
          if (action != 0) volume.SetMute(action == 1, ref context);
          volume.GetMute(out isMuted);
          sessions++;
          if (isMuted) muted++;
        }
      }
      return new int[] { sessions, muted };
    }
  }
}
'@

function Invoke-Audio([string]$cmd) {
  $ids = [int[]]@(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | ForEach-Object Id)
  $r = [BureauAudio.Sessions]::Run($ids, @{ status = 0; mute = 1; unmute = 2 }[$cmd])
  if ($cmd -eq "status") { "ok sessions=$($r[0]) muted=$($r[1])" } else { "ok ${cmd}d=$($r[0])" }
}

if ($Once) {
  Invoke-Audio $Action
  exit 0
}

$muted = $false
try {
  [Console]::Out.WriteLine("ready")
  while ($null -ne ($line = [Console]::In.ReadLine())) {
    $cmd = $line.Trim().ToLowerInvariant()
    if ($cmd -eq "quit") { break }
    if ($cmd -notin "mute", "unmute", "status") { [Console]::Out.WriteLine("error unknown command: $cmd"); continue }
    try {
      if ($cmd -eq "mute") { $muted = $true }
      [Console]::Out.WriteLine((Invoke-Audio $cmd))
      if ($cmd -eq "unmute") { $muted = $false }
    } catch {
      [Console]::Out.WriteLine("error $($_.Exception.Message -replace '\s+', ' ')")
    }
  }
} finally {
  if ($muted) { try { $null = Invoke-Audio "unmute" } catch {} }
}
