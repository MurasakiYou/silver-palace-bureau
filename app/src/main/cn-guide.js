"use strict";
// Local guide for the CN client. The regular launcher and all mod checks stay intact.
const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const readline = require("node:readline");
const ROOT = path.join(__dirname, "..", "renderer", "cn");
const { pathToFileURL } = require("node:url");
const { ATLAS, KINDS, loadMap, mapPrefs, checklist } = require("./cn-client");
const usable = w => w && !w.isDestroyed();

function prepare(db, saved = {}) {
  const ids = new Set(db.points.map(p => p.id));
  const tags = new Set(db.points.map(p => p.tag));
  const choose = (value, valid, fallback) => Array.isArray(value)
    ? [...new Set(value.filter(v => valid.has(v)))] : fallback;
  const done = choose(saved.done, ids, []);
  return {
    enabled: saved.enabled !== false, done, hud: saved.hud !== false, showDone: saved.showDone === true,
    side: saved.side === "right" ? "right" : "left", rotate: saved.rotate !== false,
    kinds: choose(saved.kinds, new Set(KINDS), ["chest", "post", "puzzle", "safe", "find"]),
    muted: choose(saved.muted, tags, []),
    pin: ids.has(saved.pin) && !done.includes(saved.pin) ? saved.pin : "",
  };
}

function change(db, old, command) {
  const state = { ...old };
  const key = command?.key, value = command?.value;
  switch (key) {
    case "enabled": case "hud": case "showDone": case "rotate":
      if (typeof value !== "boolean") throw Error("invalid option");
      state[key] = value;
      break;
    case "side": case "pin": case "kinds": case "muted":
      state[key] = value;
      break;
    case "item": {
      if (!db.points.some(p => p.id === value)) throw Error("unknown item");
      const done = new Set(old.done);
      if (done.has(value)) done.delete(value); else done.add(value);
      state.done = [...done];
      break;
    }
    default: throw Error("unknown option");
  }
  return prepare(db, state);
}

function setup(host) {
  const { BrowserWindow, screen, ipcMain, globalShortcut } = require("electron");
  const dir = path.join(host.userDir, ATLAS);
  const profile = path.join(host.userDir, "cn-map.json");
  const helper = host.helper;
  let db = null, prefs, stamp, installing = false;
  function reload() {
    if (!db) db = loadMap(host.userDir);
    if (!db) return;
    const next = fs.statSync(profile, { throwIfNoEntry: false })?.mtimeMs || 0;
    if (stamp !== next) {
      prefs = prepare(db, mapPrefs(host.userDir));
      stamp = next;
      updateSettings();
    }
  }
  function install(archive) {
    if (installing || db) return false;
    installing = true;
    const args = ["atlas", "--install", dir];
    if (archive) args.push(archive);
    return new Promise(resolve => {
      const child = spawn(helper, args, { windowsHide: true, stdio: "ignore" });
      child.on("error", () => { installing = false; resolve(false); });
      child.on("close", code => {
        installing = false;
        if (!code && !shutdown) {
          try { reload(); } catch { resolve(false); return; }
        }
        resolve(!!db);
      });
    });
  }
  let worker = null, large = null, mini = null, active = false, hot = false;
  let nextTry = 0, lastPulse = 0, last = null, showing = false, shutdown = false, failed = 0;
  let signal = { phase: "waiting" };
  let lastBox = "";
  const send = (w, k, data) => {
    if (usable(w) && !w.webContents.isDestroyed() && !w.webContents.isLoadingMainFrame()) w.webContents.send(k,data);
  };
  function summary() {
    if (!db) return { installed: false, installing };
    return { installed: true, phase: signal.phase, hot, total: db.points.length, codes: db.points.filter(p => p.code).length,
      done: prefs.done.length, enabled: prefs.enabled, hud: prefs.hud, side: prefs.side, rotate:prefs.rotate, kinds: prefs.kinds };
  }
  function updateSettings() {
    for (const w of [large, mini]) send(w,"cn:state", prefs);
    send(host.main(), "cn:brief", summary());
  }
  function report(data) {
    const changed = data.phase !== signal.phase;
    signal = data;
    if (data.phase === "found") last = { ...data, at: Date.now() };
    if (changed) send(host.main(),"cn:brief",summary());
    if (changed || data.phase === "found") {
      for (const w of [large,mini]) send(w, "cn:pose", data);
    }
    if (signal.phase !== "found") hideMini();
  }
  function hideMini() {
    if (showing && usable(mini)) mini.hide();
    showing = false;
  }
  function closedMap() {
    if (!usable(large)) return;
    large.close();
  }
  function createPage(small, dimensions, initial) {
    const w = new BrowserWindow({
      ...dimensions, show: false, frame: false, autoHideMenuBar: true,
      backgroundColor: small ? "#00000000" : "#0b1723", transparent: small,
      resizable: !small, minimizable: !small, maximizable: !small, fullscreenable: false,
      alwaysOnTop: small || !!host.game(), skipTaskbar: small, focusable: !small, hasShadow: !small,
      title: "Silver Palace Bureau",
      webPreferences: {preload: path.join(ROOT, "bridge.js"), nodeIntegration:false, contextIsolation:true,
        sandbox:true, spellcheck:false, backgroundThrottling: !small},
    });
    if (small) {
      mini = w;
      w.setIgnoreMouseEvents(true);
      w.setAlwaysOnTop(true,"screen-saver");
    } else large = w;
    w.webContents.setWindowOpenHandler(() => ({ action:"deny" }));
    w.webContents.on("will-navigate", e => e.preventDefault());
    w.on("closed", () => {
      if (w === mini) { mini = null; showing = false; lastBox = ""; }
      if (w === large) large = null;
    });
    if (!small) w.once("ready-to-show", () => { if (usable(w)) {w.show();w.focus();} });
    w.loadFile(path.join(ROOT, small ? "hud.html" : "atlas.html"), { query:{kind:initial, language:host.language()} })
      .catch(e => { host.log("CN map view failed " + e.message); if (usable(w)) w.destroy(); });
    return w;
  }
  function openMap(kind="all") {
    if (!host.cn() || shutdown || !db) return;
    if (![...KINDS, "all","codes"].includes(kind)) kind="all";
    hideMini();
    if (usable(large)) {
      if (large.isMinimized()) large.restore();
      large.show();large.focus();send(large,"cn:jump",kind);return;
    }
    const win = host.main();
    const wa = (usable(win) ? screen.getDisplayMatching(win.getBounds()) : screen.getPrimaryDisplay()).workArea;
    const width = Math.max(600,Math.min(1280,wa.width-48)),height=Math.max(400,Math.min(824,wa.height-56));
    createPage(false, {width,height,minWidth: Math.min(830,width),minHeight: Math.min(554,height),
      x:Math.round(wa.x+(wa.width-width)/2),y:Math.round(wa.y+(wa.height-height)/2)},kind);
  }
  function placeMini(game) {
    if (!prefs.hud || signal.phase !== "found" || usable(large) && !large.isMinimized() || !host.foreground(game)) {
      hideMini(); return;
    }
    const r=screen.screenToDipRect(null,game.rect);
    const width = Math.max(182, Math.min(275, Math.round(r.height*.21)));
    const height = Math.round(width*1.31), edge = Math.round(r.height*.025);
    const box = {width,height,x: prefs.side === "right" ? r.x+r.width-width-edge : r.x+edge,
      y: r.y + r.height-height-Math.round(r.height*.12)};
    const key=JSON.stringify(box);
    if (!usable(mini)) { createPage(true,box,"all"); lastBox=key;return; }
    if (key !== lastBox) {mini.setBounds(box);lastBox=key;}
    if (!showing && !mini.webContents.isLoadingMainFrame()) {mini.showInactive();showing=true;}
  }
  function stop() {
    if (worker) {
      const old=worker;worker=null;
      old.stdin?.end();
      if (!old.killed) old.kill();
    }
    lastPulse=0;
    hideMini();
  }
  function start() {
    if (worker || Date.now()<nextTry || shutdown) return;
    if (!fs.existsSync(helper)) { report({phase:"error"});nextTry=Date.now()+30000;return; }
    const proc = spawn(helper, ["atlas","--observe",dir], {
      windowsHide:true,stdio:["pipe","pipe","pipe"],shell:false
    });
    worker=proc;lastPulse=Date.now();report({phase:"search"});
    let err = "";
    proc.stdin.on("error",()=>{});
    proc.stderr.on("data",buf => { err=(err+buf.toString()).slice(-250); });
    const onExit = () => {
      if (proc !== worker) return;
      worker=null;failed++;
      nextTry=Date.now()+Math.min(60000,5000*failed);
      report({phase:"error"});
      host.log("CN map reader stopped " + (err.trim().split(/\r?\n/).pop() || "worker exit"));
    };
    proc.once("error", onExit);
    proc.once("close",onExit);
    const lines = readline.createInterface({input:proc.stdout,crlfDelay:Infinity});
    lines.on("line",line=>{
      if (worker!==proc || line.length>400) return;
      let frame;
      try { frame=JSON.parse(line); } catch { return; }
      if (!["found","search","inactive","size","capture"].includes(frame?.phase)) return;
      if (frame.phase === "found" && (!Number.isFinite(frame.x) || frame.x<0 || frame.x>6144 ||
          !Number.isFinite(frame.y) || frame.y<0 || frame.y>4096 || !Number.isFinite(frame.angle) ||
          !Number.isFinite(frame.quality) || frame.quality<.565 || frame.quality>1)) return;
      lastPulse=Date.now();failed=0;
      if (frame.phase==="found") {
        const front=host.playing() && host.game();
        if (!front || !host.foreground(front)) { report({phase:"inactive"}); return; }
        if (host.busy()) { report({phase:"automation"}); return; }
      }
      report(frame);
    });
  }
  function shortcut(want) {
    if (hot && !want) {
      globalShortcut.unregister("Alt+M");
      hot=false;send(host.main(),"cn:brief",summary());
    } else if (!hot && want && !globalShortcut.isRegistered("Alt+M")) {
      hot=globalShortcut.register("Alt+M",()=>{
        if (usable(large) && large.isFocused()) return closedMap();
        const current=host.game();
        if (current && host.foreground(current) || host.main()?.isFocused()) openMap();
      });
      if (hot) send(host.main(),"cn:brief",summary());
    }
  }
  function tick() {
    if (shutdown) return;
    const cn = host.cn();
    if (cn) reload();
    const enabled=cn && !!db;
    const current=enabled && host.playing() && host.game();
    if (!enabled && !active) return;
    if (!enabled && active) {
      closedMap();last=null;
      if (usable(mini)) mini.destroy();
    }
    active=enabled;
    const fg=current && host.foreground(current);
    shortcut(!!(current && (fg || large?.isFocused() || host.main()?.isFocused())));
    const phase=!current ? "waiting" : !prefs.enabled ? "off" : host.busy() ? "automation" : "";
    if (phase) {
      if (worker) stop();
      if (phase==="waiting") last=null;
      if (signal.phase!==phase) report({phase});
      return;
    }
    if (!fg) {
      hideMini();
      if (signal.phase==="found") report({phase:"inactive"});
      return;
    }
    if (!worker) start();
    if (worker && Date.now()-lastPulse>8500) {
      stop(); nextTry=Date.now()+4000; report({phase:"error"});return;
    }
    if (Date.now()-lastPulse>1250) hideMini();
    else placeMini(current);
  }
  function save(command) {
    if (!db) return false;
    const update = change(db,prefs,command);
    fs.writeFileSync(profile + ".tmp", JSON.stringify(update)+"\n", "utf8");
    fs.renameSync(profile+".tmp",profile);
    prefs = update;
    stamp = fs.statSync(profile).mtimeMs;
    updateSettings();
    if (!prefs.hud || !prefs.enabled) hideMini();
    return true;
  }
  const allowed = (e,w) => usable(w) && e.sender===w.webContents && e.senderFrame===w.webContents.mainFrame;
  ipcMain.handle("cn:guide",(e,cmd)=>{
    const home=allowed(e,host.main()),atlas=allowed(e,large),hud=allowed(e,mini);
    if (!home && !atlas && !hud) throw Error("unknown guide surface");
    if (host.cn()) reload();
    if (cmd?.op==="init") return home ? summary() : {db,prefs,signal,last,base:pathToFileURL(dir+path.sep).href};
    if (!db) return null;
    if (!host.cn() || hud) return null;
    if (cmd?.op==="open" && home) openMap(cmd.kind);
    else if (cmd?.op==="close" && atlas) {
      // Reply to the isolated renderer before destroying its frame.
      const requested=large;
      setTimeout(()=>{ if (large===requested) closedMap(); },70);
      return true;
    }
    else if (cmd?.op==="prefs") save(cmd);
    return home ? summary() : prefs;
  });
  const poll=setInterval(()=>{
    try { tick(); } catch (e) {
      hideMini();
      if (signal.phase!=="error") host.log("CN guide " + e.message);
      report({phase:"error"});
    }
  },250);
  poll.unref();
  return {
    openMap, install, reload, summary, save,
    checklist() { reload(); return checklist(db, prefs); },
    resetShortcut() {hot=false;}, shutdown() {
      shutdown=true;clearInterval(poll);shortcut(false);stop();
      if (usable(large)) large.destroy();
      if (usable(mini)) mini.destroy();
      ipcMain.removeHandler("cn:guide");
    },
  };
}

module.exports = {setup, prepare, change};
