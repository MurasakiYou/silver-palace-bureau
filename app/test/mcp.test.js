// npm test — the MCP server answers the protocol handshake and its tools over stdio.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

test("MCP server: initialize, list tools, call them", async () => {
  const appData = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-mcp-"));
  const game = path.join(appData, "Silver Palace");
  const exe = path.join(game, "SilverPalace", "Binaries", "Win64", "SilverPalaceClient-Win64-Shipping.exe");
  fs.mkdirSync(path.dirname(exe), { recursive: true });
  fs.writeFileSync(exe, "");
  fs.mkdirSync(path.join(appData, "Silver Palace Bureau"));
  fs.writeFileSync(path.join(appData, "Silver Palace Bureau", "settings.json"), JSON.stringify({ gameDir: game }));

  const child = spawn(process.execPath, [path.join(__dirname, "..", "src", "mcp", "server.js")], {
    env: { ...process.env, APPDATA: appData }, stdio: ["pipe", "pipe", "inherit"],
  });
  const replies = new Map();
  let buf = "";
  child.stdout.on("data", (d) => {
    buf += d;
    for (let i; (i = buf.indexOf("\n")) >= 0; buf = buf.slice(i + 1)) {
      const msg = JSON.parse(buf.slice(0, i));
      replies.get(msg.id)?.(msg);
    }
  });
  let next = 1;
  const rpc = (method, params) => new Promise((resolve) => {
    const id = next++;
    replies.set(id, resolve);
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
  });

  try {
    const init = await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "test", version: "1" } });
    assert.equal(init.result.serverInfo.name, "silver-palace-bureau");
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");
    const { result } = await rpc("tools/list");
    assert.deepEqual(result.tools.map((t) => t.name), ["get_status", "set_mod", "exploration_left", "gift_guide", "coffee_bot"]);

    const status = JSON.parse((await rpc("tools/call", { name: "get_status", arguments: {} })).result.content[0].text);
    assert.equal(status.game.found, true);
    assert.equal(status.game.folder, game);
    assert.ok(status.mods.some((m) => m.id === "chestMarkers"));

    const gifts = JSON.parse((await rpc("tools/call", { name: "gift_guide", arguments: { character: "Alf", language: "zh" } })).result.content[0].text);
    assert.equal(gifts.length, 1);
    assert.ok(gifts[0].gifts.length > 0);

    const bad = await rpc("tools/call", { name: "set_mod", arguments: { mod: "nope", enabled: true } });
    assert.equal(bad.result.isError, true);
    assert.equal((await rpc("no/such")).error.code, -32601);
  } finally {
    child.kill();
  }
});
