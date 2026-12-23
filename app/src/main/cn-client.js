"use strict";
const fs = require("node:fs");
const path = require("node:path");

const { isCNLauncher: isCN } = require("./mod-session");
const ATLAS = "gucia-1.0.2";
const KINDS = ["chest", "post", "find", "plant", "quest", "puzzle", "safe"];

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

module.exports = { ATLAS, KINDS, isCN, loadMap, checklist, mapPrefs };
