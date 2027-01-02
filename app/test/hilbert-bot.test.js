// npm test — the Hilbert's Hotel card reads the runner's status file.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const hilbertBot = require("../src/main/hilbert-bot");

test("state() surfaces the runner's room progress, vouchers and items bought", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  const live = path.join(root, "hilbert");
  fs.mkdirSync(live, { recursive: true });
  fs.writeFileSync(path.join(live, "pid.txt"), String(process.pid)); // a live pid: the runner counts as running
  fs.writeFileSync(path.join(live, "status.json"), JSON.stringify({
    phase: "shop", detail: "Buying Venator Archer (504)", roomsCleared: 8, cardsPicked: 7, parries: 21, dodges: 2,
    itemsBought: 3, vouchers: 260, progress: "9/12",
  }));
  try {
    const s = hilbertBot(root, root).state();
    assert.strictEqual(s.running, true);
    assert.deepStrictEqual(
      [s.phase, s.progress, s.vouchers, s.itemsBought, s.roomsCleared, s.cardsPicked, s.parries, s.dodges],
      ["shop", "9/12", 260, 3, 8, 7, 21, 2],
    );
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("combat readings are bounded and cleared outside a fight", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  const live = path.join(root, "hilbert");
  fs.mkdirSync(live);
  fs.writeFileSync(path.join(live, "pid.txt"), String(process.pid));
  const runner = hilbertBot(root, root);
  function readings(phase, enemies, bossHealth, stalled = true) {
    fs.writeFileSync(path.join(live, "status.json"), JSON.stringify({ phase, enemies, bossHealth, stalled }));
    const s = runner.state();
    return [s.enemies, s.bossHealth, s.stalled];
  }
  try {
    assert.deepStrictEqual(readings("fighting", [3, 8], null), [[3, 8], null, true]);
    assert.deepStrictEqual(readings("fighting_bg", null, 65), [null, 65, false]);
    assert.deepStrictEqual(readings("fighting", [9, 8], 101), [null, null, false]);
    assert.deepStrictEqual(readings("fighting", ["0", 8], -1), [null, null, false]);
    assert.deepStrictEqual(readings("navigating", [3, 8], 65), [null, null, false]);
    fs.unlinkSync(path.join(live, "pid.txt"));
    assert.deepStrictEqual(readings("fighting", [3, 8], 65), [null, null, false]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("Spend Vitality is off by default and passed to the launcher only when on", async () => {
  const Settings = require("../src/main/settings");
  assert.strictEqual(Settings.DEFAULTS.hilbertSpendVitality, false);
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  const calls = [];
  const h = hilbertBot(root, root, () => {}, async (exe, args) => { calls.push(args); return 0; });
  try {
    await h.start({});
    await h.start({ spendVitality: true });
    assert.ok(!calls[0].includes("--spend-vitality"));
    assert.ok(calls[1].includes("--spend-vitality"));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("Combat Assist stays out while Hilbert's Hotel is still launching (UAC, no pid.txt yet)", async () => {
  const combatBot = require("../src/main/combat-bot");
  const Settings = require("../src/main/settings");
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  let finish = null;
  const h = hilbertBot(root, root, () => {}, () => new Promise((r) => { finish = r; }));
  const s = { ...Settings.DEFAULTS, combatEnabled: true }; // off by default in the public build
  const combat = { st: { available: true, running: false, enabled: true, toggledAt: 0 }, starts: 0 };
  combat.state = () => ({ ...combat.st });
  combat.start = async () => { combat.starts++; combat.st.running = true; return combat.state(); };
  const { keep } = combatBot("nowhere", root);
  try {
    const started = h.start({}); // hilbert:start stopped Combat Assist; the launcher waits on the UAC prompt
    assert.strictEqual(h.state().running, false);
    assert.strictEqual(h.state().starting, true);
    assert.strictEqual(h.busy(), true);
    await keep(s, (p) => Object.assign(s, p), { game: true, hilbert: h.busy() }, 1e6, combat);
    assert.strictEqual(combat.starts, 0); // the old bug: restarted 0.3 s after the click
    assert.strictEqual((await h.start({})).starting, true); // a second click starts no second launcher

    finish(0); // no run after all: Combat Assist comes back
    await started;
    assert.strictEqual(h.busy(), false);
    await keep(s, (p) => Object.assign(s, p), { game: true, hilbert: h.busy() }, 1e6 + 20e3, combat);
    assert.strictEqual(combat.starts, 1);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("resume is explicit and only available for an interrupted stay", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const dir = path.join(root, "hilbert");
  fs.mkdirSync(dir);
  const status = path.join(dir, "status.json");
  const calls = [];
  const h = hilbertBot(root, root, () => {}, async (_exe, args) => { calls.push(args); return 0; });
  for (const data of ["{", '{"phase":"stopped"}', '{"phase":"complete","resumable":true}']) {
    fs.writeFileSync(status, data);
    assert.strictEqual(h.state().resumable, false);
    assert.ok((await h.start({ resumeCurrent: true })).error);
  }
  assert.strictEqual(calls.length, 0);
  fs.writeFileSync(status, JSON.stringify({ phase: "stopped", resumable: true, progress: "9/12", spendVitality: true }));
  assert.strictEqual(h.state().resumable, true);
  assert.strictEqual(h.state().progress, "9/12");
  await h.start({ resumeCurrent: true });
  assert.ok(calls[0].includes("--resume-current"));
  assert.ok(!calls[0].includes("--spend-vitality"));
  assert.ok(h.state().resumable); // declining UAC kept the checkpoint
  await h.start();
  assert.ok(!calls[1].includes("--resume-current"));
  fs.writeFileSync(path.join(dir, "pid.txt"), String(process.pid));
  assert.strictEqual(h.state().resumable, false);
});

test("navigation diagnostics use the live watch-now flag and default to off", (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const h = hilbertBot(root, root);
  assert.strictEqual(h.state().diagnostics, false);
  assert.strictEqual(h.diagnostics("true").diagnostics, false);
  assert.strictEqual(h.diagnostics(true).diagnostics, true);
  assert.ok(fs.existsSync(path.join(root, "hilbert", "watch-now")));
  assert.strictEqual(hilbertBot(root, root).state().diagnostics, true);
  assert.strictEqual(h.diagnostics(false).diagnostics, false);
});

test("room guidance follows the selected game folder and launch errors include the reason", async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hotel test "));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const attempts = [];
  const runner = hilbertBot(root, root, () => {}, async (_exe, args, _log, onError) => {
    attempts.push(args);
    onError(null, "Permission denied");
    return 0;
  });
  const result = await runner.start({ gameDir: root });
  assert.equal(result.error, "Could not start Hilbert's Hotel: Permission denied");
  assert.ok(attempts[0].includes("--nav-file"));
  assert.equal(attempts[0][attempts[0].indexOf("--nav-file") + 1],
    path.join(root, "SilverPalace", "Saved", "LocalCache", "BureauHilbertNav.txt"));
  await runner.start({});
  assert.ok(!attempts[1].includes("--nav-file"));
});
