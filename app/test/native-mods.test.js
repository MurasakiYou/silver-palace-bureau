// npm test — mod installs on a fake mods folder and a fake Silver Palace folder.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { NativeMods, compareVersions } = require("../src/main/native-mods");
const { normalize } = require("../src/main/game-dir");

const FILE = "hair.ucas";
const sha = (s) => crypto.createHash("sha256").update(s).digest("hex");

function writeBuild(dir, files, extra = {}) {
  fs.mkdirSync(dir, { recursive: true });
  const manifest = { version: "v1", ...extra, files: {} };
  for (const [name, body] of Object.entries(files)) {
    fs.writeFileSync(path.join(dir, name), body);
    manifest.files[name] = { sha256: sha(body) };
  }
  fs.writeFileSync(path.join(dir, "SHA256SUMS.json"), JSON.stringify(manifest));
}

function fakeGame(root) {
  const game = path.join(root, "Silver Palace");
  const exe = path.join(game, "SilverPalace", "Binaries", "Win64", "SilverPalaceClient-Win64-Shipping.exe");
  fs.mkdirSync(path.dirname(exe), { recursive: true });
  fs.writeFileSync(exe, "");
  return game;
}

function setup() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-"));
  const modsDir = path.join(root, "mods");
  for (const v of ["ponytail", "nocurl", "both"]) writeBuild(path.join(modsDir, "munin-hair", v, "build"), { [FILE]: v }, { variant: v });
  const game = { running: false };
  const nm = new NativeMods(modsDir, () => {}, { gameDir: fakeGame(root), stateDir: path.join(root, "state"), checkGameRunning: async () => game.running });
  const dst = path.join(nm.paksDir, FILE);
  const installed = () => (fs.existsSync(dst) ? fs.readFileSync(dst, "utf8") : "");
  return { root, modsDir, nm, game, dst, installed };
}

test("each switch changes only its own feature", async () => {
  const { nm, installed } = setup();
  for (const [id, on, want] of [
    ["muninHair", true, "ponytail"], ["muninCurl", true, "both"], ["muninHair", false, "nocurl"],
    ["muninHair", true, "both"], ["muninCurl", false, "ponytail"], ["muninHair", false, ""],
  ]) {
    const res = await nm.setDesired(id, on);
    assert.ok(res.ok, res.error);
    assert.equal(installed(), want);
    assert.equal(res.state.mods[id].installed, on);
  }
});

test("queued switches combine when the game closes", async () => {
  const { nm, game, installed } = setup();
  await nm.setDesired("muninHair", true);
  game.running = true;
  await nm.setDesired("muninHair", false);
  const { state } = await nm.setDesired("muninCurl", true);
  nm.stopWatcher();
  assert.equal(installed(), "ponytail");
  assert.equal(state.pendingCount, 2);
  assert.equal(state.mods.muninHair.desired, false);
  game.running = false;
  const snap = await nm.flushPending();
  assert.equal(installed(), "nocurl");
  assert.equal(snap.pendingCount, 0);
});

test("unknown files are never removed", async () => {
  const { nm, dst, installed } = setup();
  fs.mkdirSync(path.dirname(dst), { recursive: true });
  fs.writeFileSync(dst, "someone else's");
  const res = await nm.setDesired("muninHair", false);
  assert.equal(res.ok, false);
  assert.equal(installed(), "someone else's");
});

test("a build from an older release keeps its switches on, and can be updated or removed", async () => {
  const { modsDir, nm, installed } = setup();
  await nm.setDesired("muninHair", true);
  const build = path.join(modsDir, "munin-hair", "ponytail", "build");
  const manifest = fs.readFileSync(path.join(build, "SHA256SUMS.json"));
  writeBuild(build, { [FILE]: "ponytail2" }, { version: "v2", variant: "ponytail" });
  fs.mkdirSync(path.join(build, "previous", "1.0.0"), { recursive: true });
  fs.writeFileSync(path.join(build, "previous", "1.0.0", "SHA256SUMS.json"), manifest);

  const { mods } = await nm.getState();
  assert.deepEqual([mods.muninHair.desired, mods.muninHair.installed, mods.muninHair.hashMismatch], [true, false, true]);
  assert.deepEqual([mods.muninCurl.desired, mods.muninCurl.hashMismatch], [false, false]);
  await nm.setDesired("muninCurl", true); // the old ponytail counts as on
  assert.equal(installed(), "both");
  fs.writeFileSync(path.join(nm.paksDir, FILE), "ponytail");
  await nm.setDesired("muninHair", true);
  assert.equal(installed(), "ponytail2");
  fs.writeFileSync(path.join(nm.paksDir, FILE), "ponytail");
  assert.ok((await nm.setDesired("muninHair", false)).ok);
  assert.equal(installed(), "");
});

test("mods from an older release are updated when the game is closed", async () => {
  const { modsDir, nm } = setup();
  const build = path.join(modsDir, "hide-uid", "build");
  writeBuild(build, { "h.pak": "old" });
  await nm.setDesired("hideUid", true);
  const old = fs.readFileSync(path.join(build, "SHA256SUMS.json"));
  writeBuild(build, { "h.pak": "new" }, { version: "v2" });
  fs.mkdirSync(path.join(build, "previous", "1.0.0"), { recursive: true });
  fs.writeFileSync(path.join(build, "previous", "1.0.0", "SHA256SUMS.json"), old);
  nm.queueUpdates();
  await nm.flushPending();
  assert.equal(fs.readFileSync(path.join(nm.paksDir, "h.pak"), "utf8"), "new");
  assert.equal((await nm.getState()).mods.hideUid.installed, true);
});

test("live mods hide and show in the running game through a flag in its Saved folder", async () => {
  const { modsDir, nm, game } = setup();
  writeBuild(path.join(modsDir, "chest-markers", "build"), { "m.pak": "v3" });
  const flag = path.join(nm.gameDir, "SilverPalace", "Saved", "Bureau", "chestMarkers.off");
  await nm.setDesired("chestMarkers", true);
  game.running = true;
  for (const on of [false, true]) {
    const { applied, state } = await nm.setDesired("chestMarkers", on);
    const m = state.mods.chestMarkers;
    assert.deepEqual([applied, m.installed, m.desired, m.hidden, m.pending], [true, true, on, !on, false]);
    assert.equal(fs.existsSync(flag), !on);
    assert.ok(fs.existsSync(path.join(nm.paksDir, "m.pak")));
  }
});

test("nothing is installed until the game folder is known", async () => {
  const { nm } = setup();
  nm.setGameDir("");
  const res = await nm.setDesired("muninHair", true);
  assert.equal(res.ok, false);
  assert.match(res.error, /folder/);
  assert.equal(res.state.gameFound, false);
});

test("the game version comes from its newest hot-update folder and is compared with the release", async () => {
  const { modsDir, nm } = setup();
  const paks = path.join(nm.gameDir, "SilverPalace", "Saved", "PersistentDownloadDir", "Paks");
  for (const d of ["Base-1.0.1.8-Script_Release-001", "Audio-1.0.0.20-English-001", "Normal-1.0.1.10-x-001"]) fs.mkdirSync(path.join(paks, d), { recursive: true });
  fs.writeFileSync(path.join(modsDir, "release.json"), JSON.stringify({ builtFor: "1.0.1.8" }));
  const fresh = new NativeMods(modsDir, () => {}, { gameDir: nm.gameDir, checkGameRunning: async () => false });
  const s = await fresh.getState();
  assert.deepEqual([s.gameVersion, s.builtFor, s.gameNewer], ["1.0.1.10", "1.0.1.8", true]);
  assert.ok(compareVersions("1.0.1.10", "1.0.1.9") > 0);
});

test("from game 1.0.1.9 mods can be switched off but not on (the game unloads them)", async () => {
  const { nm, installed } = setup();
  assert.equal((await nm.setDesired("muninHair", true)).ok, true); // no version folder yet: allowed
  assert.equal(installed(), "ponytail");
  fs.mkdirSync(path.join(nm.gameDir, "SilverPalace", "Saved", "PersistentDownloadDir", "Paks", "Base-1.0.1.9-Script_Release-001"), { recursive: true });
  const on = await nm.setDesired("muninCurl", true);
  assert.equal(on.ok, false);
  assert.match(on.error, /unload every mod/);
  assert.equal(on.state.modsBlocked, true);
  assert.equal((await nm.setDesired("muninHair", false)).ok, true);
  assert.equal(installed(), "");
});

test("a picked folder is accepted at the launcher, game or inner level", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-"));
  const game = fakeGame(root);
  for (const pick of [root, game, path.join(game, "SilverPalace")]) assert.equal(normalize(pick), game);
  assert.equal(normalize(os.tmpdir()), "");
});
