"use strict";

const api = window.bureau || null;

let hostSettings = { hotkey: "Alt+D", closeWithGame: true, activeTab: "interface", language: "", checkUpdates: true };
let nativeState = {
  gameRunning: false, gameFound: true, gameDir: "", gameVersion: "", builtFor: "", sessionActive: false, stagedCount: 0, lastError: "",
  mods: Object.fromEntries(["nativeSubtitles", "hideUid", "cameraUnlock", "solidCharacters", "chestMarkers", "coreMarker", "safeCode", "muninHair", "muninCurl"]
    .map((id) => [id, { available: true, staged: id === "nativeSubtitles", desired: id === "nativeSubtitles", activeInSession: false }])),
};
let sessionState = { phase: "idle", stale: false, exeMismatch: false, chksumMismatch: false, lastError: "", message: "", loadedModIds: [],
  loaderDll: "dbghelp.dll", everlight: { ready: false } };
let sessionBusy = false;
let gameUp = false;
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
  const desktop = document.body.dataset.mode === "launcher";
  backdrop.style.zoom = desktop ? Math.min(1, innerWidth / 1320, innerHeight / 800) : 1;
  drawer.style.zoom = desktop ? 1 : Math.max(0.84, Math.min(2, innerHeight / 920, innerWidth / 505));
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
  if (name === "gameplay") refreshCN();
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

$("btnMinimize").addEventListener("click", () => api && api.minimize());
$("btnClose").addEventListener("click", requestClose);
backdrop.addEventListener("mousedown", (e) => { if (gameUp && e.target === backdrop) requestClose(); });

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
  if (updateState.available) {
    const { latest, phase, percent, file } = updateState;
    const loading = phase === "download" || phase === "preparing";
    const failed = phase === "failed";
    const message = phase === "download" ? t("Downloading") + " · " + percent + "%"
      : phase === "preparing" ? t("Verifying and preparing…")
      : phase === "busy" ? t("Close the game and stop helpers first.")
      : failed ? t("Update failed. Try again or download manually.")
      : t("Update ready");
    const box = banner("v" + latest + " · " + message,
      loading ? "" : !file ? t("Download") : failed ? t("Retry") : t("Update & restart"),
      () => file ? api.applyUpdate() : api.open("release"), failed ? "err" : "");
    box.classList.add("upgrade");
    box.setAttribute("role", "status");
    if (loading) {
      const bar = document.createElement("progress");
      bar.max = 100;
      if (phase === "download") bar.value = percent;
      box.append(bar);
    }
    if (failed) {
      const link = document.createElement("button");
      link.className = "flat";
      link.textContent = t("Download");
      link.onclick = () => api.open("release");
      box.append(link);
    }
    list.unshift(box);
  }
  $("banners").replaceChildren(...list);
}

// CN settings are separate from the global client's staged mods.
let cn = null, cnContext = "", cnRevision = 0, cnBusy = false;
const cnLabels = {
  idle: "Next launch", pending: "Waiting for script", wait: "Waiting for character",
  hidden: "Hidden", off: "Off", sent: "Request sent", restart: "Restart to reset", error: "Check UE4SS log", map: "Map overlay",
};
const cnDescriptions = {
  cameraUnlock: "Exploration pitch up to ±89.9°. Restart the game to reset if prompted.",
  solidCharacters: "Keep characters and NPCs visible up close, including in observe view.",
  nativeSubtitles: "Enlarge dialogue widgets. Layout may vary by scene.",
  hideUid: "Hide the bottom player info widget. Verify before recording.",
  chestMarkers: "Nearby points from the field map. Mark finds manually on the map.",
  coreMarker: "Show known puzzle locations. Items in motion are not tracked.",
  safeCode: "Show documented combinations near safes on the map.",
  muninHair: "Shorten the default ponytail using its hair bones. Experimental.",
  muninCurl: "Hide the front curl on the default hairstyle. Experimental.",
};

const CN_PRESENTATION = Object.entries({
  cameraUnlock: "Unlock camera pitch", solidCharacters: "Solid characters",
  nativeSubtitles: "Native subtitles", hideUid: "Hide UID & ping",
  muninHair: "Short ponytail", muninCurl: "Remove chest curl",
}).map(([id, text]) => {
  const row = document.createElement("label");
  row.className = "native-row toggle";
  const copy = document.createElement("span");
  copy.className = "native-copy";
  const title = document.createElement("span");
  title.className = "native-title";
  const titleText = document.createElement("span");
  titleText.textContent = text;
  const label = document.createElement("em");
  label.className = "pill";
  const desc = document.createElement("span");
  desc.className = "native-desc";
  desc.textContent = cnDescriptions[id];
  title.append(titleText, label);
  copy.append(title, desc);
  const input = document.createElement("input");
  input.type = "checkbox";
  input.onchange = () => refreshCN("options", id, input.checked);
  const track = document.createElement("i");
  track.className = "track";
  row.append(copy, input, track);
  $("cnPresentation").append(row);
  return [id, input, label];
});

function renderCN() {
  $("cnTools").hidden = !cn;
  if (!cn) return;
  $("cnDownload").hidden = $("cnImport").hidden = cn.map;
  $("cnMap").hidden = $("cnCodes").hidden = !cn.map;
  $("cnLegend").hidden = !cn.map;
  if (cn.map) {
    $("cnTrack").textContent = t(cn.guide.enabled ? "Tracking on" : "Tracking off");
    $("cnSide").textContent = t(cn.guide.side === "right" ? "Right side" : "Left side");
    $("cnRotate").textContent = t(cn.guide.rotate ? "Rotate" : "North up");
    for (const b of $("cnKinds").children) b.setAttribute("aria-pressed", String(cn.guide.kinds.includes(b.dataset.key)));
  }
  for (const [id, input, label] of CN_PRESENTATION) {
    const option = cn.mods[id];
    input.checked = !!option?.desired;
    input.disabled = !option || cnBusy;
    label.textContent = t(option ? cnLabels[option.state] : "Set up in Gameplay");
  }
  $("cnInstall").hidden = cn.installed || !cn.loader;
  $("cnInstall").disabled = gameUp || cnBusy;
  $("cnDownload").disabled = $("cnImport").disabled = cnBusy || cn.guide.installing;
  $("cnGuideInfo").textContent = cn.map
    ? [cn.guide.done + " / " + cn.guide.total, t("Checked on map"), cn.guide.hot ? "Alt+M" : ""].filter(Boolean).join(" · ")
    : (cnBusy || cn.guide.installing) ? t("Preparing map…") : t("Optional map from Gucia Library v1.0.2 on GitHub. Your checklist stays on this PC.");
  $("cnHelpText").textContent = t(cn.installed
    ? "Scripts are installed. Turning switches off leaves UE4SS installed."
    : cn.loader ? "Close the game to add the camera, interface and hairstyle scripts. All switches start off."
    : "Camera, interface and hairstyle options require a separate UE4SS installation. See the setup guide for risks.");
}

async function refreshCN(action = "options", key, enabled) {
  if (!api || cnBusy) return;
  const revision = ++cnRevision;
  const writing = key !== undefined || action !== "options";
  if (writing) {
    cnBusy = true;
    $("cnError").textContent = "";
    syncNativeMods();
  }
  try {
    let result = await api.cnClient(action, key, enabled);
    if (action !== "options") {
      if (result === false) throw Error("CN setup failed");
      result = await api.cnClient("options");
    }
    if (revision !== cnRevision) return;
    if (!cn && !result) return;
    cn = result;
  } catch {
    if (revision !== cnRevision) return;
    $("cnError").textContent = t("Could not update CN options. Check the game folder, helper and setup guide.");
  } finally {
    if (writing) cnBusy = false;
    if (revision === cnRevision && (writing || cn || !$("cnTools").hidden)) syncNativeMods();
  }
}
for (const [id, action, kind] of [["cnDownload", "download"], ["cnImport", "import"], ["cnInstall", "install"],
  ["cnMap", "open", "all"], ["cnCodes", "open", "codes"]]) {
  $(id).onclick = () => refreshCN(action, kind);
}
$("cnTrack").onclick = () => refreshCN("guide", "enabled", !cn.guide.enabled);
$("cnSide").onclick = () => refreshCN("guide", "side", cn.guide.side === "right" ? "left" : "right");
$("cnRotate").onclick = () => refreshCN("guide", "rotate", !cn.guide.rotate);
for (const [key, label] of Object.entries({chest:"Chests", puzzle:"Puzzles", safe:"Safes", post:"Mail",
  find:"Finds", plant:"Materials", quest:"Quests"})) {
  const b = document.createElement("button");
  b.className = "flat";
  b.dataset.key = key;
  b.textContent = label;
  b.onclick = () => {
    const kinds = new Set(cn.guide.kinds);
    if (kinds.has(key)) kinds.delete(key);
    else kinds.add(key);
    refreshCN("guide", "kinds", [...kinds]);
  };
  $("cnKinds").append(b);
}
$("cnHelp").onclick = () => api.open("cn-help");
setInterval(() => {
  if (cn && !document.hidden && ["gameplay", "interface", "wardrobe"].includes(activeView)) refreshCN();
}, 2000);

// ---------- mods ----------
function setPill(pill, info) {
  if (!info || !info.available) {
    pill.textContent = t("Not built");
    pill.className = "pill";
    return;
  }
  if (info.nextLaunch) {
    pill.textContent = t(info.staged ? "Next session" : "Off next session");
    pill.className = "pill pending";
  } else if (info.hidden) {
    pill.textContent = t("Hidden");
    pill.className = "pill";
  } else if (info.activeInSession) {
    pill.textContent = t("Active");
    pill.className = "pill on";
  } else if (info.staged) {
    pill.textContent = t("Ready");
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
  renderCN();
  for (const [id, input, pill] of SWITCHES) {
    const info = nativeState.mods?.[id];
    const el = $(input);
    el.disabled = !info?.available;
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
  const later = nativeState.auroraPending || Object.values(nativeState.mods || {}).some((m) => m.nextLaunch);
  const text = (err && t(err)) || (nativeState.auroraPending ? t("AuroraMods will update when Silver Palace closes.") : later ? t("Mods load when you press Play. Changes apply to the next session; live mods switch at once.") : "");
  for (const el of document.querySelectorAll("[data-note]")) {
    el.textContent = text;
    el.className = err ? "native-note err" : "native-note";
  }

  syncSession();

  $("gameDirText").textContent = nativeState.gameDir || t("Looking for Silver Palace…");
  syncAbout();
  syncBanners();
}

async function toggleMod(id, want) {
  if (!api) {
    const m = nativeState.mods[id];
    m.desired = m.staged = want;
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
$("btnLauncher").addEventListener("click", async () => {
  if (!api) return;
  const res = await api.chooseLauncher();
  $("gameDirMsg").textContent = res.error ? t(res.error) : "";
  $("gameDirMsg").className = res.error ? "native-note err" : "native-note";
});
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
setInterval(() => { if (activeView === "automation") { refreshCoffee(); refreshCombat(); refreshHilbert(); } }, 1500);
$("coffeeDaily").addEventListener("change", (e) => { if (api) api.saveSettings({ coffeeDaily: e.target.checked }); });
$("coffeeTime").addEventListener("change", (e) => { if (api && e.target.value) api.saveSettings({ coffeeTime: e.target.value }); });

// ---------- automation: Combat Assist ----------
const combatOn = $("combatOn");
const COMBAT_OPTIONS = ["combatParry", "combatDodge", "combatLock", "combatBg"];
let combatState = { available: true, running: false, stopping: false, phase: "off", desired: false, hilbertRunning: false, gameRunning: false, parries: 0, dodges: 0, pauseReason: "" };

function syncCombat() {
  const s = combatState;
  const live = s.running && !s.stopping;
  let badge = "Off", cls = "pill", hint = t("Turn on Casual Mode in the game: Settings → Battle.");
  if (!s.available) badge = "Not set up";
  else if (s.hilbertRunning && s.desired) { badge = "Paused"; cls = "pill pending"; hint = t("Paused for Hilbert's Hotel; back on when the run ends."); }
  else if (!s.desired) hint = live ? t("Off. F9 in game turns it back on.") : hint;
  else if (!live) { badge = "On"; cls = "pill pending"; hint = t(s.gameRunning ? "Starting…" : "Starts with the game."); }
  else if (s.phase === "fighting" || s.phase === "fighting_bg") { badge = "Fighting"; cls = "pill on"; }
  else if (s.phase === "paused") { badge = "Paused"; cls = "pill pending"; hint = `${t("Paused:")} ${s.pauseReason || "menu"}`; }
  else { badge = "Watching"; cls = "pill on"; }
  if (live && s.desired && s.phase !== "paused" && !(s.hilbertRunning && s.desired)) {
    hint = `${s.parries || 0} ${t("parries")} · ${s.dodges || 0} ${t("dodges")} · ${t("F9 turns it off")}`;
  }
  $("pillCombat").textContent = t(badge);
  $("pillCombat").className = cls;
  combatOn.checked = !!s.desired;
  combatOn.disabled = !s.available;
  $("combatNote").textContent = s.error ? t(s.error) : hint;
  $("combatNote").className = s.error ? "native-note err" : "native-note";
}

async function refreshCombat() {
  if (api) combatState = await api.getCombat();
  syncCombat();
}

combatOn.addEventListener("change", async (e) => {
  if (!api) return;
  combatOn.disabled = true;
  combatState = await api.setCombat(e.target.checked);
  syncCombat();
});
for (const key of COMBAT_OPTIONS) $(key).addEventListener("change", (e) => { if (api) api.saveSettings({ [key]: e.target.checked }); });

// ---------- automation: Hilbert's Hotel ----------
const hilbertBtn = $("btnHilbert");
const HILBERT_OPTIONS = ["hilbertAvoidElite", "hilbertAutoCheckout", "hilbertAutoShop", "hilbertSpendVitality"];
let hilbertState = { available: true, running: false, stopping: false, phase: "off", detail: "", progress: "" };
const HILBERT_PHASES = {
  fighting: "Fighting", fighting_bg: "Fighting", card_select: "Picking a card", navigating: "Walking", starting_room: "Starting a room",
  shop: "Shopping", event: "Event", paused: "Paused", complete: "Done", starting: "Starting", waiting: "Waiting",
};

function syncHilbert() {
  const s = hilbertState;
  const pill = $("pillHilbert");
  pill.textContent = t(!s.available ? "Not set up" : s.running ? (s.stopping ? "Stopping" : HILBERT_PHASES[s.phase] || "Running") : s.phase === "complete" ? "Done" : "Off");
  pill.className = s.running ? (s.stopping || s.phase === "paused" || s.phase === "waiting" ? "pill pending" : "pill on") : s.phase === "complete" ? "pill on" : "pill";
  hilbertBtn.textContent = t(s.running ? "Stop" : "Run Hilbert's Hotel");
  hilbertBtn.disabled = !s.available || (s.running && s.stopping);
  for (const key of HILBERT_OPTIONS) $(key).disabled = s.running;
  const stats = [
    s.progress && `${t("room")} ${s.progress}`, `${s.roomsCleared || 0} ${t("rooms")}`, `${s.cardsPicked || 0} ${t("cards")}`,
    `${s.itemsBought || 0} ${t("bought")}`, s.vouchers != null && `${s.vouchers} ${t("vouchers")}`,
  ].filter(Boolean).join(" · ");
  const note = $("hilbertNote");
  note.textContent = s.error ? t(s.error) : s.running ? `${s.detail || t("Running")} (${stats}) · ${t("F10 stops it")}`
    : s.phase === "complete" ? `${t("Last run done")} (${stats})` : "";
  note.className = s.error ? "native-note err" : "native-note";
}

async function refreshHilbert() {
  if (api) hilbertState = await api.getHilbert();
  syncHilbert();
}

hilbertBtn.addEventListener("click", async () => {
  if (!api) return;
  hilbertBtn.disabled = true;
  hilbertState = hilbertState.running ? await api.stopHilbert() : await api.startHilbert();
  syncHilbert();
  refreshCombat();
});
for (const key of HILBERT_OPTIONS) $(key).addEventListener("change", (e) => { if (api) api.saveSettings({ [key]: e.target.checked }); });

// ---------- gameplay: map legend (which marker kinds show; live while playing) ----------
async function renderMarkerLegend(load = () => api.markerLegend()) {
  const container = $("markerGroups");
  const status = $("markerError");
  const inputs = [];
  const updateCount = () => { $("markerCount").textContent = inputs.filter((i) => i.checked).length + " / " + inputs.length; };
  try {
    for (const { title, rows } of await load()) {
      const heading = document.createElement("h4");
      heading.textContent = t(title);
      container.append(heading);
      for (const { key, label, enabled } of rows) {
        const row = document.createElement("label");
        row.className = "toggle marker-row";
        const text = document.createElement("span");
        text.textContent = t(label);
        const input = document.createElement("input");
        input.type = "checkbox";
        input.checked = enabled;
        input.id = "marker-" + key;
        inputs.push(input);
        input.onchange = async () => {
          status.textContent = "";
          input.disabled = true;
          try {
            await api.setMarkerCategory(key, input.checked);
          } catch {
            input.checked = !input.checked;
            status.textContent = t("Could not save this marker setting. Choose the game folder in Settings and try again.");
          } finally {
            input.disabled = false;
            updateCount();
          }
        };
        const track = document.createElement("i");
        track.className = "track";
        row.append(text, input, track);
        container.append(row);
      }
    }
    updateCount();
  } catch {
    status.textContent = t("Could not load marker preferences.");
  }
}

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
  if (cn) $("checklistNote").textContent = t("CN checklist uses your map checkmarks. Import a map in Gameplay to begin.");
  else if (text) $("checklistNote").textContent = t("Updates while you play. Hidden mini-games are missing until you trigger them.");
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

const muteBg = document.getElementById("muteInBackground");
function showMuteBg(muted = false) {
  const pill = document.getElementById("pillMuteBg");
  [pill.textContent, pill.className] = !muteBg.checked ? [t("Off"), "pill"] : muted ? [t("Muted"), "pill pending"] : [t("On"), "pill on"];
}
muteBg.addEventListener("change", () => {
  showMuteBg();
  if (api) api.saveSettings({ muteInBackground: muteBg.checked });
});
$("closeWithGame").addEventListener("change", (e) => {
  hostSettings.closeWithGame = e.target.checked;
  if (api) api.saveSettings({ closeWithGame: e.target.checked });
});
$("btnQuitApp").addEventListener("click", () => { if (api) api.quit(); });

// ---------- play: mods load for one session ----------
const btnPlay = $("btnPlay");
const btnAlt = $("btnLaunchAlt");
const launchBar = $("launchBar");
const nMods = (n) => `${n} ${t(n === 1 ? "mod" : "mods")}`;
let chipKey = "";

// The hero's chips: mods for the next session (or the running one); a click opens that switch.
function renderChips(ids) {
  const key = JSON.stringify([ids, LANG, nativeState.auroraMode]);
  if (key === chipKey) return;
  chipKey = key;
  const chips = $("chips");
  chips.textContent = ids.length || nativeState.auroraMode ? "" : t("No mods chosen: Play starts the standard game.");
  for (const id of ids) {
    const input = $(SWITCHES.find((row) => row[0] === id)?.[1]);
    if (!input) continue;
    const row = input.closest("label");
    const chip = document.createElement("button");
    const character = row.closest(".character")?.querySelector("summary").firstChild.textContent.trim();
    chip.textContent = (character ? character + " · " : "") + row.querySelector(".native-title").firstChild.textContent.trim();
    chip.onclick = () => {
      switchView(row.closest(".view").id.slice(5));
      const group = row.closest("details");
      if (group) group.open = true;
      row.scrollIntoView({ block: "nearest" });
      input.focus({ preventScroll: true });
    };
    chips.append(chip);
  }
}

function syncSession() {
  const s = sessionState;
  const context = [s.launcherExe, nativeState.gameDir].join("|");
  if (!cnBusy && cnContext !== context) {
    cnContext = context;
    refreshCN();
  }
  $("launcherPath").textContent = s.launcherExe || t("Choose the official Silver Palace launcher in Settings.");
  const n = Object.values(nativeState.mods || {}).filter((m) => m.staged).length;
  const modded = s.phase === "active_modded" || s.phase === "waiting_launcher";
  const running = s.phase === "active_modded" || (gameUp && s.phase === "idle");
  let label = "", alt = s.stale ? "clean" : n ? "vanilla" : "", busy = sessionBusy;
  if (s.phase === "downloading") [label, alt, busy] = [t("Downloading Everlight…"), "", true];
  else if (s.phase === "waiting_launcher") [label, alt, busy] = [t("Waiting for the launcher…"), "cancel", true];
  else if (running) [label, alt, busy] = [t("Silver Palace is running"), "", true];
  else if (s.phase === "cleaning") [label, alt, busy] = [t("Restoring the game folder…"), "", true];
  if (nativeState.auroraMode && !label) {
    label = t("Start Silver Palace from Aurora Launcher.");
    alt = s.stale ? "clean" : "vanilla";
  }
  $("auroraMode").checked = !!nativeState.auroraMode;
  $("auroraMode").disabled = s.phase !== "idle" || sessionBusy;
  $("everlightLoader").disabled = !!nativeState.auroraMode;
  if (!nativeState.gameFound) busy = true;
  btnPlay.textContent = label || t("Play Silver Palace");
  if (!label) {
    const sub = document.createElement("span");
    sub.textContent = n ? `${nMods(n)} · ${t("this session only")}` : t("Standard game");
    btnPlay.append(sub);
  }
  btnPlay.disabled = busy || nativeState.auroraMode;
  const strip = $("sessionStrip");
  strip.hidden = document.body.dataset.mode !== "overlay" || !running;
  strip.textContent = `${t("Session")} · ${s.loadedModIds.length ? nMods(s.loadedModIds.length) : t("Standard game")}`;
  if (nativeState.auroraMode) strip.textContent = "Aurora Launcher";
  strip.dataset.after = nativeState.auroraMode ? "" : t("Restored on exit");
  strip.classList.toggle("enhanced", s.phase === "active_modded");
  btnPlay.closest(".launch-row").hidden = !strip.hidden;
  btnAlt.hidden = !alt;
  btnAlt.textContent = { vanilla: t("Standard Launch"), cancel: t("Cancel launch"), clean: t("Restore game folder") }[alt] || "";
  btnAlt.dataset.action = alt;
  btnAlt.disabled = sessionBusy || (alt !== "cancel" && busy);
  $("exeBanner").hidden = !s.exeMismatch || !!nativeState.auroraMode;
  $("btnExeAccept").disabled = busy;

  const note = $("launchNote");
  note.className = s.lastError ? "native-note err" : "native-note";
  note.textContent = nativeState.auroraMode || nativeState.auroraPending
    ? t(nativeState.lastError || (nativeState.auroraPending ? "AuroraMods will update when Silver Palace closes." : "Start Silver Palace from Aurora Launcher."))
    : s.exeMismatch ? "" : s.lastError ? t(s.lastError)
    : s.phase === "waiting_launcher" ? t("Click Start Game in the Silver Palace launcher. The mods load for this session; the game folder is restored when the game closes.")
    : s.stale ? t("Mod files from the last session are still in the game folder. Restore it before you play.")
    : s.message ? t(s.message) : "";
  $("everlightLoader").value = s.loaderDll;
  $("loaderStatus").textContent = nativeState.auroraMode ? t("Start Silver Palace from Aurora Launcher.") : (s.everlight?.ready ? t("Everlight is downloaded.") : t("Everlight downloads on the first Play with mods."))
    + (s.chksumMismatch ? " " + t("Everlight reported a checksum mismatch in this session.") : "");

  const folder = $("folder");
  folder.textContent = !nativeState.gameFound ? t("Silver Palace not found") : s.phase === "waiting_launcher" ? t("Waiting for the launcher")
    : modded ? t("Mods loaded") : s.phase === "cleaning" ? t("Restoring the game folder") : s.stale ? t("Restore needed")
    : s.exeMismatch ? t("Untested game version") : t("Game folder stock");
  folder.classList.toggle("attention", !nativeState.gameFound || !!(s.stale || s.exeMismatch || s.lastError));
  $("version").textContent = nativeState.gameVersion || "";
  $("version").hidden = !nativeState.gameVersion;
  $("loadoutTitle").textContent = t(modded ? "Mods in this session" : "Mods for the next session");
  renderChips(modded ? s.loadedModIds : Object.keys(nativeState.mods || {}).filter((id) => nativeState.mods[id].staged));
  $("footPatch").textContent = modded ? `${nMods(s.loadedModIds.length)} ${t("loaded")}` : s.stale ? t("Restore needed")
    : n ? `${nMods(n)} ${t("ready for Play")}` : t("Stock game files");
}

async function sessionAction(fn) {
  if (!api || sessionBusy) return;
  sessionBusy = true;
  syncSession();
  try {
    const res = await fn();
    if (res && !res.ok) sessionState = { ...sessionState, lastError: res.error || "" };
  } finally {
    sessionBusy = false;
    const st = await api.getSession();
    if (st) sessionState = st;
    syncSession();
  }
}

btnPlay.addEventListener("click", () => sessionAction(() => api.launchModded()));
$("btnExeAccept").addEventListener("click", () => sessionAction(() => api.launchModded(true)));
btnAlt.addEventListener("click", () => sessionAction(() =>
  btnAlt.dataset.action === "vanilla" ? api.launchVanilla() : api.cleanSession()));
$("auroraMode").addEventListener("change", async (e) => {
  if (api) await api.saveSettings({ auroraMode: e.target.checked });
});
$("everlightLoader").addEventListener("change", (e) => { if (api) api.saveSettings({ everlightLoader: e.target.value }); });
$("btnAurora").addEventListener("click", () => api && api.open("aurora"));

// ---------- game status ----------
function updateGameStatus(status) {
  const found = !!(status && status.gameFound);
  const mode = status?.mode || (found ? "overlay" : "launcher");
  const changed = mode !== document.body.dataset.mode;
  document.body.dataset.mode = mode;
  gameUp = found;
  if (mode === "launcher" && launchBar.parentElement !== $("deck")) $("deck").append(launchBar);
  if (mode === "overlay" && launchBar.parentElement !== drawer) drawer.querySelector("nav").after(launchBar);
  fitDrawer();
  if (changed && !drawer.classList.contains("closing")) enter();
  $("footDot").classList.toggle("ok", found);
  $("footGame").textContent = found && status.bounds
    ? `${t("Silver Palace")} · ${status.bounds.width}×${status.bounds.height}`
    : `${hostSettings.hotkey} · ${t("in-game overlay")}`;
  syncSession();
}

// ---------- boot ----------
function start(language, locale) {
  setLanguage(language, locale);
  document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === LANG));
  renderGifts();
  document.querySelectorAll("main details").forEach(restoreFold);
  updateGameStatus({ gameFound: false });
  syncNativeMods();
  syncAutoStart();
  syncCoffee();
  syncCombat();
  syncHilbert();
}

if (!api) {
  start("", navigator.language);
  enter();
  // design preview (opened as a file): switch between the launcher and the overlay
  const foot = document.querySelector("footer");
  foot.insertAdjacentHTML("beforeend", ' <span id="previewSwitch"><button data-preview="launcher">Launcher</button> / <button data-preview="overlay">Overlay</button></span>');
  for (const b of foot.querySelectorAll("[data-preview]")) b.onclick = () => updateGameStatus({ mode: b.dataset.preview, gameFound: b.dataset.preview === "overlay" });
}

if (api) {
  api.onShow((st) => {
    updateGameStatus(st);
    enter();
    refreshNativeMods();
    refreshCoffee();
    refreshCombat();
    refreshHilbert();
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
  api.onBgMute((st) => showMuteBg(st?.muted));
  api.onUpdate((u) => { updateState = u; syncBanners(); });
  api.onSession((st) => { if (st) { sessionState = st; syncSession(); } });
  api.getSession().then((st) => { if (st) { sessionState = st; syncSession(); } });

  api.getMeta().then((meta) => {
    hostSettings = meta.settings;
    appVersion = meta.version;
    updateState = meta.update || updateState;
    autoStartState = meta.autoStart || autoStartState;
    start(hostSettings.language, meta.locale);
    renderMarkerLegend();
    hkDisplay.textContent = meta.activeHotkey || hostSettings.hotkey;
    $("closeWithGame").checked = !!hostSettings.closeWithGame;
    $("checkUpdates").checked = !!hostSettings.checkUpdates;
    $("coffeeDaily").checked = !!hostSettings.coffeeDaily;
    $("coffeeTime").value = hostSettings.coffeeTime;
    for (const key of [...COMBAT_OPTIONS, ...HILBERT_OPTIONS]) $(key).checked = key === "hilbertSpendVitality" ? hostSettings[key] === true : hostSettings[key] !== false;
    muteBg.checked = hostSettings.muteInBackground === true;
    showMuteBg(meta.bgMute?.muted);
    if (hostSettings.activeTab) switchView(hostSettings.activeTab);
    updateGameStatus(meta.status);
    refreshNativeMods();
    refreshCoffee();
    refreshCombat();
    refreshHilbert();
    api.ready();
  });
}
