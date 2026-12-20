// npm test — mod sessions on a fake game folder and launcher, with fake Everlight downloads.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { NativeMods } = require("../src/main/native-mods");
const { ModSession, EVERLIGHT, bureauSig, CLEANED } = require("../src/main/mod-session");

const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");
const SIG = ["[Everlight]", "Schema = 4", "Folder = AuroraMods", "Debug  = false", "", "[Target:SP_PakScan]", "Offset  = 0x24"].join("\n");
const FAKE = {
  "Everlight.asi": "asi",
  "Configurations/Everlight.sig": SIG,
  "Wrappers/dbghelp.dll": "wrapper dbghelp.dll",
  "Wrappers/winhttp.dll": "wrapper winhttp.dll",
  "Wrappers/winmm.dll": "wrapper winmm.dll",
};
const PIN = { source: "test", commit: "f".repeat(40), files: Object.fromEntries(Object.entries(FAKE).map(([k, v]) => [k, sha(v)])) };

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}

function listFiles(dir) {
  return fs.readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile())
    .map((e) => path.relative(dir, path.join(e.parentPath ?? e.path, e.name)))
    .sort();
}

function setup() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-session-"));
  const gameDir = path.join(root, "Launcher", "Silver Palace");
  const bin = path.join(gameDir, "SilverPalace", "Binaries", "Win64");
  write(path.join(bin, "SilverPalaceClient-Win64-Shipping.exe"), "exe 1.0.1.11");
  write(path.join(gameDir, "SilverPalace", "Content", "Paks", "pakchunk0-Project-WindowsClient.pak"), "stock");
  write(path.join(root, "Launcher", "Launcher.exe"), "launcher");
  const modsDir = path.join(root, "mods");
  write(path.join(modsDir, "chest-markers", "build", "m.pak"), "markers");
  write(path.join(modsDir, "chest-markers", "build", "SHA256SUMS.json"), JSON.stringify({ files: { "m.pak": { sha256: sha("markers") } } }));
  const stateDir = path.join(root, "state");

  const env = { game: false, launcher: false, spawned: [], waiters: [], notices: [], downloads: 0 };
  const nm = new NativeMods(modsDir, () => {}, { gameDir, stateDir, checkGameRunning: async () => env.game });
  const ms = new ModSession(stateDir, nm, () => {}, {
    everlight: PIN,
    trustedExe: sha("exe 1.0.1.11"),
    download: async (url) => { env.downloads++; return Buffer.from(FAKE[url.split("/Bin/sp/")[1]]); },
    checkGameRunning: async () => env.game,
    checkLauncherRunning: async () => env.launcher,
    spawnLauncher: async (exe) => { env.spawned.push(exe); },
    spawnCleanupWaiter: (args) => env.waiters.push(args),
    onNotice: (msg) => env.notices.push(msg),
    pollMs: 1e9, // ticks are driven by hand
    launcherGraceMs: 30,
    retryDelayMs: 1,
  });
  return { root, gameDir, bin, stateDir, env, nm, ms, stock: listFiles(gameDir) };
}

test("a modded session downloads Everlight once, deploys, and leaves a stock game folder on exit", async () => {
  const { root, gameDir, bin, stateDir, env, nm, ms, stock } = setup();
  await nm.setDesired("chestMarkers", true);
  const res = await ms.launchModded();
  assert.ok(res.ok, res.error);
  assert.deepEqual([res.modCount, ms.phase, env.downloads], [1, "waiting_launcher", 5]);
  assert.deepEqual(env.spawned, [path.join(root, "Launcher", "Launcher.exe")]);
  const read = (rel) => fs.readFileSync(path.join(gameDir, rel), "utf8");
  assert.equal(read("SilverPalace/Content/Paks/BureauMods/m.pak"), "markers");
  assert.equal(read("dbghelp.dll"), "wrapper dbghelp.dll");
  assert.equal(read("SilverPalace/Binaries/Win64/dbghelp.dll"), "wrapper dbghelp.dll");
  assert.match(read("SilverPalace/Binaries/Win64/Everlight/Configuration/Everlight.sig"), /^Folder = BureauMods$/m);
  assert.match(read("SilverPalace/Binaries/Win64/Everlight/Configuration/Everlight.cfg"), /third_party_modules = false/);
  assert.equal(nm._snapshot().mods.chestMarkers.activeInSession, true);

  env.game = true;
  await ms._tick();
  assert.equal(ms.phase, "active_modded");
  write(path.join(bin, "Everlight", "Everlight.log"), "hid BureauMods");
  env.game = false;
  await ms._tick();
  assert.equal(ms.phase, "idle");
  assert.deepEqual(listFiles(gameDir), stock);
  assert.equal(fs.readFileSync(path.join(stateDir, "logs", "everlight.log"), "utf8"), "hid BureauMods");
  assert.deepEqual(env.notices, [CLEANED]);
  assert.equal(nm._snapshot().sessionActive, false);

  await ms.launchModded(); // the cache is reused
  assert.equal(env.downloads, 5);
});

test("a download that fails its hash check keeps nothing and touches no game file", async () => {
  const { gameDir, env, nm, ms, stock } = setup();
  ms.download = async () => Buffer.from("tampered");
  await nm.setDesired("chestMarkers", true);
  const res = await ms.launchModded();
  assert.equal(res.ok, false);
  assert.match(res.error, /failed its check/);
  assert.deepEqual([listFiles(gameDir), env.spawned.length, ms.getState().everlight.ready, ms.phase], [stock, 0, false, "idle"]);
});

test("an updated game exe blocks the modded launch; Standard Launch still works", async () => {
  const { gameDir, bin, env, nm, ms, stock } = setup();
  write(path.join(bin, "SilverPalaceClient-Win64-Shipping.exe"), "exe 1.0.1.12");
  await nm.setDesired("chestMarkers", true);
  const res = await ms.launchModded();
  assert.deepEqual([res.ok, res.exeMismatch, ms.getState().exeMismatch, env.downloads], [false, true, true, 0]);
  assert.deepEqual(listFiles(gameDir), stock);
  assert.ok((await ms.launchVanilla()).ok);
  assert.deepEqual([env.spawned.length, ms.getState().exeMismatch], [1, false]);
});

test("no chosen mods starts the standard game and deploys nothing", async () => {
  const { gameDir, env, ms, stock } = setup();
  const res = await ms.launchModded();
  assert.deepEqual([res.ok, res.vanilla, env.downloads, env.spawned.length], [true, true, 0, 1]);
  assert.deepEqual(listFiles(gameDir), stock);
});

test("closing the launcher before the game starts restores the folder after a grace period", async () => {
  const { gameDir, env, nm, ms, stock } = setup();
  await nm.setDesired("chestMarkers", true);
  await ms.launchModded();
  env.launcher = true;
  await ms._tick();
  env.launcher = false;
  await ms._tick();
  assert.equal(ms.phase, "waiting_launcher");
  await new Promise((r) => setTimeout(r, 40));
  await ms._tick();
  assert.equal(ms.phase, "idle");
  assert.deepEqual(listFiles(gameDir), stock);
});

test("Bureau start cleans after a crashed session and adopts one that still runs", async () => {
  const { gameDir, env, nm, ms, stock } = setup();
  await nm.setDesired("chestMarkers", true);
  await ms.launchModded();
  ms._stopTimer();
  ms.phase = "idle"; // as after a crash
  env.game = true;
  assert.deepEqual(await ms.recoverStale(), { ok: true, adopted: true });
  assert.equal(ms.phase, "active_modded");
  ms._stopTimer();
  ms.phase = "idle";
  env.game = false;
  assert.ok((await ms.recoverStale()).ok);
  assert.deepEqual(listFiles(gameDir), stock);
});

test("a wrapper DLL that is not Everlight's is never overwritten or removed", async () => {
  const { gameDir, nm, ms } = setup();
  write(path.join(gameDir, "dbghelp.dll"), "someone else's");
  await nm.setDesired("chestMarkers", true);
  const res = await ms.launchModded();
  assert.equal(res.ok, false);
  assert.match(res.error, /not Everlight's/);
  await ms.cleanup();
  assert.equal(fs.readFileSync(path.join(gameDir, "dbghelp.dll"), "utf8"), "someone else's");
});

test("quitting the Bureau mid-session hands cleanup to the background waiter", async () => {
  const { env, nm, ms, gameDir } = setup();
  await nm.setDesired("chestMarkers", true);
  await ms.launchModded();
  assert.equal(ms.handoffCleanupOnExit(), true);
  assert.equal(env.waiters[0][1], gameDir);
});

test("session_cleanup.ps1 -SkipWait restores a stock game folder", { skip: process.platform !== "win32" }, async () => {
  const { gameDir, stateDir, nm, ms, stock } = setup();
  await nm.setDesired("chestMarkers", true);
  await ms.launchModded();
  ms._stopTimer();
  const script = path.join(__dirname, "..", "src", "main", "session_cleanup.ps1");
  const ps = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
  execFileSync(ps, ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-GameDir", gameDir,
    "-StateFile", ms.stateFile, "-ArchiveLog", path.join(stateDir, "logs", "everlight.log"), "-SkipWait"], { windowsHide: true });
  assert.deepEqual(listFiles(gameDir), stock);
  assert.equal(JSON.parse(fs.readFileSync(ms.stateFile, "utf8").replace(/^\uFEFF/, "")).active, false);
});

test("Everlight.sig rewrite keeps line endings and adds missing keys", () => {
  assert.equal(bureauSig("[Everlight]\r\nSchema = 4\r\n"), "[Everlight]\r\nDebug = true\r\nFolder = BureauMods\r\nSchema = 4\r\n");
  assert.match(bureauSig(SIG), /^Folder = BureauMods$/m);
  assert.equal(Object.keys(EVERLIGHT.files).length, 5);
});

test("a separate launcher survives restart and both launch buttons use it", async (t) => {
  const { root, stateDir, ms, env, nm } = setup();
  t.after(() => { ms._stopTimer(); fs.rmSync(root, { recursive: true, force: true }); });
  const Settings = require("../src/main/settings");
  const file = path.join(stateDir, "settings.json");
  const launcher = path.join(root, "other", "Launcher.exe");
  fs.mkdirSync(path.dirname(launcher));
  fs.renameSync(ms.launcherExe, launcher);
  assert.equal(ms.getState().launcherExe, "");
  assert.equal(Settings.open(file).save({ launcherExe: launcher }), true);
  ms.opts.launcherExe = Settings.open(file).data.launcherExe;
  assert.equal((await ms.launchVanilla()).ok, true);
  await nm.setDesired("chestMarkers", true);
  assert.equal((await ms.launchModded()).ok, true);
  assert.deepEqual(env.spawned, [launcher, launcher]);
  await ms.cleanup();
});

test("a stale choice falls back to the installed launcher and rejects unrelated executables", (t) => {
  const { root, ms } = setup();
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const fallback = ms.launcherExe;
  ms.opts.launcherExe = path.join(root, "missing", "Launcher.exe");
  assert.equal(ms.launcherExe, fallback);
  ms.opts.launcherExe = path.join(root, "Other.exe");
  write(ms.opts.launcherExe, "other");
  assert.equal(ms.launcherExe, fallback);
});
