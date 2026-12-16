// npm test — when the daily Coffeehouse run starts, with a stand-in bot.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const coffeeBot = require("../src/main/coffee-bot");

test("runs once a day, after the set time, when idle, and retries a run that did not finish", async () => {
  const s = { coffeeDaily: false, coffeeTime: "12:00", coffeeDay: "" };
  const save = (patch) => Object.assign(s, patch);
  const bot = { on: false, last: "", starts: 0, running: () => bot.on, lastLine: () => bot.last, start: async () => { bot.starts++; bot.on = true; } };
  const { daily } = coffeeBot("nowhere", "nowhere");
  const at = async (day, h, m, idle = 600) => { await daily(s, save, idle, new Date(2026, 11, day, h, m), bot); return bot.starts; };

  assert.equal(await at(1, 13, 0), 0); // switched off
  s.coffeeDaily = true;
  assert.equal(await at(1, 11, 59), 0); // too early
  assert.equal(await at(1, 12, 0, 60), 0); // still at the PC
  assert.equal(await at(1, 12, 1), 1);
  assert.equal(await at(1, 12, 2), 1); // still running
  bot.on = false;
  bot.last = "12:03:00 I exit: lost";
  assert.equal(await at(1, 12, 10), 1); // failed: waits half an hour
  assert.equal(await at(1, 12, 40), 2);
  bot.on = false;
  bot.last = "12:50:00 I exit: done: Free Time 0 is at the floor 0";
  assert.equal(await at(1, 13, 30), 2);
  assert.equal(s.coffeeDay, "2026-12-01");
  assert.equal(await at(2, 12, 5), 3); // next day
  for (const [h, m] of [[12, 40], [13, 15], [13, 50], [14, 30]]) { bot.on = false; bot.last = "exit: lost"; await at(2, h, m); }
  assert.equal(bot.starts, 5); // three tries a day
});
