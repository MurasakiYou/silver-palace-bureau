"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function bureau(argv = []) {
  const handlers = {};
  const register = (name, fn) => { handlers[name] = fn; };
  const app = { getPath: () => ".", getLocale: () => "zh-CN", requestSingleInstanceLock: () => true,
    on() {}, whenReady: () => new Promise(() => {}) };
  const data = { language: "" };
  const reloads = [], shown = [];
  const webContents = {
    reload: () => reloads.push(data.language),
    send: (channel, status) => { if (channel === "bureau:show") shown.push(status.mode); },
  };
  const file = require.resolve("../src/main/main");
  const context = vm.createContext({
    __dirname: path.dirname(file), process: { argv, on() {} }, webContents, data,
    require: (id) => id === "electron" ? { app, ipcMain: { on: register, handle: register } }
      : id.startsWith("node:") ? require(id) : {},
  });
  vm.runInContext(fs.readFileSync(file, "utf8"), context);
  const setState = vm.runInContext(`
    settings = { data, save: patch => Object.assign(data, patch) };
    modSession = {};
    win = { webContents, isDestroyed: () => false };
    wireIpc();
    (next, mode) => { state = next; status.mode = mode; };
  `, context);
  return { reloads, shown, setState, ready: handlers["bureau:ready"],
    save: patch => handlers["bureau:save-settings"]({}, patch) };
}

test("only a change of effective language reloads the saved settings", async () => {
  const { save, reloads } = bureau();
  await save({ language: "zh" });
  await save({ activeTab: "gameplay" });
  await save({ language: "en" });
  await save({ language: "en" });
  await save({ language: "zh" });
  assert.deepEqual(reloads, ["en", "zh"]);
});

test("a background launch restores the visible drawer on reload", () => {
  const { ready, shown, setState } = bureau(["--background"]);
  ready();
  setState("shown", "launcher");
  ready();
  setState("shown", "overlay");
  ready();
  assert.deepEqual(shown, ["launcher", "overlay"]);
});
