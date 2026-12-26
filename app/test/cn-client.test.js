"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { ATLAS, loadMap, checklist, mapPrefs } = require("../src/main/cn-client");
const { prepare, change } = require("../src/main/cn-guide");
const { normalize } = require("../src/main/game-dir");
const { findLauncher } = require("../src/main/mod-session");

function fixture(t) {
  const userDir = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-cn-"));
  t.after(() => fs.rmSync(userDir, { recursive: true, force: true }));
  const launcher = path.join(userDir, "SilverPalaceLauncherCN");
  const launcherExe = path.join(launcher, "Launcher.exe");
  const old = path.join(userDir, "Silver Palace");
  const gameDir = path.join(old, "SilverPalaceGames", "Silver Palace");
  fs.mkdirSync(launcher);
  fs.writeFileSync(launcherExe, "");
  for (const dir of [gameDir, old]) {
    const bin = path.join(dir, "SilverPalace", "Binaries", "Win64");
    fs.mkdirSync(bin, { recursive: true });
    fs.writeFileSync(path.join(bin, "SilverPalaceClient-Win64-Shipping.exe"), "");
  }
  return { ctx: {gameDir, launcherExe, userDir}, launcher, old };
}

test("CN registry location and parent folders prefer the current nested installation", t => {
  const { ctx, launcher, old } = fixture(t);
  for (const dir of [launcher, old, ctx.gameDir, ctx.userDir]) assert.equal(normalize(dir), ctx.gameDir);
  assert.equal(findLauncher(ctx.gameDir), ctx.launcherExe);
});

test("CN map filters, checked items and pins persist", t => {
  const { ctx } = fixture(t);
  const db = { points: [{ id:"A", tag:"chest_white", sub:"City", name:"Chest" }, { id:"B", tag:"chest_white", sub:"City", name:"Chest" }] };
  const prefs = prepare(db, { done:["A","A","missing"], pin:"B" });
  fs.mkdirSync(path.join(ctx.userDir, ATLAS));
  fs.writeFileSync(path.join(ctx.userDir, ATLAS, "atlas.json"), JSON.stringify(db));
  fs.writeFileSync(path.join(ctx.userDir, "cn-map.json"), JSON.stringify(prefs));
  assert.deepEqual(loadMap(ctx.userDir), db);
  const saved = mapPrefs(ctx.userDir);
  assert.equal(saved.pin, "B");
  assert.equal(checklist(db, saved), "City\tChest\t1\t2");
  const next = change(db, saved, { key:"item", value:"B" });
  assert.equal(next.pin, "");
  assert.equal(checklist(db, next), "City\tChest\t0\t2");
  assert.throws(() => change(db, saved, { key:"item", value:"unknown" }));
});
