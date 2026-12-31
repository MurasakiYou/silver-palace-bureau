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

test("overlapping launches and a rapid handoff restore exactly once, even inside startup cooldown", async () => {
  const root = path.join(os.tmpdir(), "combat-test-" + process.pid);
  const logs = [], c = combatBot(root, root, m => logs.push(m)), bot = fakeBot();
  const prefs = { combatEnabled: true };
  const tick = automation => c.keep(prefs, Object.assign.bind(null, prefs), { game: true, automation }, 100000, bot);
  let stops = 0;
  bot.stop = () => { stops++; bot.st.stopping = true; };
  await tick();
  const one = Promise.withResolvers(), two = Promise.withResolvers();
  const a = c.foreground("Coffeehouse", () => one.promise);
  const b = c.foreground("Scarlet Gambit", () => two.promise);
  await tick();
  one.resolve();
  await a;
  await tick();
  assert.equal(stops, 1);
  Object.assign(bot.st, { running: false, stopping: false });
  await tick();
  two.resolve();
  await b;
  for (const run of ["Scarlet Gambit", "Hilbert's Hotel", "Training"]) await tick(run);
  assert.equal(bot.starts, 1);
  await Promise.all([tick(), tick()]);
  assert.equal(bot.starts, 2);
  assert.equal(logs.filter(m => m.includes("suspended")).length, 1);
  assert.equal(logs.filter(m => m.includes("restored")).length, 1);
});

test("manual OFF beats stale stopping status, and game exit prevents resume", async () => {
  const root = "nowhere", c = combatBot(root, root), bot = fakeBot();
  const s = { combatEnabled: true }, save = p => Object.assign(s, p);
  bot.st.running = true;
  bot.stop = () => { bot.st.stopping = true; };
  await c.keep(s, save, { game: true, automation: "Coffeehouse" }, 1000, bot);
  s.combatEnabled = false;
  bot.st.toggledAt = 10;
  await c.keep(s, save, { game: true, automation: "Coffeehouse" }, 2000, bot);
  bot.st.running = false;
  await c.keep(s, save, { game: true }, 3000, bot);
  assert.equal(s.combatEnabled, false);
  s.combatEnabled = true;
  await c.keep(s, save, { game: false }, 4000, bot);
  assert.equal(bot.starts, 0);
});

test("daily Coffeehouse only suspends on a due launch and releases even on failure", async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "coffee-yield-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const c = combatBot(root, root);
  let launches = 0;
  const coffee = require("../src/main/coffee-bot")(root, root, () => {}, run => {
    launches++;
    return c.foreground("Coffeehouse", run);
  });
  const s = { coffeeDaily: true, coffeeTime: "08:00", combatEnabled: true };
  const bot = fakeBot();
  const daily = idle => coffee.daily(s, () => {}, idle, new Date(2026, 11, 31, 9), {
    running: () => false, lastLine: () => "", start: async floor => {
      assert.equal(floor, 0);
      assert.ok(c.blocked());
      await c.keep(s, () => {}, { game: true }, 1000, bot);
      throw Error("declined");
    },
  });
  await daily(299);
  assert.equal(launches, 0);
  await assert.rejects(daily(300), /declined/);
  assert.equal(launches, 1);
  assert.equal(bot.starts, 0);
  await c.keep(s, () => {}, { game: true }, 2000, bot);
  assert.equal(bot.starts, 1);
});

test("a late elevation result is stopped after suspension or game exit, without a second launch", async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "combat-late-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const dir = path.join(root, "combat");
  const gate = Promise.withResolvers();
  let calls = 0;
  const file = require.resolve("../src/main/combat-bot");
  const mod = {};
  require("node:vm").runInNewContext(fs.readFileSync(file, "utf8"), {
    module: mod, require(id) {
      if (id === "./elevated") return { startElevated: () => { calls++; return gate.promise; } };
      return require("node:module").createRequire(file)(id);
    },
  });
  const c = mod.exports(root, root);
  const first = c.start();
  assert.equal(c.start(), first);
  await c.foreground("Coffeehouse", async () => {});
  c.stop();
  gate.resolve(process.pid);
  assert.ok((await first).stopping);
  assert.ok(fs.existsSync(path.join(dir, "stop")));
  assert.equal(calls, 1);
});

test("scheduled Coffeehouse writes the real stop flag before launch and resumes after exit", async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "coffee-stop-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const dir = path.join(root, "combat");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "pid.txt"), String(process.pid));
  const c = combatBot(root, root);
  const coffee = require("../src/main/coffee-bot")(root, root, () => {}, run => c.foreground("Coffeehouse", run));
  const s = { coffeeDaily: true, coffeeTime: "08:00", combatEnabled: true };
  let running = false;
  const scheduled = { running: () => running, lastLine: () => "exit: done", start: async () => {
    assert.ok(c.state().stopping);
    running = true;
  } };
  const now = new Date(2026, 11, 31, 9);
  assert.ok(await coffee.daily(s, () => {}, 300, now, scheduled));
  const bot = fakeBot();
  await c.keep(s, () => {}, { game: true, automation: "Coffeehouse" }, 1000, bot);
  assert.equal(bot.starts, 0);
  running = false;
  await coffee.daily(s, p => Object.assign(s, p), 300, now, scheduled);
  await c.keep(s, () => {}, { game: true }, 2000, bot);
  assert.equal(bot.starts, 1);
  assert.equal(s.coffeeDay, "2026-12-31");
});
