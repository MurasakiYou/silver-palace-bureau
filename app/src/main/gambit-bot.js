// Start/stop the Scarlet Gambit player (`helper.exe gambit`, automation/tasks/gambit.py), elevated like the game
// (elevated.js). Stops through a flag file.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { startElevated } = require("./elevated");

// elevate: elevated.startElevated, replaceable in tests.
module.exports = function gambitBot(botDir, stateDir, log = () => {}, elevate = startElevated) {
  const dir = path.join(stateDir, "gambit");
  const exe = path.join(botDir, "helper.exe");
  const pidFile = path.join(dir, "pid.txt");
  const stopFile = path.join(dir, "stop");
  const statusFile = path.join(dir, "status.json");
  let starting = false; // from the click until the Windows permission prompt is answered

  const running = () => {
    let pid = 0;
    try { pid = Number(fs.readFileSync(pidFile, "utf8")) || 0; } catch {}
    if (!pid) return false;
    try { process.kill(pid, 0); return true; } catch (e) { return e.code === "EPERM"; }
  };

  function state() {
    const on = running();
    let st = {};
    try { st = JSON.parse(fs.readFileSync(statusFile, "utf8")); } catch {}
    return {
      available: fs.existsSync(exe),
      running: on,
      starting: starting && !on,
      stopping: on && fs.existsSync(stopFile),
      phase: on ? st.phase || "starting" : "off",
      detail: st.detail || "",
      level: st.level || 0,
      wins: st.wins || 0,
      losses: st.losses || 0,
      logDir: dir,
    };
  }

  async function start(opts = {}) {
    if (running() || starting) return state();
    fs.mkdirSync(dir, { recursive: true });
    for (const f of [stopFile, statusFile]) fs.rmSync(f, { force: true });
    const args = ["gambit", "--live-dir", dir];
    if (opts.claim === true) args.push("--claim");
    starting = true;
    const pid = await elevate(exe, args, (m) => log(`gambit player ${m}`));
    starting = false;
    if (!pid) return { ...state(), error: "Could not start Scarlet Gambit (Windows permission prompt declined?)" };
    fs.writeFileSync(pidFile, String(pid));
    log(`gambit player started (pid=${pid}, claim=${opts.claim === true})`);
    return state();
  }

  function stop() {
    if (running() && !fs.existsSync(stopFile)) {
      fs.writeFileSync(stopFile, "stop");
      log("gambit player stop requested");
    }
    return state();
  }

  return { state, start, stop, busy: () => running() || starting };
};
