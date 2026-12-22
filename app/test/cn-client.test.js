"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { ATLAS, cnState, installCompanion, checklist, mapPrefs } = require("../src/main/cn-client");
const { prepare, change } = require("../src/main/cn-guide");
const { normalize } = require("../src/main/game-dir");
const { findLauncher } = require("../src/main/mod-session");
const source = path.resolve(__dirname, "../../extras/BureauCNCamera");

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
  const base = path.join(gameDir, "SilverPalace", "Binaries", "Win64", "ue4ss");
  const root = path.join(base, "Mods", "BureauCNCamera");
  const ctx = { gameDir, launcherExe, userDir, playing: true };
  const install = () => {
    fs.mkdirSync(base);
    fs.writeFileSync(path.join(base, "UE4SS.dll"), "");
    installCompanion(gameDir, source);
  };
  return { ctx, root, launcher, old, install };
}

test("CN registry location and parent folders prefer the current nested installation", t => {
  const { ctx, launcher, old } = fixture(t);
  for (const dir of [launcher, old, ctx.gameDir, ctx.userDir]) assert.equal(normalize(dir), ctx.gameDir);
  assert.equal(findLauncher(ctx.gameDir), ctx.launcherExe);
});

test("opt-in scripts require UE4SS, keep existing mods and start with every switch off", t => {
  const { ctx, root, install } = fixture(t);
  assert.throws(() => installCompanion(ctx.gameDir, source));
  assert.deepEqual(cnState(ctx).mods, {});
  assert.throws(() => cnState(ctx, "solidCharacters", true));
  assert.ok(!fs.existsSync(root));
  install();
  assert.ok(fs.existsSync(path.join(root, "enabled.txt")));
  assert.ok(!fs.existsSync(path.join(root, "..", "mods.txt")));
  assert.throws(() => installCompanion(ctx.gameDir, source));
  const mods = cnState(ctx).mods;
  assert.equal(Object.keys(mods).length, 6);
  assert.ok(Object.values(mods).every(m => !m.desired));
  for (const override of [{ launcherExe: "/SilverPalaceLauncherGlobal/Launcher.exe" }, { cn: false }, { gameDir: "" }]) {
    assert.equal(cnState({ ...ctx, ...override }, "cameraUnlock", true), null);
  }
  assert.equal(cnState(ctx, "solidCharacters", true).mods.cameraUnlock.desired, false);
  assert.equal(cnState(ctx, "cameraUnlock", true).mods.solidCharacters.desired, true);
  assert.equal(cnState(ctx, "muninCurl", true).mods.muninHair.desired, false);
  assert.equal(fs.readFileSync(path.join(root, "switches.txt"), "utf8"), "11\n");
  assert.equal(fs.readFileSync(path.join(root, "visuals.txt"), "utf8"), "0001\n");
  assert.throws(() => cnState(ctx, "../other", true));
  assert.throws(() => cnState(ctx, "muninHair", 1));
  assert.ok(!fs.existsSync(path.join(ctx.userDir, "staged.json")));
});

test("a heartbeat is only valid for the current switches and running game", t => {
  const { ctx, root, install } = fixture(t);
  install();
  const status = path.join(root, "status.txt");
  fs.writeFileSync(path.join(root, "visual-status.txt"), "1000 hidden off off off\n");
  assert.equal(cnState(ctx, "hideUid", true).mods.hideUid.state, "hidden");
  assert.equal(cnState(ctx, "hideUid", false).mods.hideUid.state, "pending");
  fs.writeFileSync(status, "11 restart sent\n");
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "pending");
  cnState(ctx, "cameraUnlock", true);
  assert.equal(cnState(ctx, "solidCharacters", true).mods.cameraUnlock.state, "restart");
  assert.equal(cnState(ctx).mods.solidCharacters.state, "sent");
  assert.equal(cnState({ ...ctx, playing:false }).mods.cameraUnlock.state, "idle");
  fs.utimesSync(status, 1, 1);
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "pending");
  fs.writeFileSync(status, "11 sent");
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "pending");
  fs.writeFileSync(status, "?? error error");
  const fresh = new Date(Date.now() - 100);
  fs.utimesSync(status, fresh, fresh);
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "error");
  const slightSkew = new Date(Date.now() + 500);
  fs.utimesSync(status, slightSkew, slightSkew);
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "error");
  const invalid = new Date(Date.now() + 5000);
  fs.utimesSync(status, invalid, invalid);
  assert.equal(cnState(ctx).mods.cameraUnlock.state, "pending");
});

test("CN map filters, checked items and pins survive other switches", t => {
  const { ctx } = fixture(t);
  const db = { points: [{ id:"A", tag:"chest_white", sub:"City", name:"Chest" }, { id:"B", tag:"chest_white", sub:"City", name:"Chest" }] };
  const prefs = prepare(db, { done:["A","A","missing"], pin:"B" });
  fs.mkdirSync(path.join(ctx.userDir, ATLAS));
  fs.writeFileSync(path.join(ctx.userDir, ATLAS, "atlas.json"), JSON.stringify(db));
  fs.writeFileSync(path.join(ctx.userDir, "cn-map.json"), JSON.stringify(prefs));
  assert.equal(cnState(ctx, "safeCode", false).mods.chestMarkers.desired, true);
  assert.equal(cnState(ctx, "coreMarker", false).mods.safeCode.desired, false);
  const saved = mapPrefs(ctx.userDir);
  assert.equal(saved.pin, "B");
  assert.equal(checklist(db, saved), "City\tChest\t1\t2");
  const next = change(db, saved, { key:"item", value:"B" });
  assert.equal(next.pin, "");
  assert.equal(checklist(db, next), "City\tChest\t0\t2");
  assert.throws(() => change(db, saved, { key:"item", value:"unknown" }));
});
