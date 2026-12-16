"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("bureau", {
  ready: () => ipcRenderer.send("bureau:ready"),
  hide: () => ipcRenderer.send("bureau:hide"),
  quit: () => ipcRenderer.send("bureau:quit"),
  getMeta: () => ipcRenderer.invoke("bureau:get-meta"),
  saveSettings: (patch) => ipcRenderer.invoke("bureau:save-settings", patch),
  getNativeMods: () => ipcRenderer.invoke("native-mods:get-state"),
  setNativeMod: (id, enable) => ipcRenderer.invoke("native-mods:set", id, enable),
  chooseGameDir: () => ipcRenderer.invoke("bureau:choose-game-dir"),
  getAutoStart: () => ipcRenderer.invoke("bureau:get-autostart"),
  setAutoStart: (enable) => ipcRenderer.invoke("bureau:set-autostart", enable),
  getUpdate: () => ipcRenderer.invoke("bureau:get-update"),
  copyMcpConfig: () => ipcRenderer.invoke("bureau:copy-mcp"),
  open: (what) => ipcRenderer.invoke("bureau:open", what),
  getChecklist: () => ipcRenderer.invoke("checklist:get"),
  getCoffee: () => ipcRenderer.invoke("coffee:get"),
  startCoffee: (floor) => ipcRenderer.invoke("coffee:start", floor),
  stopCoffee: () => ipcRenderer.invoke("coffee:stop"),
  onShow: (fn) => ipcRenderer.on("bureau:show", (_e, status) => fn(status)),
  onHideRequest: (fn) => ipcRenderer.on("bureau:hide-request", () => fn()),
  onGame: (fn) => ipcRenderer.on("bureau:game", (_e, status) => fn(status)),
  onNativeMods: (fn) => ipcRenderer.on("bureau:native-mods", (_e, state) => fn(state)),
  onUpdate: (fn) => ipcRenderer.on("bureau:update", (_e, update) => fn(update)),
});
