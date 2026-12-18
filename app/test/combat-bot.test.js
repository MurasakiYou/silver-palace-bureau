// npm test — Combat Assist follows its switch and F9, starts with the game, yields to Hilbert's Hotel.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const Settings = require("../src/main/settings");
const combatBot = require("../src/main/combat-bot");

// A stand-in for the elevated process: keep() only sees state() and start().
function fakeBot() {
  const bot = {
    st: { available: true, running: false, enabled: true, toggledAt: 0 },
    starts: 0,
    state: () => ({ ...bot.st }),
    start: async () => { bot.starts++; bot.st.running = true; bot.st.enabled = true; return bot.state(); },
  };
  return bot;
}

test("Combat Assist is off until switched on, and never starts while off", async () => {
  assert.strictEqual(Settings.DEFAULTS.combatEnabled, false);
  const s = Settings.open(path.join(os.tmpdir(), `bureau-missing-${process.pid}.json`));
  assert.strictEqual(s.data.combatEnabled, false);
  const bot = fakeBot();
  await combatBot("nowhere", "nowhere").keep({ ...Settings.DEFAULTS }, () => {}, { game: true, hilbert: false }, 1e6, bot);
  assert.strictEqual(bot.starts, 0);
});

test("starts with the game, yields to Hilbert's Hotel without turning off, and comes back after", async () => {
  const s = { ...Settings.DEFAULTS, combatEnabled: true };
  const save = (p) => Object.assign(s, p);
  const bot = fakeBot();
  const { keep } = combatBot("nowhere", "nowhere");
  let t = 1e6;

  await keep(s, save, { game: false, hilbert: false }, t, bot);
  assert.strictEqual(bot.starts, 0); // no game, nothing to do
  await keep(s, save, { game: true, hilbert: false }, t, bot);
  assert.strictEqual(bot.starts, 1); // ON at game start, nobody pressed anything

  bot.st.running = false; // hilbert:start stopped it
  for (let i = 0; i < 5; i++) { t += 60e3; await keep(s, save, { game: true, hilbert: true }, t, bot); }
  assert.strictEqual(bot.starts, 1); // stays out of the run
  assert.strictEqual(s.combatEnabled, true); // the yield is not an OFF

  t += 1e3;
  await keep(s, save, { game: true, hilbert: false }, t, bot);
  assert.strictEqual(bot.starts, 2); // run over: back ON
});

test("F9 OFF in game is saved, so the Bureau does not turn it back on behind the user's back", async () => {
  const s = { ...Settings.DEFAULTS, combatEnabled: true };
  const save = (p) => Object.assign(s, p);
  const bot = fakeBot();
  const { keep } = combatBot("nowhere", "nowhere");
  let t = 1e6;
  await keep(s, save, { game: true, hilbert: false }, t, bot);

  Object.assign(bot.st, { enabled: false, toggledAt: 1_765_000_000_000 }); // F9 -> OFF
  await keep(s, save, { game: true, hilbert: false }, (t += 1e3), bot);
  assert.strictEqual(s.combatEnabled, false);

  bot.st.running = false; // the process ends (game restart, Bureau restart...)
  await keep(s, save, { game: true, hilbert: false }, (t += 60e3), bot);
  assert.strictEqual(bot.starts, 1); // stays OFF

  bot.st.running = true; // still alive in another session: F9 -> ON again is adopted too
  Object.assign(bot.st, { enabled: true, toggledAt: 1_765_000_000_500 });
  await keep(s, save, { game: true, hilbert: false }, (t += 1e3), bot);
  assert.strictEqual(s.combatEnabled, true);

  // A Bureau OFF click: settings first, the process catches up a moment later. The stale
  // status (enabled, same toggledAt) must not flip the setting back.
  save({ combatEnabled: false });
  await keep(s, save, { game: true, hilbert: false }, (t += 1e3), bot);
  assert.strictEqual(s.combatEnabled, false);
});

test("a refused start (elevation) is not retried every second", async () => {
  const s = { ...Settings.DEFAULTS, combatEnabled: true };
  const bot = fakeBot();
  bot.start = async () => { bot.starts++; return { ...bot.state(), error: "elevation refused" }; };
  const { keep } = combatBot("nowhere", "nowhere");
  let t = 1e6;
  for (let i = 0; i < 120; i++) await keep(s, () => {}, { game: true, hilbert: false }, (t += 1e3), bot);
  assert.strictEqual(bot.starts, 1);
  await keep(s, () => {}, { game: true, hilbert: false }, (t += 10 * 60e3), bot);
  assert.strictEqual(bot.starts, 2);
});

test("state() reads ON/OFF, combat and the F9 stamp from status.json; setDesired() writes desired.txt", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "combat-"));
  const live = path.join(root, "combat");
  fs.mkdirSync(live, { recursive: true });
  fs.writeFileSync(path.join(live, "pid.txt"), String(process.pid)); // a live pid: counts as running
  fs.writeFileSync(path.join(live, "status.json"), JSON.stringify({
    state: "fighting", enabled: true, inCombat: true, toggledAt: 42, parries: 3, dodges: 1,
  }));
  try {
    const bot = combatBot(root, root);
    const st = bot.state();
    assert.deepStrictEqual([st.running, st.phase, st.enabled, st.inCombat, st.toggledAt, st.parries], [true, "fighting", true, true, 42, 3]);
    assert.strictEqual(bot.setDesired(false), true);
    assert.strictEqual(fs.readFileSync(path.join(live, "desired.txt"), "utf8"), "off");
    bot.setDesired(true);
    assert.strictEqual(fs.readFileSync(path.join(live, "desired.txt"), "utf8"), "on");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
