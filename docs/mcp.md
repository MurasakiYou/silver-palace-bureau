# Use Silver Palace Bureau with an AI assistant (MCP)

The Bureau includes a [Model Context Protocol](https://modelcontextprotocol.io) server. Any MCP client (Claude Desktop,
Claude Code, Cursor, ChatGPT desktop, VS Code, Windsurf, Cline…) can then check and switch your Silver Palace mods,
read the exploration checklist and gift guide, and start or stop the Coffeehouse bot.

中文：事务局内置 MCP 服务器。在事务局 **设置 → AI 助手 → 复制 MCP 配置**，粘贴到你的 AI 客户端即可。

## Set it up

1. Install and open the Bureau once (it finds your game folder).
2. **Settings → AI assistants → Copy MCP config.** This puts a ready-made config with the right paths for your PC on the clipboard.
3. Paste it into your client and restart the client:
   - **Claude Desktop**: Settings → Developer → Edit Config (`%APPDATA%\Claude\claude_desktop_config.json`), merge the `mcpServers` entry.
   - **Claude Code**: `claude mcp add-json silver-palace-bureau '<the "silver-palace-bureau" object>'`.
   - **Cursor**: `%USERPROFILE%\.cursor\mcp.json`.
   - **VS Code**: `.vscode/mcp.json` or the user `mcp.json` (the key is `servers` instead of `mcpServers`).

The copied config looks like this (paths are your own):

```json
{
  "mcpServers": {
    "silver-palace-bureau": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\silver-palace-bureau\\Silver Palace Bureau.exe",
      "args": ["C:\\Users\\you\\AppData\\Local\\Programs\\silver-palace-bureau\\resources\\app\\src\\mcp\\server.js"],
      "env": { "ELECTRON_RUN_AS_NODE": "1" }
    }
  }
}
```

`ELECTRON_RUN_AS_NODE=1` runs the Bureau's own executable as plain Node.js: no window opens and nothing else needs to be
installed. From a source checkout you can use `node app/src/mcp/server.js` instead.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `get_status` | – | Game running/found, folder, game version and the version the mods were built for; every mod with `on` (chosen for the next Play), `inRunningSession`, `beta`, `live`; the Coffeehouse bot's state. |
| `set_mod` | `mod` (id), `enabled` (bool) | Saved: the mod loads the next time the user presses Play in the Bureau. |
| `exploration_left` | `district` (optional) | Chests, Lost Packages and open mini-games left per district, as last counted in game. |
| `gift_guide` | `character`, `language` (`en`/`zh`), both optional | Each character's favourite gifts with Trust and Curio Exchange price. |
| `coffee_bot` | `action` (`start`/`stop`/`status`), `floor` | Starts or stops the Coffeehouse bot. Starting shows a Windows permission prompt on the PC. |

Mod ids: `chestMarkers` (exploration markers), `coreMarker` (puzzle item markers), `safeCode`, `nativeSubtitles`,
`hideUid`, `cameraUnlock`, `solidCharacters`, `muninHair` (short ponytail), `muninCurl` (no front curl).

## Things to ask

- "Which Silver Palace mods do I have on?"
- "Turn on exploration markers and hide my UID."
- "How many chests are left in Dayfair Way?"
- "What should I give Argos?" / "雾宁喜欢什么礼物？"
- "Spend my Free Time in the Coffeehouse but keep 40."

## Notes

- Mods load only when the user starts the game with Play in the Bureau, for that session. The server cannot start the game.
- The server reads the same settings as the Bureau (`%APPDATA%\Silver Palace Bureau\settings.json`) and finds the game
  the same way.
- It speaks MCP over stdio (JSON-RPC 2.0, one message per line) and has no dependencies; see
  [`app/src/mcp/server.js`](../app/src/mcp/server.js).

## CN client

With the CN launcher selected, `get_status` includes `cnOptions` with map availability and optional script feedback. `set_mod` continues to control the existing staged mods. Change optional script settings in Gameplay. When a CN atlas is installed, `exploration_left` reports its manual checkmarks. See [CN setup](cn-client.md).
