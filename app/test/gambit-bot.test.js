// npm test — starting, stopping and reading the Scarlet Gambit player.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const gambitBot = require("../src/main/gambit-bot");
const Settings = require("../src/main/settings");

test("Scarlet Gambit: legacy settings cannot enable Free Time spending; stop writes the stop file", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "gambit-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const file = path.join(root, "settings.json");
  fs.writeFileSync(file, JSON.stringify({ gambitClaim: true, hotkey: "F8" }));
  const { data } = Settings.open(file);
  assert.strictEqual(data.hotkey, "F8");
  assert.ok(!Object.hasOwn(data, "gambitClaim"));
  const live = path.join(root, "gambit"), calls = [];
  let pid = 0;
  const g = gambitBot(root, root, () => {}, async (_exe, args) => { calls.push(args); return pid; });
  assert.match((await g.start()).error, /Could not start/);
  assert.strictEqual(g.busy(), false);
  assert.ok(!calls[0].includes("--claim"));
  pid = process.pid;
  fs.writeFileSync(path.join(live, "stop"), "");
  assert.strictEqual((await g.start({ claim: true })).stopping, false); // an old stop file does not end the new run
  assert.deepStrictEqual(calls[1], ["gambit", "--live-dir", live]);
  fs.writeFileSync(path.join(live, "status.json"), JSON.stringify({ phase: "playing", detail: "Round 3/12", level: 105, wins: 2 }));
  const s = g.state();
  assert.deepStrictEqual([s.running, s.phase, s.level, s.wins, s.stopping], [true, "playing", 105, 2, false]);
  assert.strictEqual(g.stop().stopping, true);
});

test("an old Gambit pid reused by another process does not block a new run", { skip: process.platform !== "win32" }, t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "gambit-reuse-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const live = path.join(root, "gambit");
  fs.mkdirSync(live, { recursive: true });
  const file = path.join(live, "pid.txt");
  const bot = gambitBot(root, root);
  fs.writeFileSync(file, String(process.pid));
  assert.equal(bot.state().running, true);
  const earlier = new Date(Date.now() - (process.uptime() + 60) * 1000);
  fs.utimesSync(file, earlier, earlier);
  assert.equal(bot.state().running, false);
  bot.stop();
  assert.equal(fs.existsSync(path.join(live, "stop")), false);
});
