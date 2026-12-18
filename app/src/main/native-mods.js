// Installs and removes the bundled mods (pak/utoc/ucas files) in Silver Palace's Content/Paks.
// - Every file is checked against its build's SHA256SUMS.json before and after copying.
// - Applies immediately while Silver Palace is closed; while it runs, the change is queued in
//   <state>/queue.json and applied as soon as every SilverPalaceClient process has exited.
// - Live mods hide themselves in the running game while <game>/SilverPalace/Saved/Bureau/<id>.off exists.
// - Files from an older Bureau release are recognised by <build>/previous/*/SHA256SUMS.json and updated.
"use strict";

const crypto = require("node:crypto");
const { execFile } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const POLL_MS = 450;
const EXE = path.join("SilverPalace", "Binaries", "Win64", "SilverPalaceClient-Win64-Shipping.exe");

// Defs sharing a packRel edit the same game package, so only one build can be installed for them:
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

// From this game version on, the game unloads every pak it did not ship at startup and logs their names, so the
// mods do nothing and only leave a trace. Turning them on is refused; turning them off still works.
const MODS_BLOCKED_FROM = "1.0.1.9";

function compareVersions(a, b) {
  const pa = String(a || "").split(".").map(Number), pb = String(b || "").split(".").map(Number);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d;
  }
  return 0;
}

class NativeMods {
  /** modsDir holds the builds; opts.gameDir is the "Silver Palace" folder; opts.stateDir keeps the queue. */
  constructor(modsDir, log = () => {}, opts = {}) {
    this.modsDir = modsDir;
    this.log = log;
    this.queueFile = path.join(opts.stateDir || modsDir, "queue.json");
    this.checkGameRunning = opts.checkGameRunning || defaultCheckGameRunning;
    this.onChange = opts.onChange || (() => {});
    this.onApplied = opts.onApplied || (() => {});
    this.setGameDir(opts.gameDir || "");
    this.pending = this._loadQueue(); // { [id]: boolean }
    this.lastError = "";
    this.applying = false;
    this.gameRunning = false;
    this.timer = null;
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

  _loadQueue() {
    try {
      const raw = JSON.parse(fs.readFileSync(this.queueFile, "utf8"));
      const clean = {};
      for (const def of MOD_DEFS) if (typeof raw?.[def.id] === "boolean") clean[def.id] = raw[def.id];
      return clean;
    } catch {
      return {};
    }
  }

  _saveQueue() {
    try {
      if (Object.keys(this.pending).length === 0) {
        fs.rmSync(this.queueFile, { force: true });
        return;
      }
      fs.mkdirSync(path.dirname(this.queueFile), { recursive: true });
      const tmp = `${this.queueFile}.tmp`;
      fs.writeFileSync(tmp, JSON.stringify(this.pending, null, 2) + "\n", "utf8");
      fs.renameSync(tmp, this.queueFile);
    } catch (e) {
      this.log(`native-mods: queue save failed (${e.message})`);
    }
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

  _hashes(names) {
    const hashes = {};
    for (const name of names) {
      try { hashes[name] = sha256File(path.join(this.paksDir, name)); } catch {}
    }
    return hashes;
  }

  /** The pack's builds by variant, and which one is installed (null: none, or an unknown build).
   *  `old` is set instead when the installed files are a build of an older release. */
  _readPack(def) {
    const pack = MOD_DEFS.filter((d) => d.packRel === def.packRel);
    const builds = {};
    for (const v of [...pack.map((d) => d.variant), "both"]) {
      builds[v] = this._readManifest(path.join(def.packRel, v, "build"));
      if (!builds[v]) return null;
    }
    const names = Object.keys(builds.both.manifest.files);
    const hashes = this._hashes(names);
    const matches = (b) => !!b && names.every((n) => hashes[n] && hashes[n] === b.manifest.files[n]?.sha256);
    const present = Object.keys(hashes).length > 0;
    const installed = Object.keys(builds).find((v) => matches(builds[v])) || null;
    let old = null;
    if (present && !installed) {
      for (const variant of Object.keys(builds)) {
        for (const build of this._previous(path.join(def.packRel, variant, "build"))) {
          if (matches(build)) old = { variant, build };
        }
      }
    }
    return { pack, builds, installed, old, present };
  }

  /** Variant to install once the queue is applied; `change` is an { id: boolean } override. "" = none. */
  _targetVariant({ pack, installed, old }, change = {}) {
    installed ||= old?.variant;
    const on = pack.filter((d) =>
      change[d.id] ?? this.pending[d.id] ?? (installed === "both" || installed === d.variant));
    return on.length > 1 ? "both" : on.length ? on[0].variant : "";
  }

  _offFlag(def) {
    return path.join(this.gameDir, "SilverPalace", "Saved", "Bureau", `${def.id}.off`);
  }

  _info(def, fields) {
    return {
      id: def.id, label: def.label, beta: !!def.beta, live: !!def.live, version: "",
      available: false, installed: false, partial: false, hashMismatch: false, hidden: false,
      desired: false, pending: false, ...fields,
    };
  }

  _inspectMod(def) {
    if (def.packRel) {
      const pack = this._readPack(def);
      if (!pack) return this._info(def, {});
      const installed = pack.installed === "both" || pack.installed === def.variant;
      const outdated = pack.old?.variant === "both" || pack.old?.variant === def.variant;
      const pending = typeof this.pending[def.id] === "boolean" && this.pending[def.id] !== installed;
      return this._info(def, {
        version: String(pack.builds[def.variant].manifest.version || "").trim(),
        available: true,
        installed,
        partial: pack.present && !pack.installed && !pack.old,
        hashMismatch: pack.old ? outdated : pack.present && !pack.installed,
        desired: pending || outdated ? this.pending[def.id] ?? true : installed,
        pending,
      });
    }
    const loaded = this._readManifest(def.buildRel);
    if (!loaded) return this._info(def, {});
    const names = Object.keys(loaded.manifest.files);
    const hashes = this._hashes(names);
    const current = names.every((n) => hashes[n] === loaded.manifest.files[n].sha256);
    const old = !current && this._previous(def.buildRel).some((b) => names.every((n) => hashes[n] && hashes[n] === b.manifest.files[n]?.sha256));
    const present = Object.keys(hashes).length;
    const installed = current;
    const pending = typeof this.pending[def.id] === "boolean" && this.pending[def.id] !== installed;
    const hidden = !!def.live && (installed || old) && fs.existsSync(this._offFlag(def));
    return this._info(def, {
      version: String(loaded.manifest.version || "").trim(),
      available: true,
      installed,
      partial: present > 0 && !current && !old,
      hashMismatch: present > 0 && !current,
      hidden,
      desired: pending ? this.pending[def.id] : (installed || old) && !hidden,
      pending,
    });
  }

  /** Files of `build` may be removed if they are ours: this build's or an older release's. */
  _removable(buildRel, name, sha) {
    const builds = [this._readManifest(buildRel), ...this._previous(buildRel)].filter(Boolean);
    return builds.some((b) => b.manifest.files[name]?.sha256 === sha);
  }

  _applySingleSync(def, enable) {
    if (!isGameDir(this.gameDir)) throw new Error("Choose your Silver Palace folder in Settings first.");
    let loaded, buildRel = def.buildRel;
    if (def.packRel) {
      const pack = this._readPack(def);
      if (!pack) throw new Error(`Build missing for ${def.label}.`);
      const target = this._targetVariant(pack, { [def.id]: enable });
      if (!target && !pack.present) return;
      if (!target && !pack.installed && !pack.old) throw new Error(`Refusing to remove ${def.label}: the installed files match no build.`);
      const variant = target || pack.installed || pack.old.variant;
      buildRel = path.join(def.packRel, variant, "build");
      loaded = target || pack.installed ? pack.builds[variant] : pack.old.build;
      enable = !!target; // turning one feature off installs the other one's build
    } else {
      loaded = this._readManifest(buildRel);
    }
    if (!loaded) throw new Error(`Build missing for ${def.label}.`);
    const entries = Object.entries(loaded.manifest.files);

    if (enable) {
      try { fs.mkdirSync(this.paksDir, { recursive: true }); } catch (e) { throw denied(e); }
      for (const [name, meta] of entries) {
        const src = path.join(loaded.buildDir, name);
        const dst = path.join(this.paksDir, name);
        if (!fs.existsSync(src)) throw new Error(`Missing build file: ${name}`);
        if (sha256File(src) !== meta.sha256) throw new Error(`Build file damaged: ${name}. Reinstall the Bureau.`);
        try { fs.copyFileSync(src, dst); } catch (e) { throw denied(e); }
        if (sha256File(dst) !== meta.sha256) throw new Error(`Installed file damaged: ${name}`);
      }
      this.log(`native-mods: installed ${def.id}${def.packRel ? ` (${loaded.manifest.variant} build)` : ""}`);
    } else {
      for (const [name] of entries) {
        const dst = path.join(this.paksDir, name);
        if (!fs.existsSync(dst)) continue;
        if (!this._removable(buildRel, name, sha256File(dst))) {
          throw new Error(`Refusing to remove ${name}: it is not a file this Bureau installed.`);
        }
        try { fs.unlinkSync(dst); } catch (e) { throw denied(e); }
      }
      this.log(`native-mods: removed ${def.id}`);
    }
  }

  async getState() {
    this.gameRunning = await this.checkGameRunning();
    return this._snapshot();
  }

  _snapshot() {
    const mods = {};
    let pendingCount = 0;
    for (const def of MOD_DEFS) {
      const info = this._inspectMod(def);
      mods[def.id] = info;
      if (info.pending) pendingCount++;
    }
    const found = isGameDir(this.gameDir);
    const version = found ? gameVersion(this.gameDir) : "";
    const builtFor = this.release.builtFor || "";
    return {
      gameRunning: this.gameRunning,
      gameFound: found,
      gameDir: this.gameDir,
      gameVersion: version,
      builtFor,
      gameNewer: !!(version && builtFor && compareVersions(version, builtFor) > 0),
      modsBlocked: !!(version && compareVersions(version, MODS_BLOCKED_FROM) >= 0),
      pendingCount,
      lastError: this.lastError,
      mods,
    };
  }

  /** Queue an update for every mod whose installed files come from an older Bureau release. */
  queueUpdates() {
    for (const def of MOD_DEFS) {
      const info = this._inspectMod(def);
      if (info.hashMismatch && !info.partial && info.desired && typeof this.pending[def.id] !== "boolean") {
        this.pending[def.id] = true;
        this.log(`native-mods: ${def.id} is from an older release; update queued`);
      }
    }
    this._saveQueue();
  }

  async setDesired(id, enable) {
    const def = MOD_DEFS.find((d) => d.id === id);
    if (!def) return { ok: false, error: `Unknown mod: ${id}`, state: await this.getState() };

    const target = !!enable;
    this.lastError = "";
    this.pending = this._loadQueue(); // the MCP server may have queued changes too
    this.gameRunning = await this.checkGameRunning();
    const fail = (error) => {
      this.lastError = error;
      const snap = this._snapshot();
      this.onChange(snap);
      return { ok: false, error, state: snap };
    };
    const done = (queued) => {
      const snap = this._snapshot();
      this.onChange(snap);
      return { ok: true, applied: !queued, queued, state: snap };
    };
    if (target && isGameDir(this.gameDir) && compareVersions(gameVersion(this.gameDir), MODS_BLOCKED_FROM) >= 0) {
      return fail(`Silver Palace ${MODS_BLOCKED_FROM} and later unload every mod at startup, so in-game mods are paused.`);
    }

    if (!isGameDir(this.gameDir)) return fail("Choose your Silver Palace folder in Settings first.");
    const current = this._inspectMod(def);
    if (!current.available) return fail(`Build missing for ${def.label}. Reinstall the Bureau.`);

    if (def.live && (target || current.installed)) {
      const flag = this._offFlag(def);
      try {
        fs.mkdirSync(path.dirname(flag), { recursive: true });
        if (target) fs.rmSync(flag, { force: true });
        else fs.writeFileSync(flag, "");
      } catch (e) {
        return fail(denied(e).message);
      }
      if (current.installed) {
        delete this.pending[id];
        this._saveQueue();
        this.log(`native-mods: ${id} ${target ? "shown" : "hidden"} live`);
        return done(false);
      }
    }

    // Flipped back to what is installed: just cancel any queued change.
    if (current.installed === target && !current.hashMismatch) {
      delete this.pending[id];
      this._saveQueue();
      return done(false);
    }

    if (this.gameRunning) {
      this.pending[id] = target;
      this._saveQueue();
      this.startWatcher();
      this.log(`native-mods: queued ${id}=${target} (waiting for Silver Palace to close)`);
      return done(true);
    }

    try {
      this._applySingleSync(def, target);
      delete this.pending[id];
      this._saveQueue();
      return done(false);
    } catch (e) {
      this.log(`native-mods: apply failed for ${id} (${e.message})`);
      return fail(e.message);
    }
  }

  async flushPending() {
    if (this.applying) return this._snapshot();
    this.pending = this._loadQueue();
    if (!Object.keys(this.pending).length) return this._snapshot();

    this.applying = true;
    this.lastError = "";
    const applied = [];
    try {
      this.gameRunning = await this.checkGameRunning();
      if (this.gameRunning || !isGameDir(this.gameDir)) return this._snapshot();

      for (const id of Object.keys(this.pending)) {
        const def = MOD_DEFS.find((d) => d.id === id);
        const want = this.pending[id];
        if (!def || typeof want !== "boolean") {
          delete this.pending[id];
          continue;
        }
        try {
          this._applySingleSync(def, want);
          applied.push({ id, label: def.label, enabled: want });
          delete this.pending[id];
        } catch (e) {
          this.lastError = e.message;
          this.log(`native-mods: queued apply failed for ${id} (${e.message})`);
        }
      }
      this._saveQueue();
      const snap = this._snapshot();
      if (applied.length) this.onApplied(applied, snap);
      this.onChange(snap);
      if (Object.keys(this.pending).length === 0) this.stopWatcher();
      return snap;
    } finally {
      this.applying = false;
    }
  }

  startWatcher() {
    if (this.timer || Object.keys(this.pending).length === 0) return;
    this.timer = setInterval(() => this.flushPending().catch(() => {}), POLL_MS);
    if (this.timer.unref) this.timer.unref();
  }

  stopWatcher() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}

module.exports = { NativeMods, MOD_DEFS, MODS_BLOCKED_FROM, isGameDir, gameVersion, compareVersions };
