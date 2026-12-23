"use strict";
const { contextBridge, ipcRenderer } = require("electron");
const listen = (event, fn) => ipcRenderer.on(event, (_, value) => fn(value));
contextBridge.exposeInMainWorld("atlas", {
  init: () => ipcRenderer.invoke("cn:guide",{op:"init"}),
  set: (key,value) => ipcRenderer.invoke("cn:guide",{op:"prefs",key,value}),
  close: () => ipcRenderer.invoke("cn:guide",{op:"close"}),
  onSettings: fn => listen("cn:state",fn),
  onPose: fn => listen("cn:pose",fn),
  onJump: fn => listen("cn:jump",fn),
});
