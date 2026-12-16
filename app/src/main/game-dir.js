// Finds the "Silver Palace" folder: the launcher's uninstall entry first, then the usual install paths.
"use strict";

const { execFile } = require("node:child_process");
const path = require("node:path");
const { isGameDir } = require("./native-mods");

const UNINSTALL = "Microsoft\\Windows\\CurrentVersion\\Uninstall\\SilverPalaceLauncherGlobal";
const KEYS = [`HKLM\\SOFTWARE\\WOW6432Node\\${UNINSTALL}`, `HKLM\\SOFTWARE\\${UNINSTALL}`, `HKCU\\SOFTWARE\\${UNINSTALL}`];
const USUAL = ["SilverPalaceLauncherGlobal", "Program Files\\SilverPalaceLauncherGlobal", "Program Files (x86)\\SilverPalaceLauncherGlobal", "Games\\SilverPalaceLauncherGlobal"];

function installLocation(key) {
  return new Promise((resolve) => {
    execFile("reg.exe", ["query", key, "/v", "InstallLocation"], { windowsHide: true, timeout: 4000 }, (err, stdout) => {
      resolve(err ? "" : ((stdout || "").match(/InstallLocation\s+REG_\w+\s+(.+)/) || [])[1]?.trim() || "");
    });
  });
}

/** The "Silver Palace" folder for a folder the user picked: the launcher folder, the game folder or one inside it. */
function normalize(dir) {
  if (!dir) return "";
  for (const candidate of [dir, path.join(dir, "Silver Palace"), path.dirname(dir), path.dirname(path.dirname(dir))]) {
    if (isGameDir(candidate)) return candidate;
  }
  return "";
}

async function findGameDir() {
  for (const key of KEYS) {
    const found = normalize(await installLocation(key));
    if (found) return found;
  }
  for (const drive of "CDEFGHIJKLMNOPQRSTUVWXYZ") {
    for (const rel of USUAL) {
      const found = normalize(`${drive}:\\${rel}`);
      if (found) return found;
    }
  }
  return "";
}

module.exports = { findGameDir, normalize };
