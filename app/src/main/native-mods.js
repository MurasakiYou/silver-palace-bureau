// The bundled mods (pak/utoc/ucas builds) and which of them load the next time Silver Palace starts.
// - Switches only choose mods (<state>/staged.json); they never write to the game folder. mod-session.js copies
//   the chosen files in for one session (Play) and removes them when the game closes.
// - Live mods hide themselves in the running game while <game>/SilverPalace/Saved/Bureau/<id>.off exists.
// - Mods an older Bureau installed straight into Content/Paks (the game unloads those since 1.0.1.9) are
//   recognised by hash (current build or <build>/previous/*) and removed by removeLegacy().
"use strict";

const crypto = require("node:crypto");
const { execFile } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const EXE = path.join("SilverPalace", "Binaries", "Win64", "SilverPalaceClient-Win64-Shipping.exe");

// Defs sharing a packRel edit the same game package, so only one build can load for them:
// <packRel>/<variant>/build for one feature alone, <packRel>/both/build for the two together.
const MOD_DEFS = [
  { id: "nativeSubtitles", label: "Native subtitles", buildRel: "native-subtitles/build" },
  { id: "hideUid", label: "Hide UID & ping", buildRel: "hide-uid/build" },
  { id: "cameraUnlock", label: "Free camera pitch", buildRel: "camera-unlock/build", beta: true },
  { id: "solidCharacters", label: "Solid characters", buildRel: "solid-characters/build", live: true, beta: true },
  { id: "chestMarkers", label: "Exploration markers", buildRel: "chest-markers/build", live: true },
  { id: "coreMarker", label: "Puzzle item markers", buildRel: "core-marker/build", live: true, beta: true },
  { id: "safeCode", label: "Safe passcodes", buildRel: "safe-code/build", live: true, beta: true },
  { id: "muninHair", label: "Munin · Short ponytail", packRel: "munin-hair", variant: "ponytail", beta: true },
  { id: "muninCurl", label: "Munin · No front curl", packRel: "munin-hair", variant: "nocurl", beta: true },
];

const ADMIN = "Windows blocked writing to the game folder. Quit the Bureau and run it as administrator (right-click → Run as administrator).";
const denied = (e) => (e.code === "EPERM" || e.code === "EACCES" ? new Error(ADMIN) : e);

function sha256File(filePath) {
  return crypto.createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

function defaultCheckGameRunning() {
  return new Promise((resolve) => {
    execFile(
      "tasklist.exe",
      ["/FI", "IMAGENAME eq SilverPalaceClient*", "/FO", "CSV", "/NH"],
      { windowsHide: true, timeout: 4000, maxBuffer: 512 * 1024 },
      (err, stdout) => {
        if (err) return resolve(true); // fail safe: assume running if tasklist fails
        resolve(/"SilverPalaceClient(?:-Win64-Shipping)?\.exe"/i.test(stdout || ""));
      }
    );
  });
}

/** True if `dir` is a "Silver Palace" folder (the one holding SilverPalace\Binaries). */
function isGameDir(dir) {
  return !!dir && fs.existsSync(path.join(dir, EXE));
}

/** The game's resource version: the newest <name>-<version>-<n> hot-update folder, e.g. "1.0.1.8". */
function gameVersion(dir) {
  let best = "";
  try {
    for (const name of fs.readdirSync(path.join(dir, "SilverPalace", "Saved", "PersistentDownloadDir", "Paks"))) {
      const v = (name.match(/-(\d+(?:\.\d+){3})-/) || [])[1];
      if (v && compareVersions(v, best) > 0) best = v;
    }
  } catch {}
  return best;
}

function compareVersions(a, b) {
  const pa = String(a || "").split(".").map(Number), pb = String(b || "").split(".").map(Number);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d;
  }
  return 0;
}

class NativeMods {
  /** modsDir holds the builds; opts.gameDir is the "Silver Palace" folder; opts.stateDir keeps staged.json. */
  constructor(modsDir, log = () => {}, opts = {}) {
    this.modsDir = modsDir;
    this.log = log;
    this.stagedFile = path.join(opts.stateDir || modsDir, "staged.json");
    this.checkGameRunning = opts.checkGameRunning || defaultCheckGameRunning;
    this.onChange = opts.onChange || (() => {});
    this.setGameDir(opts.gameDir || "");
    this.staged = this._loadStaged(); // Set of mod ids
    this.sessionMods = null; // ids the running modded session loaded, or null
    this.lastError = "";
    this.gameRunning = false;
    try {
      this.release = JSON.parse(fs.readFileSync(path.join(modsDir, "release.json"), "utf8"));
    } catch {
      this.release = {};
    }
  }

  setGameDir(dir) {
    this.gameDir = dir || "";
    this.paksDir = path.join(this.gameDir, "SilverPalace", "Content", "Paks");
  }

  _loadStaged() {
    try {
      const ids = JSON.parse(fs.readFileSync(this.stagedFile, "utf8"));
      return new Set(MOD_DEFS.map((d) => d.id).filter((id) => Array.isArray(ids) && ids.includes(id)));
    } catch {
      return new Set();
    }
  }

  _saveStaged() {
    fs.mkdirSync(path.dirname(this.stagedFile), { recursive: true });
    fs.writeFileSync(`${this.stagedFile}.tmp`, JSON.stringify([...this.staged]) + "\n", "utf8");
    fs.renameSync(`${this.stagedFile}.tmp`, this.stagedFile);
  }

  _readManifest(buildRel) {
    const buildDir = path.join(this.modsDir, buildRel);
    try {
      const manifest = JSON.parse(fs.readFileSync(path.join(buildDir, "SHA256SUMS.json"), "utf8"));
      return manifest && manifest.files && typeof manifest.files === "object" ? { buildDir, manifest } : null;
    } catch {
      return null;
    }
  }

  /** Manifests of builds an older release installed (<build>/previous/<release>/SHA256SUMS.json). */
  _previous(buildRel) {
    const dir = path.join(this.modsDir, buildRel, "previous");
    let names = [];
    try { names = fs.readdirSync(dir); } catch {}
    return names.map((n) => this._readManifest(path.join(buildRel, "previous", n))).filter(Boolean);
  }

  _offFlag(def) {
    return path.join(this.gameDir, "SilverPalace", "Saved", "Bureau", `${def.id}.off`);
  }

  /** The build a def loads from; for a pack, the variant matching the chosen features. */
  _build(def, staged = this.staged) {
    if (!def.packRel) return { buildRel: def.buildRel, loaded: this._readManifest(def.buildRel), modIds: [def.id] };
    const on = MOD_DEFS.filter((d) => d.packRel === def.packRel && staged.has(d.id));
    const variant = on.length > 1 ? "both" : on.length ? on[0].variant : def.variant;
    const buildRel = path.join(def.packRel, variant, "build");
    return { buildRel, loaded: this._readManifest(buildRel), modIds: on.map((d) => d.id) };
  }

  _inspectMod(def) {
    const { loaded } = this._build(def, new Set([def.id]));
    const staged = this.staged.has(def.id);
    const activeInSession = !!this.sessionMods?.includes(def.id);
    return {
      id: def.id, label: def.label, beta: !!def.beta, live: !!def.live,
      version: String(loaded?.manifest.version || "").trim(),
      available: !!loaded, staged, desired: staged, activeInSession,
      hidden: !!def.live && activeInSession && fs.existsSync(this._offFlag(def)),
      // differs from what the running session loaded, so it applies on the next Play (live mods switch at once)
      nextLaunch: !!this.sessionMods && staged !== activeInSession && !(def.live && activeInSession),
    };
  }

  /** Files to copy into the game for a modded session: [{ name, srcPath, sha256, modIds }]. */
  getStagedFiles() {
    const files = [], seen = new Set();
    for (const def of MOD_DEFS) {
      if (!this.staged.has(def.id)) continue;
      const { buildRel, loaded, modIds } = this._build(def);
      if (!loaded) throw new Error(`Build missing for ${def.label}. Reinstall the Bureau.`);
      if (seen.has(buildRel)) continue;
      seen.add(buildRel);
      for (const [name, meta] of Object.entries(loaded.manifest.files)) {
        files.push({ name, srcPath: path.join(loaded.buildDir, name), sha256: meta.sha256, modIds });
      }
    }
    return files;
  }

  /** Ids the running modded session loaded (null when none runs). */
  setActiveSessionMods(ids) {
    this.sessionMods = ids ? [...ids] : null;
    this.onChange(this._snapshot());
  }

  /** Live mods start shown in every session. */
  clearLiveFlags() {
    if (!isGameDir(this.gameDir)) return;
    for (const def of MOD_DEFS) if (def.live) fs.rmSync(this._offFlag(def), { force: true });
  }

  /** Files of `buildRel` may be removed if they are ours: this build's or an older release's. */
  _removable(buildRel, name, sha) {
    const builds = [this._readManifest(buildRel), ...this._previous(buildRel)].filter(Boolean);
    return builds.some((b) => b.manifest.files[name]?.sha256 === sha);
  }

  /** Mod files an older Bureau installed straight into Content/Paks. */
  _legacy() {
    if (!isGameDir(this.gameDir)) return [];
    const found = new Set();
    for (const def of MOD_DEFS) {
      const builds = def.packRel
        ? ["both", ...MOD_DEFS.filter((d) => d.packRel === def.packRel).map((d) => d.variant)].map((v) => path.join(def.packRel, v, "build"))
        : [def.buildRel];
      for (const buildRel of builds) {
        for (const name of Object.keys(this._readManifest(buildRel)?.manifest.files || {})) {
          const p = path.join(this.paksDir, name);
          if (!found.has(p) && fs.existsSync(p) && this._removable(buildRel, name, sha256File(p))) found.add(p);
        }
      }
    }
    return [...found];
  }

  /** Removes what an older Bureau installed in Content/Paks (only files that hash to our builds). */
  async removeLegacy() {
    const files = this._legacy();
    if (!files.length) return { ok: true, removed: 0 };
    if (await this.checkGameRunning()) return { ok: false, error: "Close Silver Palace first." };
    try {
      for (const p of files) fs.rmSync(p, { force: true });
    } catch (e) {
      return { ok: false, error: denied(e).message };
    }
    this.log(`native-mods: removed ${files.length} file(s) an older Bureau installed`);
    return { ok: true, removed: files.length };
  }

  async getState() {
    this.gameRunning = await this.checkGameRunning();
    this.staged = this._loadStaged(); // the MCP server may have changed it
    return this._snapshot();
  }

  _snapshot() {
    const mods = {};
    for (const def of MOD_DEFS) mods[def.id] = this._inspectMod(def);
    const found = isGameDir(this.gameDir);
    return {
      gameRunning: this.gameRunning,
      gameFound: found,
      gameDir: this.gameDir,
      gameVersion: found ? gameVersion(this.gameDir) : "",
      builtFor: this.release.builtFor || "",
      sessionActive: !!this.sessionMods,
      stagedCount: this.staged.size,
      lastError: this.lastError,
      mods,
    };
  }

  async setDesired(id, enable) {
    const def = MOD_DEFS.find((d) => d.id === id);
    if (!def) return { ok: false, error: `Unknown mod: ${id}`, state: await this.getState() };
    this.lastError = "";
    this.gameRunning = await this.checkGameRunning();
    this.staged = this._loadStaged();
    const target = !!enable;
    try {
      if (!this._inspectMod(def).available) throw new Error(`Build missing for ${def.label}. Reinstall the Bureau.`);
      if (def.live && this.sessionMods?.includes(id)) {
        const flag = this._offFlag(def);
        fs.mkdirSync(path.dirname(flag), { recursive: true });
        if (target) fs.rmSync(flag, { force: true });
        else fs.writeFileSync(flag, "");
        this.log(`native-mods: ${id} ${target ? "shown" : "hidden"} live`);
      }
      if (target) this.staged.add(id); else this.staged.delete(id);
      this._saveStaged();
    } catch (e) {
      this.lastError = denied(e).message;
      const snap = this._snapshot();
      this.onChange(snap);
      return { ok: false, error: this.lastError, state: snap };
    }
    const snap = this._snapshot();
    this.onChange(snap);
    return { ok: true, state: snap };
  }
}

module.exports = { NativeMods, MOD_DEFS, isGameDir, gameVersion, compareVersions, sha256File };
