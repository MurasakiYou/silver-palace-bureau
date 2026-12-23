// Atomic JSON settings for Silver Palace Bureau (%APPDATA%\Silver Palace Bureau\settings.json).
"use strict";
const fs = require("node:fs");
const path = require("node:path");

const DEFAULTS = Object.freeze({
  hotkey: "Alt+D",
  launcherExe: "",
  gameDir: "", // the "Silver Palace" folder; found automatically when empty
  language: "", // "en" or "zh"; empty follows Windows
  checkUpdates: true,
  closeWithGame: true,
  muteInBackground: false,
  activeTab: "interface",
  coffeeDaily: false,
  coffeeTime: "12:00",
  coffeeDay: "", // last day the daily run finished
  combatEnabled: false, // Combat Assist; F9 in game and the Bureau switch both change it
  combatParry: true,
  combatDodge: true,
  combatLock: true,
  combatBg: true,
  hilbertAvoidElite: true,
  hilbertAutoCheckout: true,
  hilbertAutoShop: true,
  hilbertSpendVitality: false, // last room's Check-In Incentives cost Vitality: only when the user turns it on
  gambitClaim: false, // Scarlet Gambit's repeat rewards cost Free Time: only when the user turns it on
  auroraMode: false,
  everlightLoader: "dbghelp.dll", // the wrapper DLL that loads Everlight for a modded session
});
const CHOICES = { everlightLoader: ["dbghelp.dll", "winhttp.dll", "winmm.dll"] };
const valid = (k, v) => k in DEFAULTS && typeof v === typeof DEFAULTS[k] && (!CHOICES[k] || CHOICES[k].includes(v));

function open(file, report = () => {}) {
  const data = { ...DEFAULTS };
  try {
    const raw = JSON.parse(fs.readFileSync(file, "utf8"));
    if (raw && typeof raw === "object" && !Array.isArray(raw)) {
      for (const [k, v] of Object.entries(raw)) {
        if (valid(k, v)) data[k] = v;
      }
    }
  } catch (e) {
    if (e.code !== "ENOENT") report(`settings unreadable (${e.message}); using defaults`);
  }
  if (!data.hotkey.trim()) data.hotkey = DEFAULTS.hotkey;

  const save = (patch = {}) => {
    for (const [k, v] of Object.entries(patch)) {
      if (valid(k, v)) data[k] = v;
    }
    const tmp = `${file}.tmp`;
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + "\n", "utf8");
      fs.renameSync(tmp, file);
      return true;
    } catch (e) {
      report(`settings save failed (${e.message})`);
      return false;
    }
  };

  return { data, save };
}

module.exports = { open, DEFAULTS };
