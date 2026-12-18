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
