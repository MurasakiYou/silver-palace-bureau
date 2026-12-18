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

test("switches only choose mods: the game folder is never written, and a pack loads the build for its features", async () => {
  const { nm, installed } = setup();
  for (const [id, on, want] of [
    ["muninHair", true, "ponytail"], ["muninCurl", true, "both"], ["muninHair", false, "nocurl"], ["muninCurl", false, ""],
  ]) {
    const res = await nm.setDesired(id, on);
    assert.ok(res.ok, res.error);
    assert.equal(res.state.mods[id].staged, on);
    const files = nm.getStagedFiles();
    assert.deepEqual(files.map((f) => fs.readFileSync(f.srcPath, "utf8")), want ? [want] : []);
    assert.equal(installed(), "");
  }
});

test("the choice survives a restart (staged.json)", async () => {
  const { modsDir, nm } = setup();
  await nm.setDesired("muninCurl", true);
  const again = new NativeMods(modsDir, () => {}, { gameDir: nm.gameDir, stateDir: path.dirname(nm.stagedFile), checkGameRunning: async () => false });
  const s = await again.getState();
  assert.deepEqual([s.mods.muninCurl.staged, s.mods.muninHair.staged, s.stagedCount], [true, false, 1]);
  assert.deepEqual(again.getStagedFiles().map((f) => f.modIds), [["muninCurl"]]);
});

test("during a session, live mods flip through a flag and other changes wait for the next session", async () => {
  const { modsDir, nm, game } = setup();
  writeBuild(path.join(modsDir, "chest-markers", "build"), { "m.pak": "markers" });
  writeBuild(path.join(modsDir, "hide-uid", "build"), { "u.pak": "uid" });
  await nm.setDesired("chestMarkers", true);
  nm.setActiveSessionMods(["chestMarkers"]);
  game.running = true;
  const flag = path.join(nm.gameDir, "SilverPalace", "Saved", "Bureau", "chestMarkers.off");
  let s = (await nm.setDesired("chestMarkers", false)).state;
  assert.ok(fs.existsSync(flag));
  assert.deepEqual([s.mods.chestMarkers.hidden, s.mods.chestMarkers.nextLaunch], [true, false]);
  s = (await nm.setDesired("chestMarkers", true)).state;
  assert.ok(!fs.existsSync(flag));
  s = (await nm.setDesired("hideUid", true)).state;
  assert.deepEqual([s.mods.hideUid.staged, s.mods.hideUid.activeInSession, s.mods.hideUid.nextLaunch], [true, false, true]);
  nm.setActiveSessionMods(null);
  assert.equal(nm._snapshot().mods.hideUid.nextLaunch, false);
});

test("files an older Bureau installed in Content/Paks are removed, unknown files are kept", async () => {
  const { modsDir, nm, game } = setup();
  writeBuild(path.join(modsDir, "munin-hair", "both", "build", "previous", "1.0.0"), { [FILE]: "old both" });
  fs.mkdirSync(nm.paksDir, { recursive: true });
  fs.writeFileSync(path.join(nm.paksDir, FILE), "old both");
  fs.writeFileSync(path.join(nm.paksDir, "other.pak"), "not ours");
  game.running = true;
  assert.equal((await nm.removeLegacy()).ok, false);
  game.running = false;
  assert.deepEqual(await nm.removeLegacy(), { ok: true, removed: 1 });
  assert.deepEqual(fs.readdirSync(nm.paksDir), ["other.pak"]);
});

test("the game version comes from its newest hot-update folder", async () => {
  const { modsDir, nm } = setup();
  const paks = path.join(nm.gameDir, "SilverPalace", "Saved", "PersistentDownloadDir", "Paks");
  for (const d of ["Base-1.0.1.8-Script_Release-001", "Audio-1.0.0.20-English-001", "Normal-1.0.1.10-x-001"]) fs.mkdirSync(path.join(paks, d), { recursive: true });
  fs.writeFileSync(path.join(modsDir, "release.json"), JSON.stringify({ builtFor: "1.0.1.8" }));
  const fresh = new NativeMods(modsDir, () => {}, { gameDir: nm.gameDir, checkGameRunning: async () => false });
  const s = await fresh.getState();
  assert.deepEqual([s.gameVersion, s.builtFor], ["1.0.1.10", "1.0.1.8"]);
  assert.ok(compareVersions("1.0.1.10", "1.0.1.9") > 0);
});

test("a picked folder is accepted at the launcher, game or inner level", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-"));
  const game = fakeGame(root);
  for (const pick of [root, game, path.join(game, "SilverPalace")]) assert.equal(normalize(pick), game);
  assert.equal(normalize(os.tmpdir()), "");
});
