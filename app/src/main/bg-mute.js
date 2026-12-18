// "Mute in background": mutes Silver Palace's audio sessions while another window has focus, through
// audio_mute.ps1 next to this file (Windows Core Audio, ISimpleAudioVolume, like the Volume Mixer; no game files or memory).
// Windows remembers an app's mute for its next launch, so the game must never be left muted: the helper unmutes
// when its stdin closes. libuv kills direct children with the Bureau (kill-on-close job) and PowerShell cannot run
// detached (no console), so powershell.exe runs as a grandchild through cmd /c: it outlives a Bureau crash and sees EOF.
"use strict";
const { spawn } = require("node:child_process");
const path = require("node:path");

const RETRY_MS = 2000; // the command reached no game audio session yet (still starting): ask again
const RESPAWN_MS = 60000;

// The Bureau's own overlay counts as the game, so Alt+D keeps its sound. No window and not minimized means the
// game is starting or closing: keep its sound then, so it never exits muted.
function gameFocused({ hwnd, fg, ownHwnd, minimized }) {
  return hwnd ? fg === hwnd || (!!ownHwnd && fg === ownHwnd) : !minimized;
}

function createBgMute(scriptDir, log = () => {}, opts = {}) {
  const script = path.join(scriptDir, "audio_mute.ps1");
  const ps = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
  const spawnHelper = opts.spawnHelper || (() => spawn(process.env.ComSpec || "cmd.exe",
    ["/d", "/s", "/c", `""${ps}" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "${script}"${opts.processName ? ` -ProcessName ${opts.processName}` : ""}"`],
    { windowsHide: true, windowsVerbatimArguments: true, stdio: ["pipe", "pipe", "pipe"] }));
  const now = opts.now || Date.now;
  let helper = null;
  let enabled = false;
  let want = null; // "mute" | "unmute": what the game should be now
  let done = null; // the last command that reached at least one game audio session
  let inflight = null;
  let waitUntil = 0;

  const state = () => ({ enabled, muted: want === "mute" });
  const changed = () => opts.onChange && opts.onChange(state());

  function gone(child, why) {
    if (child !== helper) return;
    helper = null;
    inflight = null;
    done = null;
    waitUntil = now() + RESPAWN_MS;
    log(`bg-mute: helper stopped (${why})`);
  }

  function reply(child, line) {
    if (child !== helper || !inflight) return;
    const m = /^ok (?:un)?muted=(\d+)/.exec(line);
    if (!m && !line.startsWith("error")) return; // "ready"
    if (m && Number(m[1]) > 0) done = inflight;
    else waitUntil = now() + RETRY_MS;
    if (!m) log(`bg-mute: ${line}`);
    inflight = null;
  }

  function start() {
    const child = spawnHelper();
    helper = child;
    let buf = "";
    child.stdin.on("error", () => {});
    child.on("error", (e) => gone(child, e.message));
    child.once("close", (code) => gone(child, `exit ${code}`));
    if (child.stderr) child.stderr.on("data", (t) => log(`bg-mute: ${String(t).trim()}`));
    child.stdout.on("data", (t) => {
      const lines = (buf + t).split(/\r?\n/);
      buf = lines.pop();
      for (const line of lines) reply(child, line.trim());
    });
    log("bg-mute: helper started");
  }

  function send(cmd) {
    inflight = cmd;
    helper.stdin.write(cmd + "\n");
  }

  // Unmute and let the helper go (it exits after "quit").
  function stop() {
    const was = want;
    want = done = inflight = null;
    waitUntil = 0;
    if (helper) {
      const child = helper;
      helper = null;
      child.stdin.write("unmute\nquit\n");
      child.stdin.end();
      log("bg-mute: unmuted and released");
    }
    if (was) changed();
  }

  // Every 350 ms (main.js). Sends a command only when the wanted state changes or has not reached the game yet.
  function sync({ enabled: on, gameRunning, focused }) {
    enabled = !!on;
    if (!enabled || !gameRunning) return stop();
    const next = focused ? "unmute" : "mute";
    if (next !== want) { want = next; changed(); }
    if (done === want || inflight || now() < waitUntil) return;
    if (!helper) start();
    send(want);
  }

  return { sync, stop, state };
}

module.exports = { createBgMute, gameFocused };
