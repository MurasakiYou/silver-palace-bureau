// Start/stop the Hilbert's Hotel runner (`helper.exe hilbert`, automation/tasks/hilbert.py), elevated like the game
// (elevated.js). Stops through a flag file so LMB and W are always released.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { startElevated } = require("./elevated");

// elevate: elevated.startElevated, replaceable in tests.
module.exports = function hilbertBot(botDir, stateDir, log = () => {}, elevate = startElevated) {
  const dir = path.join(stateDir, "hilbert");
  const exe = path.join(botDir, "helper.exe");
  const pidFile = path.join(dir, "pid.txt");
  const stopFile = path.join(dir, "stop");
  const statusFile = path.join(dir, "status.json");
  const watchFile = path.join(dir, "watch-now");
  const logFile = path.join(dir, "hilbert.log");

  const botRunning = require("./bot-running");
  const running = botRunning(dir);
  // From the click until the launcher answers (UAC prompt, then pid.txt): Combat Assist must not restart meanwhile.
  let starting = false;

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

  function canResume(st) {
    return st?.phase === "stopped" && st.resumable === true;
  }

  function diagnostics(enabled) {
    try {
      if (enabled === true) {
        fs.mkdirSync(dir, { recursive: true });
        fs.closeSync(fs.openSync(watchFile, "a"));
      } else if (enabled === false) {
        fs.rmSync(watchFile, { force: true });
      }
      return state();
    } catch (e) {
      return { ...state(), error: `Could not change navigation logging: ${e.message}` };
    }
  }

  function state() {
    const isRunning = running();
    const st = readStatus();
    const resumable = !starting && !isRunning && canResume(st);
    const s = isRunning || resumable || st?.phase === "complete" ? st : null;
    const fighting = isRunning && (s?.phase === "fighting" || s?.phase === "fighting_bg");
    const counts = fighting && s.enemies;
    const enemies = Array.isArray(counts) && counts.length === 2 && counts.every(Number.isInteger)
      && counts[0] >= 0 && counts[0] <= counts[1] && counts[1] > 0 ? counts : null;
    return {
      available: fs.existsSync(exe),
      running: isRunning,
      resumable,
      diagnostics: fs.existsSync(watchFile),
      starting: starting && !isRunning,
      stopping: isRunning && fs.existsSync(stopFile),
      phase: s ? s.phase : "off",
      detail: s ? (s.detail || "") : "",
      enemies,
      bossHealth: fighting && Number.isInteger(s.bossHealth) && s.bossHealth >= 0 && s.bossHealth <= 100 ? s.bossHealth : null,
      stalled: enemies !== null && s.stalled === true,
      roomsCleared: s ? (s.roomsCleared || 0) : 0,
      cardsPicked: s ? (s.cardsPicked || 0) : 0,
      parries: s ? (s.parries || 0) : 0,
      dodges: s ? (s.dodges || 0) : 0,
      itemsBought: s ? (s.itemsBought || 0) : 0,
      vouchers: s && Number.isFinite(s.vouchers) ? s.vouchers : null,
      progress: s ? (s.progress || "") : "",
      last: lastLine(),
      logDir: dir,
    };
  }

  function start(opts = {}) {
    if (running() || starting) return Promise.resolve(state());
    if (opts.resumeCurrent === true && !canResume(readStatus())) {
      return Promise.resolve({ ...state(), error: "No stopped stay to resume." });
    }
    fs.mkdirSync(dir, { recursive: true });
    fs.rmSync(stopFile, { force: true });
    const args = ["hilbert", "--stop-file", stopFile, "--log-file", logFile];
    if (opts.gameDir) args.push("--nav-file", path.join(opts.gameDir, "SilverPalace", "Saved", "LocalCache", "BureauHilbertNav.txt"));
    if (opts.resumeCurrent === true) args.push("--resume-current");
    if (opts.avoidElite === false) args.push("--allow-elite");
    if (opts.autoCheckout === false) args.push("--no-checkout");
    if (opts.autoShop === false) args.push("--skip-shop");
    if (opts.spendVitality === true) args.push("--spend-vitality");
    starting = true;
    let failure;
    return elevate(exe, args, (m) => log(`hilbert runner ${m}`), (err, stderr) => {
      failure = botRunning.startError("Hilbert's Hotel", err, stderr);
    }).then((pid) => {
      starting = false;
      if (!pid) return { ...state(), error: failure || "Could not start Hilbert's Hotel (Windows permission prompt declined?)" };
      fs.writeFileSync(pidFile, String(pid));
      log(`hilbert runner started (pid=${pid}, spendVitality=${opts.spendVitality === true})`);
      return state();
    });
  }

  function stop() {
    if (running() && !fs.existsSync(stopFile)) {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(stopFile, "stop");
      log("hilbert runner stop requested");
    }
    return state();
  }

  // Running, or launching (no pid.txt yet): Combat Assist stays out of the way either way.
  const busy = () => running() || starting;

  return { state, start, stop, busy, diagnostics };
};
