"use strict";

const api = window.bureau || null;

let hostSettings = { hotkey: "Alt+D", closeWithGame: true, activeTab: "interface", language: "", checkUpdates: true };
let nativeState = {
  gameRunning: false, gameFound: true, gameDir: "", gameVersion: "", builtFor: "", gameNewer: false,
  pendingCount: 0, lastError: "",
  mods: Object.fromEntries(["nativeSubtitles", "hideUid", "cameraUnlock", "solidCharacters", "chestMarkers", "coreMarker", "safeCode", "muninHair", "muninCurl"]
    .map((id) => [id, { available: true, installed: false, desired: false, pending: false }])),
};
let autoStartState = { enabled: false, error: "" };
let updateState = { available: false, latest: "", url: "" };
let appVersion = "";
let activeView = "interface";
let prevModuleTab = "interface";
let recordingHotkey = false;

const $ = (id) => document.getElementById(id);
const drawer = $("drawer");
const backdrop = $("backdrop");

function fitDrawer() {
  drawer.style.zoom = Math.max(0.84, Math.min(2, innerHeight / 920, innerWidth / 505));
}
window.addEventListener("resize", fitDrawer);

function enter() {
  drawer.classList.remove("closing", "open");
  void drawer.offsetWidth;
  drawer.classList.add("open");
}

// ---------- navigation ----------
function switchView(name) {
  if (!$("view-" + name)) return;
  if (recordingHotkey) handleHotkeyCapture({ key: "Escape" });
  activeView = name;
  document.querySelector("main").scrollTop = 0;
  const isSettings = name === "settings";
  if (!isSettings) prevModuleTab = name;
  document.querySelectorAll(".view").forEach((el) => el.classList.toggle("active", el.id === `view-${name}`));
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    const on = btn.dataset.tab === name;
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-pressed", String(on));
  });
  $("btnSettings").classList.toggle("active", isSettings);
  $("btnSettings").setAttribute("aria-pressed", String(isSettings));
  if (!isSettings && api) api.saveSettings({ activeTab: name });
}

document.querySelectorAll(".nav-tab").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.tab)));
$("btnSettings").addEventListener("click", () => switchView(activeView === "settings" ? prevModuleTab : "settings"));

// ---------- show / hide animation ----------
function requestClose() {
  if (drawer.classList.contains("closing")) return;
  drawer.classList.remove("open");
  drawer.classList.add("closing");
  setTimeout(() => (api ? api.hide() : enter()), 165);
}

$("btnClose").addEventListener("click", requestClose);
backdrop.addEventListener("mousedown", (e) => { if (e.target === backdrop) requestClose(); });

window.addEventListener("keydown", (e) => {
  if (recordingHotkey) {
    e.preventDefault();
    e.stopPropagation();
    handleHotkeyCapture(e);
    return;
  }
  if (e.key === "Escape") {
    e.preventDefault();
    if (activeView === "settings") switchView(prevModuleTab);
    else requestClose();
  }
});

// ---------- banners: game folder, game update, Bureau update ----------
function banner(text, button, onClick, kind = "") {
  const box = Object.assign(document.createElement("div"), { className: `banner ${kind}` });
  box.append(Object.assign(document.createElement("span"), { textContent: text }));
  if (button) {
    const b = Object.assign(document.createElement("button"), { className: "flat", textContent: button });
    b.addEventListener("click", onClick);
    box.append(b);
  }
  return box;
}

function syncBanners() {
  const list = [];
  if (!nativeState.gameFound) list.push(banner(t("Silver Palace was not found. Choose its folder in Settings."), t("Choose folder"), chooseGameDir, "err"));
  if (nativeState.gameNewer) list.push(banner(t("Silver Palace has been updated since these mods were built. If something looks wrong, switch that mod off and check for a Bureau update.")));
  if (updateState.available) list.push(banner(`${t("A new version of the Bureau is available:")} ${updateState.latest}`, t("Download"), () => api && api.open("release")));
  $("banners").replaceChildren(...list);
}

// ---------- mods ----------
function setPill(pill, info) {
  if (!info || !info.available) {
    pill.textContent = t("Not built");
    pill.className = "pill";
    return;
  }
  if (info.pending) {
    pill.textContent = t(info.desired ? "Installs on exit" : "Removes on exit");
    pill.className = "pill pending";
  } else if (info.partial) {
    pill.textContent = t("Unknown files");
    pill.className = "pill err";
  } else if (info.hashMismatch) {
    pill.textContent = t("Update ready");
    pill.className = "pill pending";
  } else if (info.hidden) {
    pill.textContent = t("Hidden");
    pill.className = "pill";
  } else if (info.installed) {
    pill.textContent = t("Active");
    pill.className = "pill on";
  } else {
    pill.textContent = t("Off");
    pill.className = "pill";
  }
}

// [mod id, checkbox id, pill id]
const SWITCHES = [
  ["nativeSubtitles", "modNativeSub", "pillNativeSub"],
  ["hideUid", "modHideUid", "pillHideUid"],
  ["cameraUnlock", "modCameraUnlock", "pillCamera"],
  ["solidCharacters", "modSolidCharacters", "pillSolid"],
  ["chestMarkers", "modChestMarkers", "pillChestMarkers"],
  ["coreMarker", "modCoreMarker", "pillCoreMarker"],
  ["safeCode", "modSafeCode", "pillSafeCode"],
  ["muninHair", "modMuninHair", "pillMunin"],
  ["muninCurl", "modMuninCurl", "pillMuninCurl"],
];

function syncNativeMods() {
  for (const [id, input, pill] of SWITCHES) {
    const info = nativeState.mods?.[id];
    const el = $(input);
    el.disabled = !info?.available || !nativeState.gameFound;
    el.checked = !!info?.desired;
    setPill($(pill), info);
  }
  for (const el of document.querySelectorAll("#view-wardrobe .character")) {
    const boxes = [...el.querySelectorAll("input")];
    const pill = el.querySelector("summary .pill");
    const on = boxes.filter((b) => b.checked).length;
    pill.textContent = `${on} / ${boxes.length}`;
    pill.className = el.querySelector("label .pill.pending") ? "pill pending" : on ? "pill on" : "pill";
  }

  const err = nativeState.lastError;
  const text = (err && t(err)) || (nativeState.pendingCount > 0 ? t("Queued: changes apply when Silver Palace closes and take effect on the next launch.") : "");
  for (const el of document.querySelectorAll("[data-note]")) {
    el.textContent = text;
    el.className = err ? "native-note err" : "native-note";
  }

  const active = Object.values(nativeState.mods || {}).filter((m) => m.installed && !m.hidden).length;
  $("footPatch").textContent = nativeState.pendingCount > 0 ? `${nativeState.pendingCount} ${t("queued for game exit")}`
    : active > 0 ? `${active} ${t("mods active")}` : t("Stock game files");

  $("gameDirText").textContent = nativeState.gameDir || t("Looking for Silver Palace…");
  syncAbout();
  syncBanners();
}

async function toggleMod(id, want) {
  if (!api) {
    const m = nativeState.mods[id];
    m.desired = want;
    m.pending = want !== m.installed;
    nativeState.pendingCount = Object.values(nativeState.mods).filter((x) => x.pending).length;
    syncNativeMods();
    return;
  }
  const res = await api.setNativeMod(id, want);
  if (res && res.state) {
    nativeState = res.state;
    syncNativeMods();
  }
}

for (const [id, input] of SWITCHES) {
  $(input).addEventListener("change", (e) => toggleMod(id, e.target.checked));
}

async function refreshNativeMods() {
  if (!api) return;
  const st = await api.getNativeMods();
  if (st) {
    nativeState = st;
    syncNativeMods();
  }
}

async function chooseGameDir() {
  if (!api) return;
  const res = await api.chooseGameDir();
  $("gameDirMsg").textContent = res.error ? t(res.error) : "";
  $("gameDirMsg").className = res.error ? "native-note err" : "native-note";
  if (res.state) {
    nativeState = res.state;
    syncNativeMods();
  }
}
$("btnGameDir").addEventListener("click", chooseGameDir);

// ---------- automation: coffeehouse bot ----------
const coffeeBtn = $("btnCoffee");
const coffeeFloor = $("coffeeFloor");
let coffeeState = { available: true, running: false, stopping: false, last: "" };

function syncCoffee() {
  const s = coffeeState;
  const pill = $("pillCoffee");
  const note = $("coffeeNote");
  pill.textContent = t(!s.available ? "Not set up" : s.running ? (s.stopping ? "Stopping" : "Running") : "Off");
  pill.className = s.running ? (s.stopping ? "pill pending" : "pill on") : "pill";
  coffeeBtn.textContent = t(s.running ? "Stop" : "Spend Free Time");
  coffeeBtn.disabled = !s.available || (s.running && s.stopping);
  coffeeFloor.disabled = s.running;
  note.textContent = s.error || (s.last || "").replace(/^\d\d:\d\d:\d\d [A-Z] /, ""); // drop the log's time/level
  note.className = s.error ? "native-note err" : "native-note";
}

async function refreshCoffee() {
  if (api) coffeeState = await api.getCoffee();
  syncCoffee();
}

coffeeBtn.addEventListener("click", async () => {
  if (!api) return;
  coffeeBtn.disabled = true;
  const floor = Math.max(0, Math.min(300, Math.round(Number(coffeeFloor.value) || 0)));
  coffeeState = coffeeState.running ? await api.stopCoffee() : await api.startCoffee(floor);
  syncCoffee();
});
setInterval(() => { if (activeView === "automation") refreshCoffee(); }, 2000);
$("coffeeDaily").addEventListener("change", (e) => { if (api) api.saveSettings({ coffeeDaily: e.target.checked }); });
$("coffeeTime").addEventListener("change", (e) => { if (api && e.target.value) api.saveSettings({ coffeeTime: e.target.value }); });

// ---------- foldouts: remember which ones are open ----------
const foldKey = (el) => `fold:${el.closest(".view").id}/${el.querySelector("summary").firstChild.textContent.trim()}`;
function restoreFold(el) {
  const saved = localStorage.getItem(foldKey(el));
  if (saved) el.open = saved === "open";
}
document.querySelector("main").addEventListener("toggle", (e) => {
  if (e.target.closest(".view")) localStorage.setItem(foldKey(e.target), e.target.open ? "open" : "closed");
}, true); // toggle does not bubble

/** Add a foldout titled `name` with [label, value] rows to `parent`. */
function foldout(parent, name, rows, ...badge) {
  const box = Object.assign(document.createElement("details"), { className: "character" });
  const summary = document.createElement("summary");
  summary.append(name, ...badge);
  const grid = Object.assign(document.createElement("div"), { className: "gift-row" });
  for (const [label, value] of rows) {
    grid.append(
      Object.assign(document.createElement("span"), { textContent: label }),
      Object.assign(document.createElement("em"), { textContent: value }),
    );
  }
  box.append(summary, grid);
  parent.append(box);
  restoreFold(box);
}

// ---------- compendium: what is left in each district ----------
// Lines of "district, kind, left, total" separated by tabs; mini-games have total 0 (only open ones are known).
let checklistText = null;
function showChecklist(text) {
  if (text === checklistText) return;
  checklistText = text;
  const districts = {};
  for (const line of text.split("\n").filter(Boolean)) {
    const [district, kind, left, total] = line.split("\t");
    const row = ((districts[district] ??= {})[kind] ??= { left: 0, total: 0 }); // a district and its sewers share a name
    row.left += Number(left);
    row.total += Number(total);
  }
  const list = $("checklist");
  list.replaceChildren();
  if (text) $("checklistNote").textContent = t("Updates while you play. Hidden mini-games are missing until you trigger them.");
  for (const [name, kinds] of Object.entries(districts)) {
    const left = Object.values(kinds).reduce((sum, k) => sum + k.left, 0);
    const rank = (kind) => ["Lost packages", "Chests"].indexOf(kind);
    const rows = Object.entries(kinds).sort((a, b) => rank(b[0]) - rank(a[0]))
      .map(([kind, k]) => [t(kind), k.total ? `${k.left} / ${k.total}` : String(k.left)]);
    const badge = Object.assign(document.createElement("em"), { className: left ? "pill" : "pill on", textContent: left ? `${left} ${t("left")}` : t("Done") });
    foldout(list, name, rows, badge);
  }
}
async function refreshChecklist() {
  if (api) showChecklist(await api.getChecklist());
}
setInterval(() => { if (activeView === "compendium") refreshChecklist(); }, 2000);

// ---------- compendium: gift guide (js/gifts.js) ----------
function renderGifts() {
  const zh = LANG === "zh";
  for (const c of GIFTS) {
    foldout($("giftList"), zh ? c.name_zh : c.name, c.gifts.map((g) => {
      const trust = `+${g.trust.toLocaleString("en")}`;
      return [zh ? g.name_zh : g.name, g.price ? `${trust} · ${g.price.toLocaleString("en")}` : `${trust} · ${t("personal gift")}`];
    }));
  }
}

// ---------- settings ----------
function syncAutoStart() {
  $("autoStartWithGame").checked = !!autoStartState.enabled;
  $("pillAutoStart").textContent = t(autoStartState.enabled ? "Enabled" : "Off");
  $("pillAutoStart").className = autoStartState.enabled ? "pill on" : "pill";
  $("autoStartMsg").textContent = autoStartState.error || "";
  $("autoStartMsg").className = autoStartState.error ? "native-note err" : "native-note";
}

$("autoStartWithGame").addEventListener("change", async (e) => {
  if (!api) return;
  autoStartState = await api.setAutoStart(e.target.checked);
  syncAutoStart();
});

function syncAbout() {
  const parts = [`${t("Version")} ${appVersion || "dev"}`];
  if (nativeState.gameVersion) parts.push(`${t("Game version")} ${nativeState.gameVersion}`);
  if (nativeState.builtFor) parts.push(`${t("mods built for")} ${nativeState.builtFor}`);
  $("aboutText").textContent = parts.join(" · ");
}

document.querySelectorAll("[data-lang]").forEach((b) => b.addEventListener("click", async () => {
  if (!api || b.dataset.lang === LANG) return;
  await api.saveSettings({ language: b.dataset.lang });
  location.reload();
}));
$("btnMcp").addEventListener("click", async () => {
  if (!api) return;
  await api.copyMcpConfig();
  $("mcpMsg").textContent = t("Copied. Paste it into your MCP client's settings.");
});
$("btnMcpHelp").addEventListener("click", () => api && api.open("mcp"));
$("btnIssue").addEventListener("click", () => api && api.open("issues"));
$("btnLogs").addEventListener("click", () => api && api.open("logs"));
$("btnHome").addEventListener("click", () => api && api.open("home"));
$("checkUpdates").addEventListener("change", (e) => { if (api) api.saveSettings({ checkUpdates: e.target.checked }); });

const btnRec = $("btnRecordHotkey");
const hkDisplay = $("hotkeyDisplay");
const hkMsg = $("hotkeyMsg");

btnRec.addEventListener("click", () => {
  recordingHotkey = !recordingHotkey;
  btnRec.textContent = t(recordingHotkey ? "Press keys… (Esc cancels)" : "Change shortcut");
  hkMsg.className = "hotkey-msg";
  hkMsg.textContent = recordingHotkey ? t("Example: Alt+D, Alt+Q, Ctrl+Shift+S, or F7") : "";
});

async function handleHotkeyCapture(e) {
  if (e.key === "Escape") {
    recordingHotkey = false;
    btnRec.textContent = t("Change shortcut");
    hkMsg.textContent = "";
    return;
  }
  if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
  const mods = [];
  if (e.ctrlKey) mods.push("Ctrl");
  if (e.altKey) mods.push("Alt");
  if (e.shiftKey) mods.push("Shift");
  let key = e.key.length === 1 ? e.key.toUpperCase() : e.key;
  if (/^F([1-9]|1[0-9]|2[0-4])$/i.test(key)) key = key.toUpperCase();
  const accel = [...mods, key].join("+");
  recordingHotkey = false;
  btnRec.textContent = t("Change shortcut");
  if (!api) {
    hkDisplay.textContent = accel;
    return;
  }
  const res = await api.saveSettings({ hotkey: accel });
  if (res.ok) {
    hostSettings = res.settings;
    hkDisplay.textContent = res.activeHotkey || accel;
    hkMsg.className = "hotkey-msg ok";
    hkMsg.textContent = `${t("Global shortcut set to")} ${hkDisplay.textContent}.`;
  } else {
    hkMsg.className = "hotkey-msg err";
    hkMsg.textContent = res.error || t("Could not register shortcut.");
  }
}

$("closeWithGame").addEventListener("change", (e) => {
  hostSettings.closeWithGame = e.target.checked;
  if (api) api.saveSettings({ closeWithGame: e.target.checked });
});
$("btnQuitApp").addEventListener("click", () => { if (api) api.quit(); });

// ---------- game status ----------
function updateGameStatus(status) {
  const found = !!(status && status.gameFound);
  $("footDot").classList.toggle("ok", found);
  $("footGame").textContent = found && status.bounds
    ? `${t("Silver Palace")} · ${status.bounds.width}×${status.bounds.height}`
    : t("Waiting for Silver Palace…");
}

// ---------- boot ----------
function start(language, locale) {
  setLanguage(language, locale);
  document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === LANG));
  renderGifts();
  document.querySelectorAll("main details").forEach(restoreFold);
  fitDrawer();
  syncNativeMods();
  syncAutoStart();
  syncCoffee();
}

if (!api) {
  start("", navigator.language);
  enter();
}

if (api) {
  api.onShow((st) => {
    updateGameStatus(st);
    enter();
    refreshNativeMods();
    refreshCoffee();
    refreshChecklist();
    api.getAutoStart().then((a) => { if (a) { autoStartState = a; syncAutoStart(); } });
  });
  api.onHideRequest(() => requestClose());
  api.onGame((st) => updateGameStatus(st));
  api.onNativeMods((st) => {
    if (st) {
      nativeState = st;
      syncNativeMods();
    }
  });
  api.onUpdate((u) => { updateState = u; syncBanners(); });

  api.getMeta().then((meta) => {
    hostSettings = meta.settings;
    appVersion = meta.version;
    updateState = meta.update || updateState;
    autoStartState = meta.autoStart || autoStartState;
    start(hostSettings.language, meta.locale);
    hkDisplay.textContent = meta.activeHotkey || hostSettings.hotkey;
    $("closeWithGame").checked = !!hostSettings.closeWithGame;
    $("checkUpdates").checked = !!hostSettings.checkUpdates;
    $("coffeeDaily").checked = !!hostSettings.coffeeDaily;
    $("coffeeTime").value = hostSettings.coffeeTime;
    if (hostSettings.activeTab) switchView(hostSettings.activeTab);
    updateGameStatus(meta.status);
    refreshNativeMods();
    refreshCoffee();
    api.ready();
  });
}
