"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { startElevated } = require("./elevated");

module.exports = function routineBot(botDir, stateDir, log, elevate = startElevated) {
  const dir = path.join(stateDir, "routine");
  const exe = path.join(botDir, "helper.exe");
  const botRunning = require("./bot-running");
  const running = botRunning(dir);
  const stopFile = path.join(dir, "stop");
  const status = path.join(dir, "status.json");
  let starting = false;

  function state() {
    let detail = "", outcome = null;
    try {
      const result = JSON.parse(fs.readFileSync(status, "utf8"));
      detail = result.detail;
      if (result.mode && detail) outcome = { mode: result.mode, at: fs.statSync(status).mtimeMs, detail };
    } catch {}
    return { available: fs.existsSync(exe), running: running(), starting, stopping: fs.existsSync(stopFile), detail, outcome };
  }

  async function start({ mode, target = "", quantity = 1 } = {}) {
    if (starting || running()) return state();
    if (mode === "curio" && !Object.hasOwn(require("./curio.json"), target)) {
      return { ...state(), detail: "Check the target and quantity" };
    }
    if (!["training", "craft", "curio", "rewards", "property"].includes(mode) ||
        !Number.isInteger(quantity) || quantity < 1 || quantity > 99 ||
        typeof target !== "string" || target.length > 100 || /["\\\x00-\x1f]/.test(target) ||
        (["training", "craft", "curio"].includes(mode) && !target.trim())) {
      return { ...state(), detail: "Check the target and quantity" };
    }
    starting = true;
    try {
      fs.mkdirSync(dir, { recursive: true });
      for (const file of [stopFile, status]) fs.rmSync(file, { force: true });
      const args = [mode, "--live-dir", dir, "--quantity", String(quantity)];
      if (target) args.push("--target=" + target.trim());
      let failure;
      const pid = await elevate(exe, args, log, (err, stderr) => {
        failure = botRunning.startError("Routine", err, stderr);
      });
      if (!Number.isSafeInteger(pid) || pid <= 0 || pid > 0xffffffff) return { ...state(), starting: false, detail: failure || "Routine failed" };
      fs.writeFileSync(path.join(dir, "pid.txt"), String(pid));
    } finally { starting = false; }
    return state();
  }

  function stop() {
    if (starting || running()) fs.writeFileSync(stopFile, "stop");
    return state();
  }

  return { state, start, stop, busy: () => starting || running() };
};
