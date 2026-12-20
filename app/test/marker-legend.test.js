// npm test: the map legend's switches are independent, survive a session's live-flag cleanup, and reject bad input.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { legend, setCategory } = require("../src/main/marker-legend");
const { NativeMods } = require("../src/main/native-mods");

test("marker filters are independent and survive live session cleanup", (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-legend-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const game = path.join(root, "Silver Palace");
  fs.mkdirSync(path.join(game, "SilverPalace", "Binaries", "Win64"), { recursive: true });
  fs.writeFileSync(path.join(game, "SilverPalace", "Binaries", "Win64", "SilverPalaceClient-Win64-Shipping.exe"), "x");
  const dir = path.join(game, "SilverPalace", "Saved", "Bureau");
  const nm = new NativeMods(path.join(root, "mods"), () => {}, { gameDir: game, stateDir: root });
  const rows = () => legend(dir).flatMap((g) => g.rows);
  const keys = rows().map((row) => row.key);
  assert.equal(new Set(keys).size, 18);
  assert.ok(rows().every((row) => row.enabled));
  for (const key of keys) {
    setCategory(dir, key, false);
    assert.ok(fs.existsSync(path.join(dir, "marker_" + key + ".off")));
    nm.clearLiveFlags();
    assert.deepEqual(rows().filter((row) => !row.enabled).map((row) => row.key), [key]);
    setCategory(dir, key, true);
  }
  assert.ok(rows().every((row) => row.enabled));
  assert.throws(() => setCategory(dir, "../chestMarkers", false));
  assert.throws(() => setCategory(dir, "pins", "false"));
  assert.throws(() => setCategory(null, "pins", false)); // no game folder yet
  assert.ok(legend(null).flatMap((g) => g.rows).every((row) => row.enabled));
});
