// Combat Assist (`helper.exe combat`, automation/tasks/combat.py): holds Basic Attack while a Casual Mode fight is on
// and answers Parry / Dodge prompts. Off by default; once switched on, the Bureau starts it with the game.
// Started elevated like the game (elevated.js); stops through a flag file so LMB is always released.
// ON/OFF without restarting: <state>/combat/desired.txt (`on` / `off`), which F9 in game rewrites too.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { startElevated } = require("./elevated");

module.exports = function combatBot(botDir, stateDir, log = () => {}) {
  const dir = path.join(stateDir, "combat");
  const exe = path.join(botDir, "helper.exe");
  const pidFile = path.join(dir, "pid.txt");
  const stopFile = path.join(dir, "stop");
  const statusFile = path.join(dir, "status.json");
  const desiredFile = path.join(dir, "desired.txt");
  const logFile = path.join(dir, "combat.log");

  const alive = (pid) => {
    try { process.kill(pid, 0); return true; } catch (e) { return e.code === "EPERM"; } // EPERM = elevated, alive
  };
  const readPid = () => {
    try { return Number(fs.readFileSync(pidFile, "utf8")) || 0; } catch { return 0; }
  };
  const running = () => { const pid = readPid(); return !!pid && alive(pid); };

  function readStatus() {
    try { return JSON.parse(fs.readFileSync(statusFile, "utf8")); } catch { return null; }
  }

  function lastLine() {
    try {
      const fd = fs.openSync(logFile, "r");
      const size = fs.fstatSync(fd).size, n = Math.min(size, 4096), buf = Buffer.alloc(n);
      fs.readSync(fd, buf, 0, n, size - n);
      fs.closeSync(fd);
      return buf.toString("utf8").trimEnd().split(/\r?\n/).pop() || "";
    } catch { return ""; }
  }

  function state() {
    const isRunning = running();
    const st = isRunning ? readStatus() : null;
    return {
      available: fs.existsSync(exe),
      running: isRunning,
      stopping: isRunning && fs.existsSync(stopFile),
      phase: st ? st.state : "off",
      enabled: !!(st && st.enabled),
      inCombat: !!(st && st.inCombat),
      toggledAt: st ? (st.toggledAt || 0) : 0,
      parries: st ? (st.parries || 0) : 0,
      dodges: st ? (st.dodges || 0) : 0,
      pauseReason: st ? (st.pauseReason || "") : "",
      last: lastLine(),
      logDir: dir,
    };
  }

  function setDesired(on) {
    try {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(`${desiredFile}.tmp`, on ? "on" : "off");
      fs.renameSync(`${desiredFile}.tmp`, desiredFile);
      return true;
    } catch (e) {
      log(`combat assist: desired.txt not written (${e.message})`);
      return false;
    }
  }

  function start(opts = {}) {
    if (running()) return Promise.resolve(state());
    fs.mkdirSync(dir, { recursive: true });
    fs.rmSync(stopFile, { force: true });
    setDesired(true);
    const args = ["combat", "--start-enabled", "--stop-file", stopFile, "--log-file", logFile];
    if (opts.parry === false) args.push("--no-parry");
    if (opts.dodge === false) args.push("--no-dodge");
    if (opts.lock === false) args.push("--no-lock");
    if (opts.background === false) args.push("--no-background");
    return startElevated(exe, args, (m) => log(`combat assist ${m}`)).then((pid) => {
      if (!pid) return { ...state(), error: "Could not start Combat Assist (Windows permission prompt declined?)" };
      fs.writeFileSync(pidFile, String(pid));
      log(`combat assist started (pid=${pid})`);
      return state();
    });
  }

  function stop() {
    if (running() && !fs.existsSync(stopFile)) {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(stopFile, "stop");
      log("combat assist stop requested");
    }
    return state();
  }

  const optsFrom = (s) => ({ parry: s.combatParry, dodge: s.combatDodge, lock: s.combatLock, background: s.combatBg });

  // Every second while the game runs (main.js): adopt an in-game F9 toggle into settings, stay out of
  // Hilbert's Hotel's way, and start Combat Assist when it should be ON but is not running (the game just
  // started, Hilbert's Hotel finished, an option restart). A declined start waits 10 minutes.
  const auto = { toggledAt: 0, nextTry: 0 };
  async function keep(s, save, { game, hilbert }, now = Date.now(), bot = { state, start }) {
    const st = bot.state();
    if (st.running && st.toggledAt > auto.toggledAt) {
      auto.toggledAt = st.toggledAt;
      if (st.enabled !== s.combatEnabled) {
        save({ combatEnabled: st.enabled });
        log(`combat assist: F9 turned it ${st.enabled ? "ON" : "OFF"}`);
      }
    }
    if (!game || hilbert || !s.combatEnabled || st.running || !st.available || now < auto.nextTry) return;
    auto.nextTry = now + 15e3;
    const r = await bot.start(optsFrom(s));
    if (r && r.error) auto.nextTry = now + 10 * 60e3;
  }

  // Option change: stop now, keep() starts it again with the new options once it has exited.
  function restart() {
    auto.nextTry = 0;
    return stop();
  }

  return { state, start, stop, restart, setDesired, keep, optsFrom };
};
