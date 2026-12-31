"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const vm = require("node:vm");
const routine = require("../src/main/routine-bot");

test("a paused Training result keeps its routine and timestamp across restarts", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "routine result "));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  fs.mkdirSync(path.join(dir, "routine"));
  const file = path.join(dir, "routine", "status.json");
  const detail = "Leave the current battle first";
  fs.writeFileSync(file, JSON.stringify({ detail }));
  assert.equal(routine(dir, dir, () => {}).state().outcome, null);
  fs.writeFileSync(file, JSON.stringify({ mode: "training", detail }));
  const expected = { mode: "training", detail, at: fs.statSync(file).mtimeMs };
  assert.deepEqual(routine(dir, dir, () => {}).state().outcome, expected);
  assert.deepEqual(routine(dir, dir, () => {}).state().outcome, expected);
});

test("shared routine launch, pending stop and PID tracking", async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "routine test "));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  let finish;
  const bot = routine(dir, dir, () => {}, (exe, args) => {
    assert.equal(exe, path.join(dir, "helper.exe"));
    assert.deepEqual(args, ["curio", "--live-dir", path.join(dir, "routine"), "--quantity", "2", "--target=Old Chains"]);
    return new Promise(resolve => { finish = resolve; });
  });
  const pending = bot.start({ mode: "curio", quantity: 2, target: "Old Chains" });
  assert.equal((await bot.start({ mode: "property" })).starting, true);
  bot.stop();
  finish(process.pid);
  assert.equal((await pending).running, true);
  assert.equal(bot.state().stopping, true);
});

test("invalid or empty requests never elevate", async () => {
  const bot = routine(".", ".", () => {}, () => assert.fail("unexpected launch"));
  for (const request of [{ mode: "bad" }, { mode: "craft" }, { mode: "curio", target: 'a"b' },
    { mode: "training", target: "1>20", quantity: -1 }]) {
    assert.equal((await bot.start(request)).detail, "Check the target and quantity");
  }
});

test("all 20 character kits have bilingual tips and complete skill levels", () => {
  const code = fs.readFileSync(path.join(__dirname, "../src/renderer/js/kits.js"), "utf8");
  const kits = vm.runInNewContext(code + "\nKITS");
  assert.equal(kits.length, 20);
  assert.equal(kits.flatMap(k => k.rows).length, 360);
  for (const k of kits) {
    assert.ok(k.name && k.cn && k.en && k.zh);
    for (const [name, cn, values] of k.rows) {
      assert.ok(name && cn && values.every(Boolean));
      assert.equal(values.length, 20);
    }
  }
});
