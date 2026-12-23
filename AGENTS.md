# AGENTS.md: guide for AI coding agents

Silver Palace Bureau is a Windows QoL toolkit (with a few built-in mods) for the game Silver Palace (白银之城, UE 5.4, global PC client).

## Layout

| Path | What |
|---|---|
| `app/` | Electron app. `src/main/` main process: `native-mods.js` (which mods load next, their build files, cleanup of 1.0/1.1 installs), `mod-session.js` (Play: downloads Everlight from Aurora's GitHub at a pinned commit, deploys mods + Everlight for one session, restores the game folder on exit; `session_cleanup.ps1` finishes that if the Bureau quit first), `game-dir.js` (find the game), `elevated.js` (start `helper.exe` as administrator), `coffee-bot.js` / `combat-bot.js` / `hilbert-bot.js` / `gambit-bot.js` (start, stop and read the status of each helper), `main.js` (tray, desktop launcher / overlay drawer, IPC, update check). `src/renderer/` the drawer UI (`i18n.js` holds the Chinese strings). `src/mcp/server.js` dependency-free MCP server. `test/` node:test suites. |
| `automation/` | The helpers (Python, OpenCV, RapidOCR): `core/` screen capture, input, window; `tasks/coffee.py` (Coffeehouse), `combat.py` (Combat Assist), `hilbert.py` + `hilbert_vision.py` (Hilbert's Hotel), `gambit.py` + `automation/gambit/` (Scarlet Gambit: `policy.lua` decides, on the game's own rule scripts); `templates/` UI crops; `tests/`. Game-derived assets go in the untracked `assets/` (docs/building.md). |
| `builder/` | Python mod builders. `lua_patch.py` swaps one function in a compiled Lua 5.4 game script; each `<mod>.py` has the old and new function and an offline `check()` in Lua with stand-ins. `config.py` reads paths from environment variables. |
| `scripts/` | `release.ps1` (full release), `screenshots.js` (README images), `helper_entry.py` (PyInstaller entry for `helper.exe`). |
| `docs/` | User docs, the GitHub Pages site (`index.html`), `mcp.md`, `building.md`. |
| `release-manifests/<version>/` | The `SHA256SUMS.json` of every released mod build, so later releases can recognise old installs. |

## Commands

```powershell
cd app; npm install; npm test     # must pass before any commit
npm start                         # run from source
python -m py_compile builder\*.py automation\core\*.py automation\tasks\*.py
```

## Rules

- Never commit game files (`*.pak`, `*.utoc`, `*.ucas`, `*.luac`), pak keys, logs, UIDs or screenshots with personal data.
- The Bureau must never read or write the game's memory, hook it, or touch its network traffic. The bot only reads the
  screen and sends ordinary input.
- Mods are only installed or removed while the game is closed; live mods switch through `<game>\SilverPalace\Saved\Bureau\<id>.off`.
- Never delete a file in the game folder unless its SHA-256 matches a build of this project (current or `previous/`).
- User-facing text goes through `t()` with a Chinese entry in `app/src/renderer/js/i18n.js`; use the game's own Chinese terms.
- Keep `README.md` and `README.zh-CN.md` in step.
