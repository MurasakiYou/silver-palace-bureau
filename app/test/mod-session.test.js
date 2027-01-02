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
    trustedCNExe: sha("exe CN 1.0.0.36"),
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

test("playing with mods anyway needs the warning first and is remembered for that exact exe", async () => {
  const { bin, env, nm, ms } = setup();
  const exe = path.join(bin, "SilverPalaceClient-Win64-Shipping.exe");
  await nm.setDesired("chestMarkers", true);
  write(exe, "exe 1.0.1.12");
  assert.equal((await ms.launchModded({ acceptExe: true })).exeMismatch, true); // not warned about this exe yet
  assert.equal(env.spawned.length, 0);
  assert.ok((await ms.launchModded({ acceptExe: true })).ok);
  assert.equal(ms.getState().exeMismatch, false);
  await ms.cleanup();
  assert.ok((await ms.launchModded()).ok); // remembered
  await ms.cleanup();
  write(exe, "exe 1.0.1.13");
  assert.equal((await ms.launchModded()).exeMismatch, true);
  write(exe, "exe 1.0.1.14"); // changed again after the warning
  assert.equal((await ms.launchModded({ acceptExe: true })).exeMismatch, true);
  assert.equal(env.spawned.length, 2);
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
  assert.match(res.error, /Aurora/);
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
  write(path.join(ms.everlightDir, "Everlight.log"), "session log");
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

test("foreign Everlight and matching wrappers survive recovery, cleanup and Play", async () => {
  const { gameDir, bin, nm, ms, env } = setup();
  write(path.join(bin, "Everlight/Configuration/Everlight.sig"), SIG);
  write(path.join(gameDir, "winmm.dll"), FAKE["Wrappers/winmm.dll"]);
  write(path.join(bin, "dbghelp.dll"), FAKE["Wrappers/dbghelp.dll"]);
  const before = listFiles(gameDir);
  await nm.setDesired("chestMarkers", true);
  assert.equal(ms.getState().stale, false);
  await ms.recoverStale();
  await ms.cleanup();
  assert.match((await ms.launchModded()).error, /Aurora/);
  assert.deepEqual(listFiles(gameDir), before);
  assert.equal(env.downloads, 0);
  assert.equal(env.spawned.length, 0);
});

test("Aurora replacing a stale Bureau signature keeps the matching loader intact", async () => {
  const { nm, ms, bin } = setup();
  await nm.setDesired("chestMarkers", true);
  assert.ok((await ms.launchModded()).ok);
  write(path.join(bin, "Everlight/Configuration/Everlight.sig"), SIG);
  assert.ok((await ms.recoverStale()).ok);
  assert.equal(fs.readFileSync(path.join(bin, "dbghelp.dll"), "utf8"), FAKE["Wrappers/dbghelp.dll"]);
  assert.equal(fs.readFileSync(path.join(bin, "Everlight/Everlight.asi"), "utf8"), "asi");
});

test("active cleanup preserves unrecorded and replaced files", async () => {
  const { gameDir, bin, nm, ms } = setup();
  await nm.setDesired("chestMarkers", true);
  assert.ok((await ms.launchModded()).ok);
  const extra = path.join(gameDir, "winmm.dll");
  const replaced = path.join(bin, "Everlight/Configuration/Everlight.cfg");
  write(extra, FAKE["Wrappers/winmm.dll"]);
  write(replaced, "custom");
  await ms.cleanup();
  assert.equal(fs.readFileSync(extra, "utf8"), FAKE["Wrappers/winmm.dll"]);
  assert.equal(fs.readFileSync(replaced, "utf8"), "custom");
});

test("Aurora sync defers pak changes, supports live flags and cleans only its own files", async () => {
  const { nm, ms, env, gameDir, stateDir } = setup();
  const dir = path.join(nm.paksDir, "AuroraMods");
  const pak = path.join(dir, "m.pak");
  const foreign = path.join(dir, "other.pak");
  write(foreign, "other");
  nm.auroraMode = true;
  assert.ok((await nm.setDesired("chestMarkers", true)).ok);
  assert.equal(fs.readFileSync(pak, "utf8"), "markers");
  assert.match((await ms.launchModded()).error, /Aurora/);
  env.game = true;
  const off = await nm.setDesired("chestMarkers", false);
  assert.ok(off.state.auroraPending && off.state.mods.chestMarkers.hidden);
  assert.ok(fs.existsSync(pak));
  env.game = false;
  await nm.getState();
  assert.ok(!fs.existsSync(pak));
  await nm.setDesired("chestMarkers", true);
  fs.renameSync(pak, pak + ".llc");
  const restarted = new NativeMods(nm.modsDir, () => {}, { gameDir, stateDir, checkGameRunning: async () => env.game });
  env.game = true;
  assert.ok((await restarted.getState()).auroraPending);
  assert.ok(fs.existsSync(pak + ".llc"));
  env.game = false;
  await restarted.getState();
  assert.deepEqual(fs.readdirSync(dir), ["other.pak"]);
  assert.equal(fs.readFileSync(foreign, "utf8"), "other");
});

test("Aurora refuses a foreign same-name pak and preserves replacements", async () => {
  const { nm } = setup();
  const pak = path.join(nm.paksDir, "AuroraMods", "m.pak");
  write(pak, "foreign");
  nm.auroraMode = true;
  assert.equal((await nm.setDesired("chestMarkers", true)).ok, false);
  assert.equal(fs.readFileSync(pak, "utf8"), "foreign");
  write(pak, "markers");
  await nm.getState();
  write(pak, "replacement");
  nm.auroraMode = false;
  await nm.getState();
  assert.equal(fs.readFileSync(pak, "utf8"), "replacement");
});

test("Aurora upgrades a previous build and removes all three files on opt-out", async () => {
  const { nm } = setup();
  const dir = path.join(nm.paksDir, "AuroraMods");
  const build = path.join(nm.modsDir, "chest-markers", "build");
  const files = {};
  for (const name of ["m.pak", "m.utoc", "m.ucas"]) {
    write(path.join(build, name), name);
    files[name] = { sha256: sha(name) };
  }
  write(path.join(build, "SHA256SUMS.json"), JSON.stringify({ files }));
  write(path.join(build, "previous/1.0/SHA256SUMS.json"), JSON.stringify({ files: { "m.pak": { sha256: sha("old") } } }));
  write(path.join(dir, "m.pak"), "old");
  nm.auroraMode = true;
  assert.ok((await nm.setDesired("chestMarkers", true)).ok);
  for (const name of Object.keys(files)) assert.equal(fs.readFileSync(path.join(dir, name), "utf8"), name);
  nm.auroraMode = false;
  await nm.getState();
  assert.deepEqual(fs.readdirSync(dir), []);
});

for (const name of ["Launcher.exe", "SilverPalaceLauncherCN.exe"]) {
  test(`CN ${name}: prefer the active game, keep standard launch clean and restore after Everlight`, async (t) => {
    const { normalize } = require("../src/main/game-dir");
    const { root, gameDir, env, nm, ms, stock } = setup();
    t.after(() => fs.rmSync(root, { recursive: true, force: true }));
    const launcher = path.join(root, "SilverPalaceLauncherCN", name);
    const old = path.join(root, "Silver Palace");
    const active = path.join(old, "SilverPalaceGames", "Silver Palace");
    write(launcher, "CN");
    fs.cpSync(gameDir, old, { recursive: true });
    fs.cpSync(gameDir, active, { recursive: true });
    ms.opts.launcherExe = ms.launcherExe;
    for (const dir of [path.dirname(launcher), old, path.dirname(active), active]) {
      assert.equal(normalize(dir), active);
    }
    nm.setGameDir(active);
    assert.equal(ms.launcherExe, launcher);
    await nm.setDesired("chestMarkers", true);
    const original = listFiles(old);
    assert.ok((await ms.launchVanilla()).ok);
    assert.equal(env.downloads, 0);
    assert.deepEqual(listFiles(old), original);
    // A trusted global executable must not pass the CN check.
    assert.equal((await ms.launchModded()).exeMismatch, true);
    assert.equal(env.downloads, 0);
    assert.deepEqual(listFiles(old), original);
    write(ms.exePath, "exe CN 1.0.0.36");
    assert.ok((await ms.launchModded()).ok);
    assert.deepEqual(env.spawned, [launcher, launcher]);
    assert.ok(fs.existsSync(path.join(active, "SilverPalace", "Content", "Paks", "BureauMods", "m.pak")));
    assert.ok(fs.existsSync(path.join(ms.everlightDir, "Everlight.asi")));
    assert.equal(fs.existsSync(path.join(old, "dbghelp.dll")), false);
    env.game = true;
    await ms._tick();
    env.game = false;
    await ms._tick();
    assert.deepEqual(listFiles(old), original);
    assert.deepEqual(listFiles(gameDir), stock);
    ms.opts.launcherExe = launcher;
    nm.setGameDir(gameDir);
    assert.equal(ms.launcherExe, path.join(root, "Launcher", "Launcher.exe"));
  });
}

test("a CN launcher picked by hand from a renamed folder is used, with the CN hash", async (t) => {
  const { root, gameDir, env, nm, ms } = setup();
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const active = path.join(root, "cn", "Silver Palace", "SilverPalaceGames", "Silver Palace");
  const launcher = path.join(root, "cn", "Renamed", "Launcher.exe");
  fs.cpSync(gameDir, active, { recursive: true });
  write(launcher, "CN");
  nm.setGameDir(active);
  ms.opts.launcherExe = launcher;
  assert.equal(ms.launcherExe, launcher);
  await nm.setDesired("chestMarkers", true);
  assert.equal((await ms.launchModded()).exeMismatch, true); // the global exe
  write(ms.exePath, "exe CN 1.0.0.36");
  assert.ok((await ms.launchModded()).ok);
  assert.deepEqual(env.spawned, [launcher]);
});

test("a hot patch restart during cleanup keeps the session without an error", async () => {
  const { env, nm, ms } = setup();
  await nm.setDesired("chestMarkers", true);
  assert.ok((await ms.launchModded()).ok);
  env.game = true;
  await ms._finish();
  assert.equal(ms.phase, "active_modded");
  assert.equal(ms.lastError, "");
  assert.deepEqual(env.notices, []);
  env.game = false;
  await ms._finish();
  assert.equal(ms.phase, "idle");
});
