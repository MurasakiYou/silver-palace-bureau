// Silver Palace Bureau: a desktop launcher while the game is closed and an overlay drawer laid over the game
// window while it runs (Alt+D by default). Play starts the game with the chosen mods for that session only
// (mod-session.js), live mods switch in the running game, and the helpers run the out-of-game automation.
"use strict";
const { app, BrowserWindow, clipboard, dialog, globalShortcut, ipcMain, screen, shell, Tray, Menu, nativeImage, powerMonitor } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const Settings = require("./settings");
const { NativeMods, isGameDir } = require("./native-mods");
const { isCN } = require("./cn-client");
const guide = require("./cn-guide");
let cnGuide;
const cnClient = () => !!nativeMods?.gameDir && (isCN(modSession?.launcherExe) || isCN(findLauncher(nativeMods.gameDir)));
const markers = require("./marker-legend");
const { ModSession, isLauncher, findLauncher } = require("./mod-session");
const { findGameDir, normalize } = require("./game-dir");
const coffeeBot = require("./coffee-bot");
const combatBot = require("./combat-bot");
const hilbertBot = require("./hilbert-bot");
const gambitBot = require("./gambit-bot");
const { createBgMute, gameFocused } = require("./bg-mute");

const REPO = "MurasakiYou/silver-palace-bureau";
const ROOT = path.join(__dirname, "..", "..");
const PAGE = path.join(ROOT, "src", "renderer", "index.html");
const PRELOAD = path.join(ROOT, "src", "preload", "preload.js");
const TRAY_PNG = path.join(ROOT, "src", "renderer", "assets", "tray.png");
const MCP_SERVER = path.join(ROOT, "src", "mcp", "server.js");
// Packaged: resources/mods and resources/bot. From source: build/resources, which scripts/release.ps1 fills.
const RESOURCES = app.isPackaged ? process.resourcesPath : path.join(ROOT, "..", "build", "resources");
const USER_DIR = app.getPath("userData");
const SETTINGS_FILE = path.join(USER_DIR, "settings.json");
const LOG_FILE = path.join(USER_DIR, "logs", "bureau.log");

const NO_GAME = process.argv.includes("--no-game");
const BACKGROUND = process.argv.includes("--background"); // started with Windows: wait in the tray
const launchArg = (argv) => (argv.includes("--launch-modded") ? "modded" : argv.includes("--launch-vanilla") ? "vanilla" : "");
const OPEN_ON_START = process.argv.includes("--open") || !(BACKGROUND || launchArg(process.argv));
const DEBUG = process.argv.includes("--debug");
const HIDE_FALLBACK_MS = 350;
const FOLLOW_MS = 250;
const GAME_GONE_MS = 1000;
const BG_MUTE_MS = 350;
const STANDALONE = { width: 1320, height: 800 };

function log(msg) {
  try {
    fs.mkdirSync(path.dirname(LOG_FILE), { recursive: true });
    fs.appendFileSync(LOG_FILE, `${new Date().toISOString()} ${String(msg).replace(/\s*[\r\n]+\s*/g, " | ")}\n`);
  } catch {}
}
const debug = (msg) => { if (DEBUG) log(msg); };
process.on("uncaughtException", (e) => log(`uncaught: ${e.stack || e}`));
process.on("unhandledRejection", (e) => log(`unhandled: ${e && e.stack ? e.stack : e}`));

if (!app.requestSingleInstanceLock()) {
  app.quit();
  process.exit(0);
}

let game = null;
let settings = null;
let nativeMods = null;
let modSession = null;
let sessionNotice = ""; // shown in the exit toast instead of a toast of its own
let coffee = null;
let combat = null;
let hilbert = null;
let gambit = null;
let bgMute = null;
let win = null;
let ownHwnd = 0;
let tray = null;
let quitting = false;
let activeHotkey = null;
let state = "hidden"; // "hidden" | "shown" | "hiding"
let rendererReady = false;
let pendingShow = false;
let hideTimer = null;
let followTimer = null;
let prevForeground = 0;
let placedFor = null;
let placedRect = null;
let status = { mode: "launcher", gameFound: false, gameTitle: "", bounds: null };
let gameSeen = false;
let gameGoneAt = 0;
let gameUp = false;
let update = { latest: "", url: `https://github.com/${REPO}/releases/latest`, available: false };

const alive = () => !!win && !win.isDestroyed();
const sameRect = (a, b) => !!a && !!b && a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;

function loadGameWindow() {
  try {
    return require("./game-window");
  } catch (e) {
    log(`koffi load failed, standalone placement only (${e.message})`);
    return {
      locate: () => null, handleOf: () => 0, windowRect: () => null,
      setWindowRect: () => false, excludeFromCapture: () => false,
      foreground: () => 0, activate: () => false, minimized: () => false,
    };
  }
}

function findGame() {
  if (NO_GAME || !game) return null;
  try { return game.locate(); } catch { return null; }
}

// ---------- hotkey ----------
const MODIFIERS = new Map(Object.entries({
  ctrl: "Ctrl", control: "Ctrl", alt: "Alt", shift: "Shift", super: "Super", meta: "Super",
}));
const RESERVED = new Set([
  "alt+tab", "alt+shift+tab", "alt+f4", "alt+esc", "alt+escape", "alt+space",
  "ctrl+esc", "ctrl+escape", "ctrl+shift+esc", "alt+ctrl+delete",
]);

function hotkeyProblem(accel) {
  if (typeof accel !== "string" || accel.length > 50) return "Invalid shortcut.";
  const parts = accel.split("+").map((s) => s.trim().toLowerCase()).filter(Boolean);
  if (!parts.length) return "Shortcut cannot be empty.";
  const key = parts.pop();
  if (MODIFIERS.has(key) || parts.some((m) => !MODIFIERS.has(m))) return "Use a modifier (Alt/Ctrl/Shift) + a key.";
  const mods = [...new Set(parts)].sort();
  if (!mods.length && !/^f([1-9]|1[0-9]|2[0-4])$/.test(key)) return "Add Alt, Ctrl, or Shift (or use a Function key).";
  if (RESERVED.has([...mods, key].join("+"))) return "Windows reserves that shortcut.";
  return null;
}

function registerHotkey(accel) {
  globalShortcut.unregisterAll();
  cnGuide?.resetShortcut();
  try {
    const ok = globalShortcut.register(accel, () => toggle("hotkey"));
    activeHotkey = ok ? accel : null;
    return ok ? "ok" : "taken";
  } catch {
    activeHotkey = null;
    return "invalid";
  }
}

// ---------- placement ----------
function placeOnGame(rect) {
  win.setBounds(screen.screenToDipRect(null, rect));
  let mine = game.windowRect(ownHwnd);
  if (mine && !sameRect(mine, rect) && game.setWindowRect(ownHwnd, rect)) {
    mine = game.windowRect(ownHwnd);
  }
  placedFor = rect;
  placedRect = mine;
}

function placeStandalone() {
  const wa = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  const width = Math.min(STANDALONE.width, wa.width - 32);
  const height = Math.min(STANDALONE.height, wa.height - 32);
  win.setBounds({
    x: Math.round(wa.x + (wa.width - width) / 2),
    y: Math.round(wa.y + (wa.height - height) / 2),
    width,
    height,
  });
  placedFor = null;
  placedRect = null;
}

function follow() {
  if (state === "hidden" || !alive()) { clearInterval(followTimer); followTimer = null; return; }
  const found = findGame();
  if (!!found !== status.gameFound) {
    if (found && (win.isMinimized() || !win.isFocused())) hideNow("game attached in background");
    configureWindow(found);
  } else if (found) {
    const mine = game.windowRect(ownHwnd);
    if (!sameRect(found.rect, placedFor) || (mine && placedRect && !sameRect(mine, placedRect))) {
      placeOnGame(found.rect);
    }
  }
  const next = windowStatus(found);
  if (next.gameFound !== status.gameFound || !sameRect(next.bounds, status.bounds)) {
    status = next;
    win.webContents.send("bureau:game", status);
  }
}

// A WPF toast: Windows notifications are muted by Focus Assist and Game Mode, which is exactly when this one matters.
function notifyWindows(title, message) {
  try {
    const script = path.join(__dirname, "notify_toast.ps1");
    const psExe = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
    const child = spawn(
      psExe,
      [
        "-STA", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
        "-File", script, "-Title", title, "-Message", message, "-DurationMs", "4500",
        "-IconPng", TRAY_PNG, "-LogFile", LOG_FILE,
      ],
      { stdio: "ignore", windowsHide: true }
    );
    return new Promise((resolve) => {
      const timeout = setTimeout(() => { child.kill(); resolve(); }, 12000);
      child.once("error", (err) => { clearTimeout(timeout); log(`notify spawn failed: ${err.message}`); resolve(); });
      child.once("close", () => { clearTimeout(timeout); resolve(); });
    });
  } catch (e) {
    log(`notify failed: ${e.message}`);
  }
}

// "Mute in background": every BG_MUTE_MS, plus on the switch and on game exit.
function syncMute() {
  if (!bgMute) return;
  const enabled = settings.data.muteInBackground && !quitting;
  let focused = true;
  if (enabled && gameUp) {
    const found = findGame();
    focused = gameFocused({ hwnd: found?.hwnd, fg: game.foreground(), ownHwnd, minimized: !found && game.minimized() });
  }
  bgMute.sync({ enabled, gameRunning: gameUp, focused });
}

// Every second while Silver Palace runs, every 3 s otherwise.
async function watchGame() {
  if (quitting) return;
  try {
    const procAlive = await nativeMods.checkGameRunning();
    if ((procAlive !== gameUp && nativeMods.auroraMode) || (!procAlive && nativeMods.auroraSession)) {
      nativeMods.onChange(await nativeMods.getState());
    }
    gameUp = procAlive;
    if (procAlive) {
      gameSeen = true;
      gameGoneAt = 0;
      await combat.keep(settings.data, settings.save, { game: true, hilbert: hilbert.busy() });
      await coffee.daily(settings.data, settings.save, powerMonitor.getSystemIdleTime());
      return;
    }
    coffee.stop(); // nothing left to play
    combat.stop();
    hilbert.stop();
    gambit.stop();
    syncMute();

    if (modSession.phase !== "idle") { gameGoneAt = 0; return; } // the session restores the game folder first
    if (BACKGROUND || !settings.data.closeWithGame || !gameSeen) return;
    const now = Date.now();
    if (!gameGoneAt) gameGoneAt = now;
    else if (now - gameGoneAt >= GAME_GONE_MS) {
      log("Silver Palace closed; showing exit notification");
      const msg = sessionNotice ? `${sessionNotice} The Bureau is closing.` : "Silver Palace closed. The Bureau is closing.";
      sessionNotice = "";
      await notifyWindows("Silver Palace Bureau", msg);
      if (quitting) return;
      if (!settings.data.closeWithGame || await nativeMods.checkGameRunning()) {
        gameGoneAt = 0;
        return;
      }
      quitting = true;
      app.quit();
    }
  } finally {
    if (!quitting) setTimeout(watchGame, gameUp ? 1000 : 3000);
  }
}

// ---------- play ----------
async function chooseLauncher() {
  const zh = settings.data.language === "zh" || (!settings.data.language && /^zh/i.test(app.getLocale()));
  const selected = await dialog.showOpenDialog(win, {
    title: zh ? "选择白银之城官方启动器 Launcher.exe" : "Choose the official Silver Palace launcher (Launcher.exe)",
    properties: ["openFile"], filters: [{ name: "Launcher.exe / SilverPalaceLauncherCN.exe / SilverPalaceLauncherGlobal.exe", extensions: ["exe"] }],
  });
  if (selected.canceled) return { ok: false };
  const file = selected.filePaths[0];
  if (!isLauncher(file)) return { ok: false, error: "Select Launcher.exe, SilverPalaceLauncherCN.exe or SilverPalaceLauncherGlobal.exe." };
  if (!settings.save({ launcherExe: file })) return { ok: false, error: "Could not save launcher settings." };
  modSession.opts.launcherExe = file;
  modSession.lastError = "";
  modSession._emit();
  return { ok: true };
}

async function launchSession(kind, opts) {
  if (updating) return { ok:false, error:"Update in progress" };
  if (!modSession) return { ok: false, error: "The Bureau is still starting." };
  if (modSession.gameDir && modSession.phase === "idle" && !isLauncher(modSession.launcherExe)) {
    open("launch");
    const choice = await chooseLauncher();
    if (!choice.ok) {
      modSession.lastError = choice.error || "Choose the official Silver Palace launcher in Settings.";
      modSession._emit();
      return { ok: false, error: modSession.lastError };
    }
  }
  const res = kind === "vanilla" ? await modSession.launchVanilla() : await modSession.launchModded(opts);
  if (!res.ok) open("launch"); // tray and command-line launches show why in the launch bar
  return res;
}

// ---------- updates ----------
const updater = require("./updater");
let updating = false;
let failedUpdate = process.argv.includes("--update-failed");
function showUpdate(changes) {
  Object.assign(update, changes);
  if (alive()) win.webContents.send("bureau:update", update);
}
async function applyUpdate() {
  if (updating || !update.file || !app.isPackaged || quitting) return;
  updating = true;
  const busy = async () => await nativeMods.checkGameRunning() || modSession.phase !== "idle" ||
    coffee.state().running || combat.state().running || hilbert.busy() || gambit.busy() || quitting;
  try {
    if (await busy()) return showUpdate({ phase:"busy" });
    showUpdate({ phase:"download", percent:0, bytes:0 });
    const language = settings.data.language || (/^zh/i.test(app.getLocale()) ? "zh" : "en");
    const started = await updater.prepare(update.file, {
      exe:process.execPath, latest:update.latest, language, logFile:LOG_FILE
    }, (percent, bytes) => {
      showUpdate({ phase:percent === 100 ? "preparing" : "download", percent, bytes });
      if (alive()) win.setProgressBar(percent / 100);
    }, busy);
    if (!started) return showUpdate({ phase:"busy" });
    quitting = true;
    app.quit();
  } catch (e) {
    log("Update failed: " + e.message);
    showUpdate({ phase:"failed" });
  } finally {
    if (alive()) win.setProgressBar(-1);
    updating = false;
  }
}
async function checkForUpdate() {
  if (!settings.data.checkUpdates) return;
  try {
    const res = await fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {
      headers: { "User-Agent": "silver-palace-bureau", Accept: "application/vnd.github+json" },
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) return;
    const json = await res.json();
    if (updating || !settings.data.checkUpdates) return;
    const next = updater.offer(json, app.getVersion());
    if (next) {
      if (!app.isPackaged) next.file = null;
      showUpdate({ ...next, phase:failedUpdate ? "failed" : "ready" });
      failedUpdate = false;
    }
  } catch (e) {
    debug(`update check failed: ${e.message}`);
  }
}

// ---------- show / hide ----------
function toggle(source) {
  if (!alive()) return;
  if (state === "hidden") show(source);
  else if (win.isMinimized()) win.restore();
  else if (state === "shown") requestHide(source);
}

function open(source) {
  if (!alive()) return;
  if (state === "hidden") show(source);
  else if (win.isMinimized()) win.restore();
  else if (state === "shown") win.focus();
}

function show(source) {
  if (state !== "hidden") return;
  if (!rendererReady) { pendingShow = true; return; }
  pendingShow = false;
  const found = findGame();
  prevForeground = game.foreground();
  configureWindow(found);
  status = windowStatus(found);
  state = "shown";
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
  win.webContents.send("bureau:show", status);
  clearInterval(followTimer);
  followTimer = setInterval(follow, FOLLOW_MS);
  debug(`shown (${source})`);
}

function requestHide(reason) {
  if (state !== "shown") return;
  state = "hiding";
  win.webContents.send("bureau:hide-request");
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => hideNow(`timeout (${reason})`), HIDE_FALLBACK_MS);
}

function hideNow(reason) {
  clearTimeout(hideTimer);
  hideTimer = null;
  clearInterval(followTimer);
  followTimer = null;
  if (state === "hidden" || !alive()) { state = "hidden"; return; }
  const hadFocus = win.isFocused();
  state = "hidden";
  win.hide();
  if (hadFocus && prevForeground && prevForeground !== ownHwnd) game.activate(prevForeground);
  prevForeground = 0;
  debug(`hidden (${reason})`);
}

// ---------- window & tray ----------
// No game: a movable desktop window in the taskbar. Game found: the overlay laid over it.
function configureWindow(found) {
  const overlay = !!found;
  win.setSkipTaskbar(overlay);
  if (overlay) win.setAlwaysOnTop(true, "screen-saver");
  else win.setAlwaysOnTop(false);
  win.setMovable(!overlay);
  win.setMinimizable(!overlay);
  if (overlay) placeOnGame(found.rect);
  else placeStandalone();
}

function windowStatus(found) {
  return { mode: found ? "overlay" : "launcher", gameFound: !!found, gameTitle: found ? found.title : "", bounds: win.getBounds() };
}

function createWindow() {
  win = new BrowserWindow({
    show: false,
    frame: false,
    transparent: true,
    backgroundColor: "#00000000",
    hasShadow: false,
    resizable: false,
    movable: true,
    minimizable: true,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: false,
    alwaysOnTop: false,
    title: "Silver Palace Bureau",
    ...STANDALONE,
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      backgroundThrottling: false,
    },
  });
  ownHwnd = game.handleOf(win.getNativeWindowHandle());
  game.excludeFromCapture(ownHwnd);
  const found = findGame();
  configureWindow(found);
  status = windowStatus(found);
  win.on("blur", () => { if (status.mode === "overlay") requestHide("blur"); });
  win.on("close", (e) => {
    if (quitting) return;
    e.preventDefault();
    if (state === "hidden") { quitting = true; app.quit(); }
    else requestHide("close");
  });
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (e) => e.preventDefault());
  win.loadFile(PAGE).catch((e) => log(`loadFile failed: ${e.message}`));
}

function createTray() {
  const icon = fs.existsSync(TRAY_PNG) ? nativeImage.createFromPath(TRAY_PNG) : nativeImage.createEmpty();
  tray = new Tray(icon);
  tray.setToolTip(`Silver Palace Bureau (${activeHotkey || settings.data.hotkey})`);
  const rebuildMenu = async () => {
    const nm = await nativeMods.getState();
    const ss = modSession.getState();
    const idle = ss.phase === "idle" && !nm.gameRunning;
    const menu = Menu.buildFromTemplate([
      { label: `Open Bureau  (${activeHotkey || settings.data.hotkey})`, click: () => open("tray") },
      { type: "separator" },
      { label: `Play Silver Palace (${nm.stagedCount} ${nm.stagedCount === 1 ? "mod" : "mods"})`, enabled: !nm.auroraMode && idle && nm.gameFound, click: () => launchSession("modded") },
      { label: "Standard Launch", enabled: idle && nm.gameFound, click: () => launchSession("vanilla") },
      ...(ss.stale || ss.phase === "waiting_launcher"
        ? [{ label: ss.phase === "waiting_launcher" ? "Cancel launch" : "Restore game folder", enabled: !nm.gameRunning, click: () => modSession.cleanup() }]
        : []),
      { type: "separator" },
      ...Object.values(nm.mods).map((m) => ({
        label: m.label + (m.nextLaunch ? " (next launch)" : ""),
        type: "checkbox",
        checked: m.desired,
        enabled: m.available && nm.gameFound,
        click: () => nativeMods.setDesired(m.id, !m.desired),
      })),
      { type: "separator" },
      { label: "Quit Bureau", click: () => { quitting = true; app.quit(); } },
    ]);
    tray.popUpContextMenu(menu);
  };
  tray.on("click", () => toggle("tray-click"));
  tray.on("right-click", () => { rebuildMenu(); });
}

// ---------- start with Windows ----------
const LOGIN_ARGS = ["--background"];
function autoStartState() {
  const s = app.getLoginItemSettings({ args: LOGIN_ARGS });
  return { enabled: !!s.openAtLogin, error: app.isPackaged ? "" : "Only the installed Bureau can start with Windows." };
}

function setGameDir(dir) {
  settings.save({ gameDir: dir });
  nativeMods.setGameDir(dir);
  log(`game folder: ${dir || "not found"}`);
  // mods the Bureau 1.0/1.1 installed straight into Content/Paks: the game unloads them, so take them out
  nativeMods.removeLegacy().then((r) => { if (!r.ok) log(`native-mods: legacy cleanup (${r.error})`); }).catch(() => {});
}

function mcpConfig() {
  return JSON.stringify({
    mcpServers: {
      "silver-palace-bureau": { command: process.execPath, args: [MCP_SERVER], env: { ELECTRON_RUN_AS_NODE: "1" } },
    },
  }, null, 2);
}

// ---------- IPC ----------
function wireIpc() {
  ipcMain.on("bureau:ready", () => {
    rendererReady = true;
    if (pendingShow || OPEN_ON_START) show("startup");
  });
  ipcMain.on("bureau:hide", () => hideNow("renderer"));
  ipcMain.on("bureau:minimize", () => { if (alive() && status.mode === "launcher") win.minimize(); });
  ipcMain.handle("bureau:get-meta", () => ({
    version: app.getVersion(),
    locale: app.getLocale(),
    settings: { ...settings.data },
    activeHotkey,
    status,
    autoStart: autoStartState(),
    update,
    bgMute: bgMute.state(),
  }));
  ipcMain.handle("bureau:save-settings", async (_e, patch) => {
    if (patch && typeof patch.hotkey === "string" && patch.hotkey !== settings.data.hotkey) {
      const prob = hotkeyProblem(patch.hotkey);
      if (prob) return { ok: false, error: prob, settings: { ...settings.data }, activeHotkey };
      const reg = registerHotkey(patch.hotkey);
      if (reg !== "ok") {
        registerHotkey(settings.data.hotkey);
        return { ok: false, error: reg === "taken" ? "Another app already uses that shortcut." : "Invalid shortcut.", settings: { ...settings.data }, activeHotkey };
      }
      if (tray) tray.setToolTip(`Silver Palace Bureau (${activeHotkey})`);
    }
    const { gameDir: _ignored, launcherExe: _launcher, ...rest } = patch || {}; // the folder only changes through choose-game-dir
    settings.save(rest);
    if ("auroraMode" in rest) {
      nativeMods.auroraMode = settings.data.auroraMode;
      nativeMods.onChange(await nativeMods.getState());
    }
    if (["combatParry", "combatDodge", "combatLock", "combatBg"].some((k) => k in rest) && combat.state().running) combat.restart();
    if (rest.checkUpdates) checkForUpdate();
    if (modSession.loaderDll !== settings.data.everlightLoader) {
      modSession.loaderDll = settings.data.everlightLoader;
      modSession._emit();
    }
    if (patch && "muteInBackground" in patch) syncMute();
    return { ok: true, settings: { ...settings.data }, activeHotkey };
  });
  const markerDir = () => isGameDir(nativeMods.gameDir) ? path.join(nativeMods.gameDir, "SilverPalace", "Saved", "Bureau") : null;
  ipcMain.handle("markers:legend", () => markers.legend(markerDir()));
  ipcMain.handle("markers:set", (_e, key, enabled) => markers.setCategory(markerDir(), key, enabled));
  ipcMain.handle("client:cn", async (event, action, key, enabled) => {
    if (!win || win.isDestroyed() || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) return null;
    if (!cnClient() || !isGameDir(nativeMods.gameDir)) return null;
    if (action === "download" || action === "import") {
      let archive;
      if (action === "import") {
        const choice = await dialog.showOpenDialog(win, { properties: ["openFile"], filters: [{name:"Gucia Library v1.0.2", extensions:["zip"]}] });
        if (choice.canceled) return null;
        archive = choice.filePaths[0];
      }
      return cnGuide.install(archive);
    } else if (action === "guide") {
      return cnGuide.save({ key, value: enabled });
    } else if (action === "open") {
      cnGuide.openMap(key);
      return true;
    } else if (action !== "options") return null;
    cnGuide.reload();
    const guide = cnGuide.summary();
    return { map: guide.installed, guide };
  });
  ipcMain.handle("native-mods:get-state", () => nativeMods.getState());
  ipcMain.handle("native-mods:set", (_e, id, enable) => nativeMods.setDesired(id, enable));
  ipcMain.handle("session:get", () => modSession.getState());
  ipcMain.handle("session:launch-modded", (_e, acceptExe) => launchSession("modded", { acceptExe: acceptExe === true }));
  ipcMain.handle("session:launch-vanilla", () => launchSession("vanilla"));
  ipcMain.handle("session:clean", () => modSession.cleanup());
  ipcMain.handle("bureau:choose-launcher", chooseLauncher);
  ipcMain.handle("bureau:choose-game-dir", async () => {
    const res = await dialog.showOpenDialog(win, {
      title: "Choose the Silver Palace folder (SilverPalaceLauncherCN / SilverPalaceLauncherGlobal)",
      properties: ["openDirectory"],
      defaultPath: settings.data.gameDir || undefined,
    });
    if (res.canceled || !res.filePaths[0]) return { ok: false, state: await nativeMods.getState() };
    const dir = normalize(res.filePaths[0]);
    if (!dir) return { ok: false, error: "Silver Palace was not found in that folder.", state: await nativeMods.getState() };
    setGameDir(dir);
    modSession._emit();
    return { ok: true, state: await nativeMods.getState() };
  });
  ipcMain.handle("bureau:get-autostart", () => autoStartState());
  ipcMain.handle("bureau:set-autostart", (_e, enable) => {
    if (app.isPackaged) app.setLoginItemSettings({ openAtLogin: !!enable, args: LOGIN_ARGS });
    return autoStartState();
  });
  ipcMain.handle("bureau:apply-update", applyUpdate);
  ipcMain.handle("bureau:get-update", () => update);
  ipcMain.handle("bureau:copy-mcp", () => { clipboard.writeText(mcpConfig()); return true; });
  ipcMain.handle("bureau:open", (_e, what) => {
    if (what === "cn-help") return shell.openPath(app.isPackaged
      ? path.join(process.resourcesPath, "cn-client.txt") : path.join(ROOT, "..", "docs", "cn-client.md"));
    if (what === "logs") return shell.openPath(path.dirname(LOG_FILE));
    if (what === "aurora") return shell.openExternal("https://github.com/Daturaxoxo/Aurora");
    const links = {
      home: `https://github.com/${REPO}`,
      issues: `https://github.com/${REPO}/issues/new/choose`,
      release: update.url,
      mcp: `https://github.com/${REPO}/blob/main/docs/mcp.md`,
    };
    if (links[what]) return shell.openExternal(links[what]);
  });
  // Written by the exploration markers mod (builder/chest_markers.py) when something changes.
  ipcMain.handle("checklist:get", () => {
    const local = cnClient() && cnGuide?.checklist();
    if (local) return local;
    const file = path.join(nativeMods.gameDir, "SilverPalace", "Saved", "LocalCache", "BureauExploration.txt");
    return fs.promises.readFile(file, "utf8").catch(() => "");
  });
  ipcMain.handle("coffee:get", () => coffee.state());
  ipcMain.handle("coffee:start", (_e, floor) => coffee.start(floor));
  ipcMain.handle("coffee:stop", () => coffee.stop());
  const combatView = (st = combat.state()) => ({ ...st, desired: settings.data.combatEnabled, hilbertRunning: hilbert.busy(), gameRunning: gameUp });
  ipcMain.handle("combat:get", () => combatView());
  // The ON/OFF switch. A running Combat Assist stays alive either way (desired.txt), so F9 keeps working.
  ipcMain.handle("combat:set", async (_e, on) => {
    on = !!on;
    settings.save({ combatEnabled: on });
    const st = combat.state();
    if (st.running && !st.stopping) {
      combat.setDesired(on);
      return combatView();
    }
    if (!on || !gameUp) return combatView(); // watchGame starts it with the game
    if (hilbert.state().running) hilbert.stop();
    return combatView(await combat.start(combat.optsFrom(settings.data)));
  });
  ipcMain.handle("hilbert:get", () => hilbert.state());
  ipcMain.handle("hilbert:diagnostics", (_e, enabled) => hilbert.diagnostics(enabled));
  ipcMain.handle("hilbert:start", (_e, resumeCurrent) => {
    combat.stop(); // yields without touching combatEnabled; watchGame brings it back after the run
    const s = settings.data;
    return hilbert.start({
      resumeCurrent: resumeCurrent === true, avoidElite: s.hilbertAvoidElite, autoCheckout: s.hilbertAutoCheckout,
      autoShop: s.hilbertAutoShop, spendVitality: s.hilbertSpendVitality === true,
    });
  });
  ipcMain.handle("hilbert:stop", () => hilbert.stop());
  ipcMain.handle("gambit:get", () => gambit.state());
  ipcMain.handle("gambit:start", () => gambit.start());
  ipcMain.handle("gambit:stop", () => gambit.stop());
  ipcMain.handle("bureau:open-log", (_e, which) => {
    const dirs = { coffee: coffee.state().logDir, combat: combat.state().logDir, hilbert: hilbert.state().logDir, gambit: gambit.state().logDir };
    if (dirs[which]) { fs.mkdirSync(dirs[which], { recursive: true }); return shell.openPath(dirs[which]); }
  });
  ipcMain.on("bureau:quit", () => { quitting = true; app.quit(); });
}

app.on("second-instance", (_e, argv) => {
  const kind = launchArg(argv || []);
  if (kind) launchSession(kind);
  else open("second-instance");
});

app.whenReady().then(async () => {
  game = loadGameWindow();
  settings = Settings.open(SETTINGS_FILE, log);
  coffee = coffeeBot(path.join(RESOURCES, "bot"), USER_DIR, log);
  combat = combatBot(path.join(RESOURCES, "bot"), USER_DIR, log);
  hilbert = hilbertBot(path.join(RESOURCES, "bot"), USER_DIR, log);
  gambit = gambitBot(path.join(RESOURCES, "bot"), USER_DIR, log);
  bgMute = createBgMute(__dirname, log, {
    onChange: (st) => { if (alive()) win.webContents.send("bureau:bg-mute", st); },
  });
  nativeMods = new NativeMods(path.join(RESOURCES, "mods"), log, {
    gameDir: settings.data.gameDir,
    auroraMode: settings.data.auroraMode,
    stateDir: USER_DIR,
    onChange: (snap) => { if (alive()) win.webContents.send("bureau:native-mods", snap); },
  });
  modSession = new ModSession(USER_DIR, nativeMods, log, {
    launcherExe: settings.data.launcherExe,
    loaderDll: settings.data.everlightLoader,
    cleanupScript: path.join(__dirname, "session_cleanup.ps1"),
    onChange: (st) => { if (alive()) win.webContents.send("bureau:session", st); },
    onNotice: (msg) => {
      log(`mod-session notice: ${msg}`);
      if (settings.data.closeWithGame && gameSeen && msg.startsWith("Mod session over")) sessionNotice = msg;
      else notifyWindows("Silver Palace Bureau", msg);
    },
  });
  registerHotkey(settings.data.hotkey);
  wireIpc();
  let busyAt = 0, paused = false;
  cnGuide = guide.setup({
    main: () => win, userDir: USER_DIR, helper: path.join(RESOURCES, "bot", "helper.exe"), log,
    language: () => settings.data.language || (/^zh/i.test(app.getLocale()) ? "zh" : "en"),
    cn: cnClient, playing: () => gameUp && !NO_GAME,
    game: () => {
      const found = findGame();
      return found && /silver\s*palace|白银之城/i.test(found.title) ? found : null;
    },
    foreground: found => game?.foreground() === found.hwnd,
    busy: () => {
      if (Date.now() >= busyAt) {
        busyAt = Date.now() + 1000;
        paused = hilbert.busy() || coffee.state().running;
      }
      return paused;
    },
  });
  createWindow();
  createTray();
  log(`Bureau ${app.getVersion()} ready (hotkey=${activeHotkey || "none"}, background=${BACKGROUND})`);

  const dir = normalize(settings.data.gameDir) || await findGameDir();
  // adopt a modded session that still runs, or restore the game folder after one that does not; then --launch-*
  setGameDir(dir);
  await modSession.recoverStale().catch((e) => log(`mod-session: recovery failed (${e.message})`));
  if (launchArg(process.argv)) launchSession(launchArg(process.argv));
  nativeMods.onChange(await nativeMods.getState());
  watchGame();
  checkForUpdate();
  setInterval(checkForUpdate, 6 * 3600e3).unref();
  setInterval(syncMute, BG_MUTE_MS);
});

app.on("before-quit", () => {
  quitting = true;
  cnGuide?.shutdown();
  if (bgMute) bgMute.stop(); // the helper unmutes, even if the Bureau exits first
  globalShortcut.unregisterAll();
  if (modSession) modSession.handoffCleanupOnExit(); // restores the game folder if the game outlives the Bureau
  if (coffee) coffee.stop(); // the helpers are Bureau-managed
  if (combat) combat.stop();
  if (hilbert) hilbert.stop();
  if (gambit) gambit.stop();
});

app.on("window-all-closed", () => {});
