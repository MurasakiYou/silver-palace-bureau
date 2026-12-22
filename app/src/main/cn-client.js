"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const { isCNLauncher: isCN } = require("./mod-session");
const ATLAS = "gucia-1.0.2";
const MAP_OPTIONS = {
  chestMarkers: ["chest", "post", "find", "plant", "quest"],
  coreMarker: ["puzzle"], safeCode: ["safe"],
};
const VISUAL = ["hideUid", "nativeSubtitles", "muninHair", "muninCurl"];
const CAMERA = ["cameraUnlock", "solidCharacters"];
const STATES = new Set(["off", "wait", "sent", "restart", "error", "hidden"]);
const KINDS = Object.values(MAP_OPTIONS).flat();

function atomicWrite(file, text) {
  const temp = path.join(path.dirname(file), randomUUID() + ".tmp");
  fs.writeFileSync(temp, text, { flag: "wx" });
  try { fs.renameSync(temp, file); }
  catch (error) { fs.unlinkSync(temp); throw error; }
}

function companion(gameDir) {
  return path.join(gameDir, "SilverPalace", "Binaries", "Win64", "ue4ss", "Mods", "BureauCNCamera");
}

// Only the Lua source and default options are shipped. Never install a loader, replace
// a user's mod or edit their mods.txt. UE4SS supports enabled.txt for individual mods.
function installCompanion(gameDir, source) {
  const target = companion(gameDir);
  if (!fs.existsSync(path.join(target, "..", "..", "UE4SS.dll"))) throw Error("UE4SS is missing");
  if (fs.existsSync(target)) throw Error("Companion already exists");
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const stage = fs.mkdtempSync(path.join(target, "..", "..", "BureauCN-stage-"));
  const files = ["Scripts/main.lua", "Scripts/visuals.lua", "switches.txt", "visuals.txt"];
  fs.mkdirSync(path.join(stage, "Scripts"));
  for (const file of files) {
    const data = fs.readFileSync(path.join(source, file));
    fs.writeFileSync(path.join(stage, file), data, { flag: "wx" });
    if (!data.equals(fs.readFileSync(path.join(stage, file)))) throw Error("Copy failed");
  }
  fs.writeFileSync(path.join(stage, "enabled.txt"), "", { flag: "wx" });
  fs.renameSync(stage, target);
}

function readSwitches(root, options, config, status, playing, key, enabled) {
  const file = path.join(root, config);
  const result = {};
  const index = options.indexOf(key);
  if (!fs.existsSync(file)) {
    if (index >= 0) throw Error("Missing CN companion");
    return result;
  }
  let bits = fs.readFileSync(file, "utf8").trim();
  if (bits.length !== options.length || /[^01]/.test(bits)) throw Error("Invalid CN options");
  if (index >= 0) {
    bits = bits.slice(0, index) + Number(enabled) + bits.slice(index + 1);
    atomicWrite(file, bits + "\n");
  }
  let states = options.map(() => playing ? "pending" : "idle");
  if (playing) {
    try {
      const report = path.join(root, status);
      const age = Date.now() - Math.floor(fs.statSync(report).mtimeMs);
      const [ack, ...values] = fs.readFileSync(report, "utf8").trim().split(" ");
      // Windows file timestamps and Date.now() can disagree briefly after a write.
      if (age >= -1000 && age < 9000 && values.length === options.length && values.every(v => STATES.has(v))
          && (ack === bits || (ack === "?".repeat(options.length) && values.every(v => v === "error")))) states = values;
    } catch { /* No heartbeat yet. */ }
  }
  options.forEach((id, i) => { result[id] = { desired: bits[i] === "1", state: states[i] }; });
  return result;
}

function loadMap(dir) {
  const file = path.join(dir, ATLAS, "atlas.json");
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : null;
}

function mapPrefs(dir) {
  const file = path.join(dir, "cn-map.json");
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : {};
}

function checklist(db, prefs) {
  if (!db) return "";
  const done = new Set(prefs.done || []), counts = new Map();
  for (const p of db.points) {
    const key = p.sub + "\t" + p.name;
    if (!counts.has(key)) counts.set(key, [0, 0]);
    const count = counts.get(key);
    count[1]++;
    if (!done.has(p.id)) count[0]++;
  }
  return Array.from(counts, ([key, [left, total]]) => [key, left, total].join("\t")).join("\n");
}

function cnState(ctx, key, enabled) {
  const { gameDir, launcherExe, cn = isCN(launcherExe), playing, userDir } = ctx;
  if (!gameDir || !cn) return null;
  if (key !== undefined && (![...CAMERA, ...VISUAL, ...Object.keys(MAP_OPTIONS)].includes(key) || typeof enabled !== "boolean")) {
    throw Error("Invalid CN option");
  }
  const root = companion(gameDir);
  const installed = fs.existsSync(path.join(root, "Scripts", "main.lua"));
  const map = fs.existsSync(path.join(userDir, ATLAS, "atlas.json"));
  const mods = {};
  if (installed) {
    Object.assign(mods, readSwitches(root, CAMERA, "switches.txt", "status.txt", playing, key, enabled),
      readSwitches(root, VISUAL, "visuals.txt", "visual-status.txt", playing, key, enabled));
  } else if (CAMERA.includes(key) || VISUAL.includes(key)) throw Error("Missing CN companion");
  if (map) {
    const prefs = mapPrefs(userDir);
    const kinds = new Set(prefs.kinds || ["chest", "puzzle", "safe", "post", "find"]);
    if (Object.hasOwn(MAP_OPTIONS, key)) {
      for (const kind of MAP_OPTIONS[key]) enabled ? kinds.add(kind) : kinds.delete(kind);
      if (enabled) { prefs.hud = true; prefs.enabled = true; }
      prefs.kinds = [...kinds];
      atomicWrite(path.join(userDir, "cn-map.json"), JSON.stringify(prefs) + "\n");
    }
    for (const [id, group] of Object.entries(MAP_OPTIONS)) {
      const desired = prefs.enabled !== false && prefs.hud !== false && group.some(kind => kinds.has(kind));
      mods[id] = { desired, state: desired ? "map" : "off" };
    }
  } else if (Object.hasOwn(MAP_OPTIONS, key)) throw Error("Missing CN map");
  return { installed, map, mods, loader: fs.existsSync(path.join(root, "..", "..", "UE4SS.dll")) };
}
module.exports = { ATLAS, KINDS, isCN, installCompanion, cnState, loadMap, checklist, mapPrefs };
