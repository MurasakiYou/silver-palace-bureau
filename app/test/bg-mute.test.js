// node --test companion/bureau/test/*.test.js — "Mute in background" mutes on focus loss and never leaves the game muted.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { EventEmitter } = require("node:events");
const Settings = require("../src/main/settings");
const { createBgMute, gameFocused } = require("../src/main/bg-mute");

// A stand-in for audio_mute.ps1: answers each command on one game audio session.
function fakeHelpers(sessions = 1) {
  const made = [];
  const spawnHelper = () => {
    const h = new EventEmitter();
    h.sent = [];
    h.ended = false;
    h.stdout = new EventEmitter();
    h.stdin = Object.assign(new EventEmitter(), {
      write(text) {
        for (const cmd of text.split("\n").filter(Boolean)) {
          h.sent.push(cmd);
          if (cmd !== "quit") h.stdout.emit("data", `ok ${cmd}d=${sessions}\r\n`);
        }
      },
      end() { h.ended = true; },
    });
    made.push(h);
    return h;
  };
  return { made, spawnHelper };
}

const GAME = 101, BUREAU = 202, OTHER = 303;
const focusOf = (fg, hwnd = GAME, minimized = false) => gameFocused({ hwnd, fg, ownHwnd: BUREAU, minimized });

test("off by default", () => {
  assert.strictEqual(Settings.DEFAULTS.muteInBackground, false);
  assert.ok(!("lockboxOverlay" in Settings.DEFAULTS));
});

test("focus loss mutes, focus regain unmutes, each sent once", () => {
  const { made, spawnHelper } = fakeHelpers();
  const bg = createBgMute("nowhere", () => {}, { spawnHelper });
  const tick = (fg) => bg.sync({ enabled: true, gameRunning: true, focused: focusOf(fg) });

  tick(GAME);
  tick(GAME);
  assert.deepStrictEqual(made[0].sent, ["unmute"]); // makes sure a mute Windows kept from last time is gone
  tick(OTHER);
  tick(OTHER);
  assert.deepStrictEqual(made[0].sent, ["unmute", "mute"]);
  assert.deepStrictEqual(bg.state(), { enabled: true, muted: true });
  tick(GAME);
  assert.deepStrictEqual(made[0].sent, ["unmute", "mute", "unmute"]);
  assert.strictEqual(bg.state().muted, false);
  assert.strictEqual(made.length, 1);
});

test("the Bureau overlay in front does not mute the game; a minimized game does", () => {
  assert.strictEqual(focusOf(BUREAU), true);
  assert.strictEqual(focusOf(OTHER), false);
  assert.strictEqual(focusOf(OTHER, 0, true), false); // minimized: locate() finds no window
  assert.strictEqual(focusOf(OTHER, 0, false), true); // no window at all: starting or closing, keep the sound

  const { made, spawnHelper } = fakeHelpers();
  const bg = createBgMute("nowhere", () => {}, { spawnHelper });
  for (const fg of [GAME, BUREAU, BUREAU]) bg.sync({ enabled: true, gameRunning: true, focused: focusOf(fg) });
  assert.deepStrictEqual(made[0].sent, ["unmute"]);
});

test("switching off while muted unmutes at once and lets the helper go", () => {
  const { made, spawnHelper } = fakeHelpers();
  const bg = createBgMute("nowhere", () => {}, { spawnHelper });
  bg.sync({ enabled: true, gameRunning: true, focused: false });
  bg.sync({ enabled: false, gameRunning: true, focused: false });
  assert.deepStrictEqual(made[0].sent, ["mute", "unmute", "quit"]);
  assert.strictEqual(made[0].ended, true);
  assert.deepStrictEqual(bg.state(), { enabled: false, muted: false });
  bg.sync({ enabled: false, gameRunning: true, focused: false });
  assert.strictEqual(made.length, 1); // off stays quiet
});

test("game exit or stop() while muted unmutes", () => {
  for (const end of [(bg) => bg.sync({ enabled: true, gameRunning: false, focused: true }), (bg) => bg.stop()]) {
    const { made, spawnHelper } = fakeHelpers();
    const bg = createBgMute("nowhere", () => {}, { spawnHelper });
    bg.sync({ enabled: true, gameRunning: true, focused: false });
    end(bg);
    assert.deepStrictEqual(made[0].sent, ["mute", "unmute", "quit"]);
    assert.strictEqual(made[0].ended, true);
  }
});

test("a command that reaches no audio session yet is sent again later, not every tick", () => {
  let t = 0;
  const { made, spawnHelper } = fakeHelpers(0); // the game has not opened its audio yet
  const bg = createBgMute("nowhere", () => {}, { spawnHelper, now: () => t });
  const tick = () => bg.sync({ enabled: true, gameRunning: true, focused: false });
  tick();
  t += 350;
  tick();
  assert.deepStrictEqual(made[0].sent, ["mute"]);
  t += 2000;
  tick();
  assert.deepStrictEqual(made[0].sent, ["mute", "mute"]);
});
