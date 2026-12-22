// MCP server (stdio, JSON-RPC 2.0, no dependencies): lets an AI assistant read and switch the Bureau's mods,
// read the exploration checklist and gift guide, and start or stop the Coffeehouse bot.
// Run it with the Bureau's own executable in Node mode:
//   "Silver Palace Bureau.exe" <install>\resources\app\src\mcp\server.js   with ELECTRON_RUN_AS_NODE=1
// The Bureau's Settings → AI assistants → "Copy MCP config" writes exactly that for your PC.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");
const vm = require("node:vm");
const Settings = require("../main/settings");
const { NativeMods, MOD_DEFS } = require("../main/native-mods");
const { findGameDir, normalize } = require("../main/game-dir");
const { isCN, cnState, checklist, mapPrefs, loadMap } = require("../main/cn-client");
const { findLauncher } = require("../main/mod-session");
const coffeeBot = require("../main/coffee-bot");

const APP_DIR = path.resolve(__dirname, "..", "..");
const VERSION = JSON.parse(fs.readFileSync(path.join(APP_DIR, "package.json"), "utf8")).version;
// Installed: <install>\resources\app. From source: <repo>\app, with the builds in <repo>\build\resources.
const RESOURCES = path.basename(APP_DIR) === "app" && path.basename(path.dirname(APP_DIR)) === "resources"
  ? path.dirname(APP_DIR) : path.join(APP_DIR, "..", "build", "resources");
const USER_DIR = path.join(process.env.APPDATA || "", "Silver Palace Bureau"); // the Bureau's userData folder
const log = (msg) => process.stderr.write(`${msg}\n`);

const settings = Settings.open(path.join(USER_DIR, "settings.json"), log);
const mods = new NativeMods(path.join(RESOURCES, "mods"), log, { stateDir: USER_DIR });
const coffee = coffeeBot(path.join(RESOURCES, "bot"), USER_DIR, log);
let ready = (async () => mods.setGameDir(normalize(settings.data.gameDir) || await findGameDir()))();

const MOD_IDS = MOD_DEFS.map((d) => d.id);
const TOOLS = [
  {
    name: "get_status",
    description: "Silver Palace Bureau status: whether Silver Palace is running, its folder and version, every mod (chosen or not, loaded in the running session, beta) and the Coffeehouse bot. Call this first.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "set_mod",
    description: "Choose whether one Silver Palace mod loads. The selection applies to Play sessions or to Aurora mod syncing.",
    inputSchema: {
      type: "object",
      properties: {
        mod: { type: "string", enum: MOD_IDS, description: "chestMarkers = exploration markers (chests, Lost Packages, mini-games, Cognito Pins); coreMarker = puzzle item markers; safeCode = safe passcodes; nativeSubtitles; hideUid; cameraUnlock = free camera pitch; solidCharacters; muninHair = Munin short ponytail; muninCurl = Munin without the front curl" },
        enabled: { type: "boolean" },
      },
      required: ["mod", "enabled"],
    },
  },
  {
    name: "exploration_left",
    description: "Chests, Lost Packages and open mini-games still to find in each Silver Palace district, as last counted by exploration markers or manually checked on the CN map.",
    inputSchema: { type: "object", properties: { district: { type: "string", description: "Only this district (part of its name)" } } },
  },
  {
    name: "gift_guide",
    description: "The gifts each Silver Palace character likes: Trust gained and the price in Antique Coins at the Curio Exchange (null = a personal gift you cannot buy).",
    inputSchema: {
      type: "object",
      properties: {
        character: { type: "string", description: "Only this character (English or Chinese name)" },
        language: { type: "string", enum: ["en", "zh"], description: "Names in English (default) or Simplified Chinese" },
      },
    },
  },
  {
    name: "coffee_bot",
    description: "Start, stop or check the Coffeehouse bot, which plays Peak Service and claims rewards until Free Time is down to `floor`. Starting shows a Windows permission prompt on the user's PC (the game runs as administrator), and the game must be open in English or Simplified Chinese.",
    inputSchema: {
      type: "object",
      properties: {
        action: { type: "string", enum: ["start", "stop", "status"] },
        floor: { type: "integer", minimum: 0, maximum: 300, description: "Free Time to keep (default 0)" },
      },
      required: ["action"],
    },
  },
];

function modList(snap) {
  return Object.values(snap.mods).map((m) => ({
    id: m.id, name: m.label, on: m.desired, inRunningSession: m.activeInSession, beta: m.beta, live: m.live,
  }));
}

async function call(name, args = {}) {
  await ready;
  const current = Settings.open(path.join(USER_DIR, "settings.json"), log).data;
  mods.auroraMode = current.auroraMode;
  if (current.gameDir && current.gameDir !== mods.gameDir) mods.setGameDir(normalize(current.gameDir));
  const launcherExe = current.launcherExe || findLauncher(mods.gameDir);
  const cn = isCN(launcherExe) || isCN(findLauncher(mods.gameDir));
  const context = { gameDir: mods.gameDir, launcherExe, userDir: USER_DIR };
  if (name === "get_status") {
    const s = await mods.getState();
    return {
      bureauVersion: VERSION,
      game: { running: s.gameRunning, found: s.gameFound, folder: s.gameDir, version: s.gameVersion, modsBuiltFor: s.builtFor },
      note: s.auroraMode ? "Start the game from Aurora Launcher." : "Mods load only when the game is started with Play in the Bureau, for that session.",
      lastError: s.lastError || undefined,
      mods: modList(s),
      cnOptions: cn ? cnState({ ...context, cn, playing: s.gameRunning }) : undefined,
      coffeeBot: coffee.state(),
    };
  }
  if (name === "set_mod") {
    if (!MOD_IDS.includes(args.mod)) throw new Error(`Unknown mod: ${args.mod}. Known: ${MOD_IDS.join(", ")}`);
    const res = await mods.setDesired(args.mod, !!args.enabled);
    if (!res.ok) throw new Error(res.error);
    const m = res.state.mods[args.mod];
    return {
      mod: args.mod, on: m.desired,
      result: mods.auroraMode ? "saved: AuroraMods syncs while the game is closed" : "saved: loads the next time the game is started with Play in the Bureau",
    };
  }
  if (name === "exploration_left") {
    const file = path.join(mods.gameDir, "SilverPalace", "Saved", "LocalCache", "BureauExploration.txt");
    const local = cn && checklist(loadMap(USER_DIR), mapPrefs(USER_DIR));
    const text = local || (fs.existsSync(file) ? fs.readFileSync(file, "utf8") : "");
    if (!text) return { note: "Nothing counted yet: switch on Exploration markers and walk around the city in game." };
    const out = {};
    for (const line of text.split("\n").filter(Boolean)) {
      const [district, kind, left, total] = line.split("\t");
      if (args.district && !district.toLowerCase().includes(String(args.district).toLowerCase())) continue;
      const row = ((out[district] ??= {})[kind] ??= { left: 0, total: 0 });
      row.left += Number(left);
      row.total += Number(total);
    }
    return { districts: out, note: local ? "Local map checkmarks, not live quest state." : "total 0 = mini-games, whose total is unknown until each is triggered" };
  }
  if (name === "gift_guide") {
    const gifts = vm.runInNewContext(fs.readFileSync(path.join(APP_DIR, "src", "renderer", "js", "gifts.js"), "utf8") + ";GIFTS");
    const zh = args.language === "zh";
    const want = String(args.character || "").toLowerCase();
    return gifts
      .filter((c) => !want || c.name.toLowerCase().includes(want) || c.name_zh.includes(args.character))
      .map((c) => ({ character: zh ? c.name_zh : c.name, gifts: c.gifts.map((g) => ({ gift: zh ? g.name_zh : g.name, trust: g.trust, priceAntiqueCoins: g.price })) }));
  }
  if (name === "coffee_bot") {
    if (args.action === "start") return coffee.start(args.floor ?? 0);
    if (args.action === "stop") return coffee.stop();
    return coffee.state();
  }
  throw new Error(`Unknown tool: ${name}`);
}

const send = (msg) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...msg }) + "\n");

async function handle(msg) {
  const { id, method, params } = msg;
  if (id === undefined) return; // notifications (initialized, cancelled) need no answer
  try {
    if (method === "initialize") {
      return send({ id, result: {
        protocolVersion: params?.protocolVersion || "2025-06-18",
        capabilities: { tools: {} },
        serverInfo: { name: "silver-palace-bureau", title: "Silver Palace Bureau", version: VERSION },
        instructions: "Tools for the Silver Palace (白银之城) game's Bureau mod manager. Call get_status first; mod ids come from it.",
      } });
    }
    if (method === "ping") return send({ id, result: {} });
    if (method === "tools/list") return send({ id, result: { tools: TOOLS } });
    if (method === "tools/call") {
      try {
        const out = await call(params?.name, params?.arguments || {});
        return send({ id, result: { content: [{ type: "text", text: JSON.stringify(out, null, 2) }] } });
      } catch (e) {
        return send({ id, result: { content: [{ type: "text", text: e.message }], isError: true } });
      }
    }
    send({ id, error: { code: -32601, message: `Method not found: ${method}` } });
  } catch (e) {
    send({ id, error: { code: -32603, message: e.message } });
  }
}

let inflight = 0, closed = false;
readline.createInterface({ input: process.stdin }).on("line", (line) => {
  if (!line.trim()) return;
  let msg;
  try { msg = JSON.parse(line); } catch { return send({ id: null, error: { code: -32700, message: "Parse error" } }); }
  inflight++;
  handle(msg).finally(() => { if (--inflight === 0 && closed) process.exit(0); });
}).on("close", () => { closed = true; if (inflight === 0) process.exit(0); });
