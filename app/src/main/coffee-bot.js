// Start/stop the Coffeehouse bot (coffee-bot.exe, built from automation/tasks/coffee.py). The game runs
// elevated, so the bot must too: Start-Process -Verb RunAs (one Windows prompt, none if the Bureau itself
// runs as administrator). Stopping uses a flag file the bot checks before every action, so it exits
// cleanly and releases its keys; no elevated kill needed.
"use strict";

const { execFile } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const quote = (s) => String(s).replace(/'/g, "''");

module.exports = function coffeeBot(botDir, stateDir, log = () => {}) {
  const dir = path.join(stateDir, "coffee");
  const exe = path.join(botDir, "coffee-bot.exe");
  const pidFile = path.join(dir, "pid.txt");
  const stopFile = path.join(dir, "stop");
  const logFile = path.join(dir, "bot.log");

  const alive = (pid) => {
    try { process.kill(pid, 0); return true; } catch (e) { return e.code === "EPERM"; } // EPERM = elevated, alive
  };
  const readPid = () => {
    try { return Number(fs.readFileSync(pidFile, "utf8")) || 0; } catch { return 0; }
  };

  const running = () => { const pid = readPid(); return !!pid && alive(pid); };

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
    return { available: fs.existsSync(exe), running: running(), stopping: fs.existsSync(stopFile), last: lastLine(), logDir: dir };
  }

  function start(floor) {
    if (running()) return Promise.resolve(state());
    floor = Math.max(0, Math.min(300, Math.round(Number(floor) || 0)));
    fs.mkdirSync(dir, { recursive: true });
    fs.rmSync(stopFile, { force: true });
    const args = `--start-enabled --floor ${floor} --max-minutes 120 --stop-file "${stopFile}" --log-dir "${dir}"`;
    const ps = `$p = Start-Process -Verb RunAs -WindowStyle Hidden -PassThru -FilePath '${quote(exe)}' -WorkingDirectory '${quote(botDir)}' -ArgumentList '${quote(args)}'; $p.Id`;
    const powershell = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
    return new Promise((resolve) => {
      execFile(powershell, ["-NoProfile", "-NonInteractive", "-Command", ps], { windowsHide: true, timeout: 120000 }, (err, stdout, stderr) => {
        const pid = parseInt(stdout, 10);
        if (err || !pid) {
          log(`coffee bot start failed: ${(stderr || (err && err.message) || "no pid").trim()}`);
          return resolve({ ...state(), error: "Could not start the bot (Windows permission prompt declined?)" });
        }
        fs.writeFileSync(pidFile, String(pid));
        log(`coffee bot started (pid=${pid}, floor=${floor})`);
        resolve(state());
      });
    });
  }

  function stop() {
    if (running() && !fs.existsSync(stopFile)) {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(stopFile, "stop");
      log("coffee bot stop requested");
    }
    return state();
  }

  // Once a day: start when the PC has been idle for 5 minutes. A run that did not finish (login screen,
  // a cutscene...) is tried again, at most 3 times a day and 30 minutes apart.
  const auto = { day: "", tries: 0, at: 0, on: false };
  async function daily(s, save, idleSeconds, now = new Date(), bot = { running, lastLine, start }) {
    const day = now.toLocaleDateString("sv"), time = now.toTimeString().slice(0, 5); // 2026-12-31, 23:59
    if (auto.on && !bot.running()) {
      auto.on = false;
      if (/exit: done/.test(bot.lastLine())) save({ coffeeDay: auto.day });
    }
    if (!s.coffeeDaily || s.coffeeDay === day || time < s.coffeeTime || idleSeconds < 300 || bot.running()) return;
    if (auto.day !== day) Object.assign(auto, { day, tries: 0, at: 0 });
    if (auto.tries >= 3 || now - auto.at < 30 * 60e3) return;
    Object.assign(auto, { tries: auto.tries + 1, at: +now, on: true });
    log(`coffee bot: daily run, try ${auto.tries}`);
    await bot.start(0);
  }

  return { state, start, stop, daily };
};
