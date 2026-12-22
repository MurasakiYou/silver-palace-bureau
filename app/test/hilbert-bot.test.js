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

test("starts the bundled helper.exe Hilbert command", async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  const calls = [];
  const h = hilbertBot(path.join(root, "bot"), root, () => {}, async (exe, args) => {
    calls.push({ exe, args });
    return 0;
  });
  try {
    await h.start({});
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].exe, path.join(root, "bot", "helper.exe"));
    assert.strictEqual(calls[0].args[0], "hilbert");
    assert.ok(!calls[0].args.includes("-m"));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("uses the source runner for Hilbert when its Python runtime is present", async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "hilbert-"));
  const botDir = path.join(root, "bot");
  const sourceRoot = path.join(botDir, "hilbert-source");
  const python = path.join(root, "python.exe");
  fs.mkdirSync(path.join(sourceRoot, "scripts"), { recursive: true });
  fs.writeFileSync(path.join(sourceRoot, "scripts", "run_task.py"), "");
  fs.writeFileSync(python, "");
  const previousPython = process.env.BUREAU_PYTHON;
  process.env.BUREAU_PYTHON = python;
  const calls = [];
  const h = hilbertBot(botDir, root, () => {}, async (exe, args) => {
    calls.push({ exe, args });
    return 0;
  });
  try {
    assert.strictEqual(h.state().available, true);
    await h.start({ autoShop: false });
    assert.strictEqual(calls[0].exe, python);
    assert.strictEqual(calls[0].args[0], "-B");
    assert.ok(calls[0].args.includes("hilbert"));
    assert.ok(calls[0].args.includes("--skip-shop"));
  } finally {
    if (previousPython === undefined) delete process.env.BUREAU_PYTHON;
    else process.env.BUREAU_PYTHON = previousPython;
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
