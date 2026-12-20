// Finds the "Silver Palace" folder: the launcher's uninstall entry first, then the usual install paths.
"use strict";

const { execFile } = require("node:child_process");
const path = require("node:path");
const { isGameDir } = require("./native-mods");

const CLIENTS = ["SilverPalaceLauncherGlobal", "SilverPalaceLauncherCN"];
const KEYS = CLIENTS.flatMap(client =>
  ["HKLM\\SOFTWARE\\WOW6432Node", "HKLM\\SOFTWARE", "HKCU\\SOFTWARE"].map(prefix =>
    prefix + "\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + client));
const USUAL = CLIENTS.flatMap(client =>
  ["", "Program Files", "Program Files (x86)", "Games", "game"].map(dir => path.join(dir, client)));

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
  // Some CN installs retain an old copy next to SilverPalaceGames. Prefer the nested current client.
  const cnLauncher = path.basename(dir).toLowerCase() === "silverpalacelaunchercn";
  const base = cnLauncher ? path.join(path.dirname(dir), "Silver Palace") : dir;
  for (const candidate of [
    path.join(base, "SilverPalaceGames", "Silver Palace"),
    path.join(dir, "Silver Palace", "SilverPalaceGames", "Silver Palace"),
    dir, path.join(dir, "Silver Palace"), base, path.dirname(dir), path.dirname(path.dirname(dir)),
  ]) {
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
