"use strict";
// Map legend: one live switch per marker kind. The marker scripts read <game>/SilverPalace/Saved/Bureau/marker_<key>.off.
const fs = require("node:fs");
const path = require("node:path");

const groups = [
  ["City & sewers", [
    ["chests", "Chests"], ["balloons", "Balloon chests"],
    ["postboxes", "Postboxes"], ["packages", "Lost packages"],
    ["pins", "Locked Cognito Pins"],
  ]],
  ["Compendium", [
    ["paintings", "Paintings"], ["records", "Records"],
    ["curations", "Classical Curations"],
    ["gossip", "Words on the Street · NPC"],
    ["curationTalk", "Classical Curation · NPC"],
  ]],
  ["Activities", [
    ["unknown", "Undiscovered activities"], ["games", "Mini-games"],
    ["explore", "Exploration events"], ["nightmares", "Nightmare entrances"],
  ]],
  ["Active puzzles · requires Puzzle item markers", [
    ["cores", "Electrified Cores"], ["pieces", "Objects, shards & Voltacells"],
  ]],
  ["Inside Nightmares · requires both marker mods", [
    ["dreamChests", "Nightmare chests"], ["dreamPackages", "Nightmare packages"],
  ]],
];
const keys = new Set(groups.flatMap(([, rows]) => rows.map(([key]) => key)));
function flag(dir, key) {
  if (!keys.has(key)) throw new Error("Unknown marker category");
  if (!dir) throw new Error("Choose the game folder first");
  return path.join(dir, "marker_" + key + ".off");
}
function setCategory(dir, key, enabled) {
  if (typeof enabled !== "boolean") throw new TypeError("Expected a boolean");
  const file = flag(dir, key);
  if (enabled) fs.rmSync(file, { force: true });
  else {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, "");
  }
}
function legend(dir) {
  return groups.map(([title, rows]) => ({
    title,
    rows: rows.map(([key, label]) => ({ key, label, enabled: !dir || !fs.existsSync(flag(dir, key)) })),
  }));
}
module.exports = { legend, setCategory };
