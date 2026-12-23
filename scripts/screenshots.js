// Renders the Bureau drawer offscreen with demo data and saves the README screenshots to docs/images.
//   cd app && npx electron ../scripts/screenshots.js
"use strict";
const { app, BrowserWindow } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const PAGE = path.join(__dirname, "..", "app", "src", "renderer", "index.html");
const OUT = path.join(__dirname, "..", "docs", "images");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const DEMO = (lang) => `(() => {
  if (${JSON.stringify(lang)} === "zh") {
    setLanguage("zh");
    $("giftList").replaceChildren();
    renderGifts();
  }
  const on = ["nativeSubtitles", "hideUid", "chestMarkers", "coreMarker", "safeCode", "muninHair"];
  for (const [id, m] of Object.entries(nativeState.mods)) Object.assign(m, { staged: on.includes(id), desired: on.includes(id), activeInSession: on.includes(id) });
  Object.assign(nativeState, { gameDir: "C:\\\\Games\\\\Silver Palace", gameVersion: "1.0.1.11", builtFor: "1.0.1.8" });
  renderMarkerLegend(async () => [{ title: "City & sewers", rows: [["chests", "Chests"], ["balloons", "Balloon chests"], ["postboxes", "Postboxes"], ["packages", "Lost packages"]].map(([key, label]) => ({ key, label, enabled: key !== "balloons" })) }]);
  $("previewSwitch")?.remove();
  sessionState = { ...sessionState, phase: "active_modded", loadedModIds: on, everlight: { ready: true } };
  syncNativeMods();
  const zh = ${JSON.stringify(lang)} === "zh";
  showChecklist([
    [zh ? "白日大道" : "Dayfair Way", "Chests", 7, 48], [zh ? "白日大道" : "Dayfair Way", "Lost packages", 2, 12],
    [zh ? "莫戈街" : "Morgue Street", "Chests", 0, 61], [zh ? "莫戈街" : "Morgue Street", "Lost packages", 0, 9],
  ].map((r) => r.join("\\t")).join("\\n"));
  document.querySelectorAll("#checklist details, #giftList details:first-child").forEach((d) => (d.open = true));
  updateGameStatus({ gameFound: true, bounds: { width: 2560, height: 1440 } });
  coffeeState = { available: true, running: true, stopping: false, last: "12:41:07 I claimed: Free Time now 142 (expected 142)" };
  combatState = { available: true, running: true, stopping: false, phase: "fighting", desired: true, hilbertRunning: false, gameRunning: true, parries: 14, dodges: 3 };
  gambitState = { available: true, running: true, stopping: false, phase: "playing", detail: "Round 7/12: 4210/6000", level: 105, wins: 4, losses: 0 };
  hilbertState = { available: true, running: false, phase: "complete", roomsCleared: 12, cardsPicked: 11, itemsBought: 6, vouchers: 40, progress: "12/12" };
  syncCombat();
  syncHilbert();
  syncGambit();
  syncCoffee();
})()`;

app.disableHardwareAcceleration();
app.whenReady().then(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const shots = [
    ["en", "gameplay"], ["en", "compendium"], ["en", "automation"], ["en", "settings"],
    ["zh", "gameplay"], ["zh", "compendium"], ["zh", "automation"], ["zh", "wardrobe"],
  ];
  const win = new BrowserWindow({ width: 505, height: 920, show: false, transparent: true, frame: false, webPreferences: { offscreen: true } });
  for (const [lang, view] of shots) {
    await win.loadFile(PAGE).catch(() => wait(500).then(() => win.loadFile(PAGE)));
    await wait(300);
    await win.webContents.executeJavaScript(DEMO(lang));
    await win.webContents.executeJavaScript(`switchView(${JSON.stringify(view)}); document.getElementById("drawer").classList.remove("open")`);
    await wait(700);
    const image = await win.webContents.capturePage();
    fs.writeFileSync(path.join(OUT, `${view}-${lang}.png`), image.toPNG());
  }
  // the desktop launcher (no game running)
  const big = new BrowserWindow({ width: 1320, height: 800, show: false, frame: false, webPreferences: { offscreen: true } });
  for (const lang of ["en", "zh"]) {
    await big.loadFile(PAGE);
    await wait(300);
    await big.webContents.executeJavaScript(DEMO(lang));
    await big.webContents.executeJavaScript(`sessionState = { ...sessionState, phase: "idle", loadedModIds: [] };
      for (const m of Object.values(nativeState.mods)) m.activeInSession = false;
      syncNativeMods();
      updateGameStatus({ gameFound: false }); switchView("interface"); document.getElementById("drawer").classList.remove("open")`);
    await wait(900);
    fs.writeFileSync(path.join(OUT, `launcher-${lang}.png`), (await big.webContents.capturePage()).toPNG());
  }
  app.quit();
});
