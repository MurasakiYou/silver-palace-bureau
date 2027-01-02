// Session mods. Since game 1.0.1.9 Silver Palace unloads every pak it did not ship, so mods load only through
// Everlight, the loader from Aurora Launcher (https://github.com/Daturaxoxo/Aurora, its own license). The Bureau
// does not ship Everlight: the first modded launch downloads it from Aurora's GitHub at a pinned commit and
// checks every file's SHA-256.
// launchModded() copies the chosen mods and Everlight into the game folder, starts Launcher.exe, and removes
// everything again once Silver Palace exits, so the game folder is stock whenever the game is closed.
"use strict";

const crypto = require("node:crypto");
const { execFile, spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { sha256File } = require("./native-mods");

// Everlight from Aurora's "Update Everlight to patch Silver Palace's new checks" (2026-12-16), for game 1.0.1.11.
const EVERLIGHT = {
  source: "https://github.com/Daturaxoxo/Aurora",
  commit: "bbd64e4292855c11ae9f3e0e635cab934e703197",
  files: {
    "Everlight.asi": "334263494b4794cc7af6dbc7fc93df325dc75361e9925a21d9bb71b949ba2f1d",
    "Configurations/Everlight.sig": "3463785fb9ee0fc5c4901686613e33fd5c49deee9fd978691bfe6180b548d73a",
    "Wrappers/dbghelp.dll": "e89d0b88b085df15967a4ba4fb8c870b9b200901b3c9e697eb1d486e2cbae333",
    "Wrappers/winhttp.dll": "bdadfaeb8155db107c0c6dc2b341d204511a2dbd83e3dd0211ef79de1624a307",
    "Wrappers/winmm.dll": "fea1462369c25b0b933c1984f242279bb8b00bbd9ab0cd02a10c475d7b237725",
  },
};
const CN_EXE_SHA256 = "651d2612f861bad49099ae1b2da6ce600fb00e463a19e55c65a0c09fef390924"; // CN 1.0.0.36
const SEED_TRUSTED_EXE_SHA256 = "a100d60c3fd46452060778bcb6931c290382a3a83080717ee4e717eebcda0b45"; // 1.0.1.11
const VALID_LOADERS = ["dbghelp.dll", "winhttp.dll", "winmm.dll"];
const MOD_FOLDER = "BureauMods";
const EVERLIGHT_CFG = "[security]\r\nroot_loading = true\r\nlua_scripting = false\r\nthird_party_modules = false\r\n";
const MISMATCH_ERROR = "Mods aren't tested on this game version yet. They may not load, and the game may detect them.";
const CLEANED = "Mod session over. The game folder is stock again.";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function sha256Stream(file) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash("sha256");
    fs.createReadStream(file)
      .on("error", reject)
      .on("data", (chunk) => hash.update(chunk))
      .on("end", () => resolve(hash.digest("hex")));
  });
}

function copyVerified(src, dst, sha256) {
  fs.copyFileSync(src, dst, fs.constants.COPYFILE_EXCL);
  if (sha256File(dst) !== sha256) throw new Error(`SHA-256 mismatch after copying ${path.basename(dst)}`);
}

/** Everlight.sig with `Folder = BureauMods`; the target sections are kept as they are. */
function bureauSig(text) {
  const nl = text.includes("\r\n") ? "\r\n" : "\n";
  for (const [key, value] of [["Folder", MOD_FOLDER], ["Debug", "true"]]) {
    const line = new RegExp(`^([ \\t]*${key}[ \\t]*=)[^\\r\\n]*`, "m");
    text = line.test(text) ? text.replace(line, `$1 ${value}`) : text.replace(/^\[Everlight\][^\r\n]*/m, `$&${nl}${key} = ${value}`);
  }
  if (!/^[ \t]*Folder[ \t]*=[ \t]*BureauMods/m.test(text)) throw new Error("Everlight.sig has no [Everlight] section");
  return text;
}

function tasklistHas(pattern) {
  return new Promise((resolve) => {
    execFile("tasklist.exe", ["/FO", "CSV", "/NH"], { windowsHide: true, timeout: 4000, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout) => resolve(err ? true : pattern.test(stdout || ""))); // fail safe: assume running
  });
}

// Launcher.exe is a bootstrapper; both regional launchers run under their own names.
const defaultCheckLauncherRunning = () => tasklistHas(/"(?:Launcher|SilverPalaceLauncher\w*)\.exe"/i);

const POWERSHELL = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
// Started from PowerShell 7, the Bureau inherits its PSModulePath, and Windows PowerShell then fails to load its own
// cmdlets (Get-FileHash in session_cleanup.ps1). Without the variable every child powershell.exe uses its default.
delete process.env.PSModulePath;

function defaultSpawnLauncher(exe) {
  // Start-Process goes through ShellExecute, so a launcher that needs elevation gets its UAC prompt.
  const q = (s) => `'${s.replace(/'/g, "''")}'`;
  return new Promise((resolve, reject) => {
    execFile(POWERSHELL, ["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command",
      `Start-Process -FilePath ${q(exe)} -WorkingDirectory ${q(path.dirname(exe))}`],
    { windowsHide: true, timeout: 120000 }, (err, _out, stderr) => (err ? reject(new Error(String(stderr || err.message).trim())) : resolve()));
  });
}

function defaultSpawnWaiter(script, args) {
  const child = spawn(POWERSHELL, ["-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", script, ...args],
    { detached: true, stdio: "ignore", windowsHide: true });
  child.on("error", () => {});
  child.unref();
}

async function defaultDownload(url) {
  const res = await fetch(url, { headers: { "User-Agent": "silver-palace-bureau" }, signal: AbortSignal.timeout(60000) });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return Buffer.from(await res.arrayBuffer());
}

/** The Silver Palace launcher: <install>\Launcher.exe next to the "Silver Palace" folder. */
function isLauncher(file) {
  if (!file || !path.isAbsolute(file) || !/^(Launcher|SilverPalaceLauncher(?:Global|CN))\.exe$/i.test(path.basename(file))) return false;
  try { return fs.statSync(file).isFile(); } catch { return false; }
}

function isCNLauncher(file) {
  return /(?:^|[\\/])SilverPalaceLauncherCN(?:[\\/]|\.exe$)/i.test(file || "");
}

function findLauncher(gameDir) {
  const parent = path.dirname(gameDir || ".");
  // CN keeps its launcher beside the outer game folder, two levels above SilverPalaceGames.
  const nested = path.basename(parent).toLowerCase() === "silverpalacegames";
  let dir = parent;
  if (nested) {
    dir = path.resolve(parent, "..", "..", "SilverPalaceLauncherCN");
  } else if (!isLauncher(path.join(parent, "Launcher.exe")) && !isLauncher(path.join(parent, "SilverPalaceLauncherGlobal.exe"))) {
    const sibling = path.join(parent, "SilverPalaceLauncherCN");
    if (isLauncher(path.join(sibling, "Launcher.exe")) || isLauncher(path.join(sibling, "SilverPalaceLauncherCN.exe"))) dir = sibling;
  }
  const regional = isCNLauncher(dir + path.sep) ? "SilverPalaceLauncherCN.exe" : "SilverPalaceLauncherGlobal.exe";
  for (const name of ["Launcher.exe", regional]) {
    const file = path.join(dir, name);
    if (gameDir && isLauncher(file)) return file;
  }
  return path.join(dir, "Launcher.exe");
}

class ModSession {
  /** stateDir keeps session.json, everlight/ and logs/; opts.cleanupScript is session_cleanup.ps1. */
  constructor(stateDir, nativeMods, log = () => {}, opts = {}) {
    this.nativeMods = nativeMods;
    this.log = log;
    this.opts = opts;
    this.pin = opts.everlight || EVERLIGHT; // tests pin fake files
    this.everlightCache = path.join(stateDir, "everlight", this.pin.commit.slice(0, 12));
    this.stateFile = opts.stateFile || path.join(stateDir, "session.json");
    this.acceptedFile = path.join(stateDir, "accepted-exes.json"); // untested game exes the player chose to mod anyway
    this.everlightLogArchive = path.join(stateDir, "logs", "everlight.log");
    this.checkGameRunning = opts.checkGameRunning || (() => nativeMods.checkGameRunning());
    this.checkLauncherRunning = opts.checkLauncherRunning || defaultCheckLauncherRunning;
    this.spawnLauncher = opts.spawnLauncher || defaultSpawnLauncher;
    this.download = opts.download || defaultDownload;
    this.trustedExe = opts.trustedExe || SEED_TRUSTED_EXE_SHA256;
    this.trustedCNExe = opts.trustedCNExe || CN_EXE_SHA256;
    this.spawnCleanupWaiter = opts.spawnCleanupWaiter || ((args) => defaultSpawnWaiter(opts.cleanupScript, args));
    this.onChange = opts.onChange || (() => {});
    this.onNotice = opts.onNotice || (() => {});
    this.pollMs = opts.pollMs ?? 1000;
    this.launcherGraceMs = opts.launcherGraceMs ?? 15000;
    this.retryDelayMs = opts.retryDelayMs ?? 1000;
    this.loaderDll = VALID_LOADERS.includes(opts.loaderDll) ? opts.loaderDll : VALID_LOADERS[0];
    this.phase = "idle"; // idle | downloading | waiting_launcher | active_modded | cleaning
    this.mismatch = null;
    this.chksumMismatch = false;
    this.lastError = "";
    this.message = "";
    this.busy = false;
    this.ticking = false;
    this.timer = null;
  }

  // The game folder can change in Settings, so every path follows nativeMods.gameDir.
  get gameDir() { return this.opts.gameDir || this.nativeMods.gameDir; }
  get binDir() { return path.join(this.gameDir, "SilverPalace", "Binaries", "Win64"); }
  get exePath() { return path.join(this.binDir, "SilverPalaceClient-Win64-Shipping.exe"); }
  get everlightDir() { return path.join(this.binDir, "Everlight"); }
  get modsDir() { return path.join(this.gameDir, "SilverPalace", "Content", "Paks", MOD_FOLDER); }
  get launcherExe() {
    const local = findLauncher(this.gameDir);
    const saved = this.opts.launcherExe;
    if (!isLauncher(saved)) return local;
    // A previously selected launcher may belong to the other installation.
    if (isLauncher(local) && isCNLauncher(saved) !== isCNLauncher(local)) return local;
    return saved;
  }

  _loadState() {
    try {
      const st = JSON.parse(fs.readFileSync(this.stateFile, "utf8").replace(/^\uFEFF/, ""));
      return st && typeof st === "object" ? st : {};
    } catch {
      return {};
    }
  }

  _saveState(st) {
    fs.mkdirSync(path.dirname(this.stateFile), { recursive: true });
    fs.writeFileSync(`${this.stateFile}.tmp`, JSON.stringify(st, null, 2) + "\n", "utf8");
    fs.renameSync(`${this.stateFile}.tmp`, this.stateFile);
  }

  _acceptedExes() {
    try {
      const list = JSON.parse(fs.readFileSync(this.acceptedFile, "utf8"));
      return Array.isArray(list) ? list : [];
    } catch {
      return [];
    }
  }

  _isStale(st = this._loadState()) {
    return st.active === true;
  }

  _foreignLoader() {
    return fs.existsSync(this.everlightDir) || VALID_LOADERS.some((name) =>
      [this.gameDir, this.binDir].some((dir) => fs.existsSync(path.join(dir, name))));
  }

  _fail(error, extra = {}) {
    this.lastError = error;
    this.log(`mod-session: ${error}`);
    return { ok: false, error, ...extra };
  }

  _emit() {
    try { this.onChange(this.getState()); } catch (e) { this.log(`mod-session: onChange failed (${e.message})`); }
  }

  /** True when every pinned Everlight file is in the cache with the right hash. */
  _payloadReady() {
    return Object.entries(this.pin.files).every(([rel, sha]) => {
      try { return sha256File(path.join(this.everlightCache, rel)) === sha; } catch { return false; }
    });
  }

  /** Downloads Everlight from Aurora's GitHub at the pinned commit; nothing is kept unless every hash matches. */
  async _ensurePayload() {
    if (this._payloadReady()) return;
    const prev = this.phase;
    this.phase = "downloading";
    this._emit();
    try {
      const got = {};
      for (const [rel, sha] of Object.entries(this.pin.files)) {
        const url = `https://raw.githubusercontent.com/Daturaxoxo/Aurora/${this.pin.commit}/Bin/sp/${rel}`;
        let data;
        try { data = await this.download(url); } catch (e) { throw new Error(`Could not download Everlight from Aurora's GitHub (${e.message}).`); }
        if (crypto.createHash("sha256").update(data).digest("hex") !== sha) throw new Error(`Everlight download failed its check (${rel}).`);
        got[rel] = data;
      }
      for (const [rel, data] of Object.entries(got)) {
        fs.mkdirSync(path.dirname(path.join(this.everlightCache, rel)), { recursive: true });
        fs.writeFileSync(path.join(this.everlightCache, rel), data);
      }
      this.log(`mod-session: downloaded Everlight ${this.pin.commit.slice(0, 12)} from Aurora`);
    } finally {
      this.phase = prev;
    }
  }

  getState() {
    const st = this._loadState();
    return {
      phase: this.phase,
      launcherExe: isLauncher(this.launcherExe) ? this.launcherExe : "",
      loaderDll: this.loaderDll,
      everlight: { ready: this._payloadReady(), source: this.pin.source, commit: this.pin.commit },
      loadedModIds: st.active ? st.loadedModIds || [] : [],
      stale: this.phase === "idle" && this._isStale(st),
      exeMismatch: !!this.mismatch,
      chksumMismatch: this.chksumMismatch,
      lastError: this.lastError,
      message: this.message,
    };
  }

  async _guard(fn) {
    if (this.busy) return { ok: false, error: "The Bureau is still busy with the last launch or cleanup." };
    this.busy = true;
    this.lastError = "";
    this.message = "";
    try {
      return await fn();
    } catch (e) {
      return this._fail(e.message);
    } finally {
      this.busy = false;
      this._emit();
    }
  }

  /** acceptExe: play on the untested exe the player was just warned about; it is remembered for that exact exe. */
  launchModded({ loaderDll = this.loaderDll, acceptExe = false } = {}) {
    return this._guard(() => this._launchModded(loaderDll, acceptExe));
  }

  async _launchModded(loaderDll, acceptExe) {
    if (this.nativeMods.auroraMode) return this._fail("Start Silver Palace from Aurora Launcher.");
    if (this.phase !== "idle") return this._fail("A session is already starting or running.");
    if (!VALID_LOADERS.includes(loaderDll)) return this._fail(`Unknown loader DLL: ${loaderDll}`);
    if (!this.gameDir || !fs.existsSync(this.exePath)) return this._fail("Choose your Silver Palace folder in Settings first.");
    if (await this.checkGameRunning()) return this._fail("Silver Palace is already running. Close it first to play with mods.");
    if (this._isStale()) {
      const cleaned = await this._cleanup();
      if (!cleaned.ok) return cleaned;
    }
    const files = this.nativeMods.getStagedFiles();
    if (!files.length) {
      const res = await this._spawn();
      if (res.ok) this.message = "No mods chosen: started the standard game.";
      return res.ok ? { ...res, vanilla: true, message: this.message } : res;
    }

    const conflict = "Aurora’s loader or another wrapper is installed. Start from Aurora, use Standard Launch, or enable I use Aurora Launcher in Settings.";
    if (this._foreignLoader()) return this._fail(conflict);
    let currentExeHash;
    try {
      currentExeHash = await sha256Stream(this.exePath);
    } catch (e) {
      return this._fail(`Cannot read ${path.basename(this.exePath)} (${e.message})`);
    }
    // the game folder decides too: a CN launcher picked by hand can sit in a folder with any name
    const cn = isCNLauncher(this.launcherExe) || isCNLauncher(findLauncher(this.gameDir));
    const expected = cn ? this.trustedCNExe : this.trustedExe;
    const accepted = this._acceptedExes();
    if (currentExeHash !== expected && !accepted.includes(currentExeHash)) {
      if (!acceptExe || this.mismatch?.currentExeHash !== currentExeHash) {
        this.mismatch = { currentExeHash };
        return this._fail(MISMATCH_ERROR, { exeMismatch: true });
      }
      fs.writeFileSync(this.acceptedFile, JSON.stringify([...accepted, currentExeHash]) + "\n", "utf8");
      this.log(`mod-session: playing with mods on untested exe ${currentExeHash}`);
    }
    this.mismatch = null;
    await this._ensurePayload();

    const wrapperSrc = path.join(this.everlightCache, "Wrappers", loaderDll);
    const wrapperHash = this.pin.files[`Wrappers/${loaderDll}`];
    const wrappers = [path.join(this.gameDir, loaderDll), path.join(this.binDir, loaderDll)];
    if (await this.checkGameRunning()) return this._fail("Close Silver Palace first.");
    if (this.nativeMods.auroraMode || this._foreignLoader()) return this._fail(conflict);
    const loadedModIds = [...new Set(files.flatMap((f) => f.modIds))];
    const st = {
      active: true,
      loaderDll,
      gameDir: this.gameDir,
      deployedFiles: [],
      ownLog: !fs.existsSync(path.join(this.binDir, "Everlight.log")),
      loadedModIds,
      startedAt: Date.now(),
    };
    this._saveState(st); // before the first copy, so a crash mid-deploy is cleaned on the next start

    const record = (dst, sha256) => {
      st.deployedFiles.push({ path: dst, sha256 });
      this._saveState(st);
    };
    const deploy = (src, dst, hash) => {
      copyVerified(src, dst, hash);
      record(dst, hash);
    };
    const config = (dst, text) => {
      fs.writeFileSync(dst, text, { flag: "wx" });
      record(dst, crypto.createHash("sha256").update(text).digest("hex"));
    };
    try {
      fs.mkdirSync(this.modsDir, { recursive: true });
      for (const f of files) {
        if (path.basename(f.name) !== f.name) throw new Error(`Bad mod file name: ${f.name}`);
        if (sha256File(f.srcPath) !== f.sha256) throw new Error(`Mod file damaged: ${f.name}. Reinstall the Bureau.`);
        deploy(f.srcPath, path.join(this.modsDir, f.name), f.sha256);
      }
      const cfgDir = path.join(this.everlightDir, "Configuration");
      fs.mkdirSync(cfgDir, { recursive: true });
      deploy(path.join(this.everlightCache, "Everlight.asi"), path.join(this.everlightDir, "Everlight.asi"), this.pin.files["Everlight.asi"]);
      config(path.join(cfgDir, "Everlight.cfg"), EVERLIGHT_CFG);
      const sig = fs.readFileSync(path.join(this.everlightCache, "Configurations", "Everlight.sig"), "utf8");
      config(path.join(cfgDir, "Everlight.sig"), bureauSig(sig));
      for (const dst of wrappers) deploy(wrapperSrc, dst, wrapperHash); // last: the wrapper is what loads Everlight
    } catch (e) {
      await this._cleanup();
      const admin = e.code === "EPERM" || e.code === "EACCES";
      return this._fail(admin ? "Windows blocked writing to the game folder. Run the Bureau as administrator." : `Could not prepare the mods, game folder restored: ${e.message}`);
    }
    this.log(`mod-session: deployed ${files.length} file(s) for ${loadedModIds.join(", ")} with ${loaderDll}`);
    this.nativeMods.clearLiveFlags();
    this.nativeMods.setActiveSessionMods(loadedModIds);

    const res = await this._spawn();
    if (!res.ok) {
      await this._cleanup();
      this.lastError = res.error;
      return res;
    }
    Object.assign(this, { phase: "waiting_launcher", launcherSeen: false, absentSince: 0, chksumMismatch: false });
    this._startTimer();
    return { ok: true, launched: true, modCount: loadedModIds.length, fileCount: files.length };
  }

  launchVanilla() {
    return this._guard(async () => {
      if (this.phase !== "idle") return this._fail("A modded session is starting or running. Cancel it first.");
      if (await this.checkGameRunning()) return this._fail("Silver Palace is already running.");
      if (this._isStale()) {
        const cleaned = await this._cleanup();
        if (!cleaned.ok) return cleaned;
      }
      this.mismatch = null;
      return this._spawn();
    });
  }

  async _spawn() {
    if (!isLauncher(this.launcherExe)) return this._fail("Choose the official Silver Palace launcher in Settings.");
    try {
      await this.spawnLauncher(this.launcherExe);
    } catch (e) {
      return this._fail(`Could not start the launcher (${e.message})`);
    }
    this.log(`mod-session: started ${this.launcherExe}`);
    return { ok: true };
  }

  /** Removes every deployed file (never while the game runs) and marks the session over. */
  cleanup() {
    return this._guard(async () => {
      const res = await this._cleanup();
      if (res.ok) {
        this._stopTimer();
        this.phase = "idle";
      }
      return res;
    });
  }

  async _cleanup({ silentIfRunning = false } = {}) {
    if (await this.checkGameRunning()) {
      if (silentIfRunning) return { ok: false, gameRunning: true };
      return this._fail("Silver Palace is running. Close it before restoring the game folder.", { gameRunning: true });
    }
    const st = this._loadState();
    if (!this._isStale(st)) return { ok: true };
    for (let attempt = 1; ; attempt++) {
      try {
        this._removeDeployed(st);
        break;
      } catch (e) {
        if (attempt >= 5) return this._fail(`Could not restore the game folder (${e.message})`);
        await sleep(this.retryDelayMs); // the game may still hold the wrapper DLL for a moment
      }
    }
    Object.assign(st, { active: false, deployedFiles: [] });
    this._saveState(st);
    this.nativeMods.setActiveSessionMods(null);
    this.nativeMods.clearLiveFlags();
    this.log("mod-session: game folder cleaned");
    return { ok: true };
  }

  _removeDeployed(st) {
    if (!this._isStale(st)) return;
    const gameDir = st.gameDir || this.gameDir;
    if (!gameDir) return;
    const binDir = path.join(gameDir, "SilverPalace", "Binaries", "Win64");
    const everlightDir = path.join(binDir, "Everlight");
    // Aurora can replace an abandoned deployment with identical DLLs but a different signature.
    const sig = path.join(everlightDir, "Configuration", "Everlight.sig");
    const files = st.deployedFiles || [];
    const ownsLoader = !fs.existsSync(sig) || files.some((f) => f.path === sig && f.sha256 === sha256File(sig));
    const log = ownsLoader && st.ownLog && [path.join(everlightDir, "Everlight.log"), path.join(binDir, "Everlight.log")].find((p) => fs.existsSync(p));
    if (log) {
      try {
        fs.mkdirSync(path.dirname(this.everlightLogArchive), { recursive: true });
        fs.copyFileSync(log, this.everlightLogArchive);
        if (sha256File(log) === sha256File(this.everlightLogArchive)) fs.rmSync(log);
      } catch (e) {
        this.log(`mod-session: could not keep Everlight.log (${e.message})`);
      }
    }
    const mods = path.join(gameDir, "SilverPalace", "Content", "Paks", MOD_FOLDER);
    for (const { path: p, sha256 } of files) {
      if (!ownsLoader && path.dirname(p) !== mods) continue;
      if (fs.existsSync(p) && sha256File(p) === sha256) fs.rmSync(p);
    }
    for (const dir of [path.dirname(sig), everlightDir, mods]) {
      if (dir !== mods && (!ownsLoader || !files.some((f) => f.path.startsWith(dir + path.sep)))) continue;
      if (fs.existsSync(dir) && !fs.readdirSync(dir).length) fs.rmdirSync(dir);
    }
  }

  /** On Bureau start: adopt a modded session that is still running, or clean up after one that is not. */
  async recoverStale() {
    const st = this._loadState();
    if (await this.checkGameRunning()) {
      if (st.active && this.phase === "idle") {
        this.phase = "active_modded";
        this.nativeMods.setActiveSessionMods(st.loadedModIds || []);
        this._startTimer();
        this.log("mod-session: adopted the running modded session");
        this._emit();
      }
      return { ok: true, adopted: !!st.active };
    }
    if (!this._isStale(st)) return { ok: true };
    this.log("mod-session: leftover session files found; cleaning");
    return this.cleanup();
  }

  /** The Bureau is quitting: a detached waiter cleans the game folder once Silver Palace exits. */
  handoffCleanupOnExit() {
    this._stopTimer();
    const st = this._loadState();
    if (!st.active) return false;
    try {
      this.spawnCleanupWaiter(["-GameDir", st.gameDir || this.gameDir, "-StateFile", this.stateFile, "-ArchiveLog", this.everlightLogArchive]);
      this.log("mod-session: handed cleanup to the background waiter");
      return true;
    } catch (e) {
      this.log(`mod-session: cleanup handoff failed (${e.message})`);
      return false;
    }
  }

  _startTimer() {
    if (this.timer) return;
    this.timer = setInterval(() => this._tick().catch((e) => this.log(`mod-session: tick failed (${e.message})`)), this.pollMs);
    if (this.timer.unref) this.timer.unref();
  }

  _stopTimer() {
    clearInterval(this.timer);
    this.timer = null;
  }

  async _tick() {
    if (this.ticking || this.busy) return;
    this.ticking = true;
    try {
      const game = await this.checkGameRunning();
      if (this.phase === "waiting_launcher") {
        if (game) {
          this.phase = "active_modded";
          this.log("mod-session: Silver Palace started modded");
          this._emit();
        } else if (await this.checkLauncherRunning()) {
          this.launcherSeen = true;
          this.absentSince = 0;
        } else if (this.launcherSeen) {
          this.absentSince ||= Date.now();
          if (Date.now() - this.absentSince >= this.launcherGraceMs) {
            this.log("mod-session: launcher closed before the game started");
            await this._finish();
          }
        }
      } else if (this.phase === "active_modded") {
        if (game) this._checkChksum();
        else await this._finish();
      }
    } finally {
      this.ticking = false;
    }
  }

  _checkChksum() {
    const marker = path.join(this.binDir, "CHKSUM");
    if (!fs.existsSync(marker)) return;
    try { fs.rmSync(marker, { force: true }); } catch (e) { this.log(`mod-session: could not remove CHKSUM (${e.message})`); }
    if (this.chksumMismatch) return;
    this.chksumMismatch = true;
    this.log("mod-session: WARNING Everlight dropped a CHKSUM marker (removed)");
    this.onNotice("Everlight reported a checksum mismatch. If mods misbehave, quit the game; the Bureau keeps everlight.log in its logs folder.");
    this._emit();
  }

  async _finish() {
    this._stopTimer();
    this.phase = "cleaning";
    this._emit();
    const res = await this._cleanup({ silentIfRunning: true });
    if (!res.ok && res.gameRunning) {
      this.lastError = "";
      this.phase = "active_modded"; // the game came back (restart); keep watching it
      this._startTimer();
    } else {
      this.phase = "idle";
      this.onNotice(res.ok ? CLEANED : `Could not restore the game folder: ${res.error}`);
    }
    this._emit();
    return res;
  }
}

module.exports = { isLauncher, ModSession, EVERLIGHT, SEED_TRUSTED_EXE_SHA256, VALID_LOADERS, bureauSig, CLEANED };
