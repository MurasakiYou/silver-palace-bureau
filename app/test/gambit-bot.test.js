// npm test — starting, stopping and reading the Scarlet Gambit player.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const gambitBot = require("../src/main/gambit-bot");
const Settings = require("../src/main/settings");

test("Scarlet Gambit: Free Time is spent only when the switch is on; stop writes the stop file", async (t) => {
  assert.strictEqual(Settings.DEFAULTS.gambitClaim, false);
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "gambit-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const live = path.join(root, "gambit"), calls = [];
  let pid = 0;
  const g = gambitBot(root, root, () => {}, async (_exe, args) => { calls.push(args); return pid; });
  assert.match((await g.start()).error, /Could not start/);
  assert.strictEqual(g.busy(), false);
  assert.ok(!calls[0].includes("--claim"));
  pid = process.pid;
  fs.writeFileSync(path.join(live, "stop"), "");
  assert.strictEqual((await g.start({ claim: true })).stopping, false); // an old stop file does not end the new run
  assert.deepStrictEqual(calls[1], ["gambit", "--live-dir", live, "--claim"]);
  fs.writeFileSync(path.join(live, "status.json"), JSON.stringify({ phase: "playing", detail: "Round 3/12", level: 105, wins: 2 }));
  const s = g.state();
  assert.deepStrictEqual([s.running, s.phase, s.level, s.wins, s.stopping], [true, "playing", 105, 2, false]);
  assert.strictEqual(g.stop().stopping, true);
});
