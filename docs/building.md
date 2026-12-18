# Building Silver Palace Bureau

Three parts, each buildable on its own:

| Part | Folder | Language | Needs the game? |
|---|---|---|---|
| The Bureau app (UI, mod manager, MCP server) | `app/` | Node.js / Electron | No (tests use fake folders) |
| Coffeehouse bot | `automation/` | Python 3.11+ | Only to play |
| Mod builders | `builder/` | Python 3.11+ | Yes, plus the game's pak keys |

## The app

```powershell
cd app
npm install
npm test          # mod choice and session deploy/cleanup logic, the daily bot schedule and the MCP server, on fake folders
npm start         # runs the Bureau from source (mods come from build\resources, see below)
```

## The Coffeehouse bot

```powershell
python -m venv .venv
.venv\Scripts\pip install opencv-python-headless numpy
.venv\Scripts\python -m automation.tasks.coffee --help
```

Run it elevated (the game runs as administrator). `--dry-run` logs actions instead of sending input.
How it plays: [coffeehouse-notes.md](coffeehouse-notes.md).

## The mods

The builders read the installed game, patch one thing and write `build\mods\<mod>\build` with a `SHA256SUMS.json`.
They need the game's AES pak keys, which this repository does not contain.

```powershell
.venv\Scripts\pip install lupa cityhash numpy
$env:SP_KEYS = "C:\path\to\keys.json"         # {"mainKey": "0x…", "dynamicKeys": [{"guid": "…", "key": "0x…"}]}
$env:SP_TOOLS = "C:\path\to\tools"            # holds repak.exe (and retoc.exe for the UI mods)
$env:UNREAL_PAK = "C:\UE_5.x\Engine\Binaries\Win64\UnrealPak.exe"   # optional: tests each pak
# $env:SP_GAME_DIR = "D:\SilverPalaceLauncherGlobal\Silver Palace"  # only if the launcher's registry entry is missing

.venv\Scripts\python -m builder.chest_markers      # exploration markers
.venv\Scripts\python -m builder.core_marker        # puzzle item markers + Collective Nightmare chests
.venv\Scripts\python -m builder.safe_code          # safe passcodes
.venv\Scripts\python -m builder.solid_characters   # solid characters
.venv\Scripts\python -m builder.gift_guide         # regenerates app/src/renderer/js/gifts.js
```

Each script mod builder first runs the patched script in Lua 5.4 against stand-ins for the game's objects and refuses to
build if the result is wrong, or if a game update now ships its own copy of that script.

The UI mods (`native_subtitles`, `hide_uid`, `camera_unlock`) also need `SP_WORK`: a folder with `tocs\` and `containers\`
holding decrypted copies of the game's `.utoc`/`.ucas` files. Munin's hair ships as a prebuilt mesh; its builder is not
public yet.

| Variable | Meaning |
|---|---|
| `SP_GAME_DIR` | The `Silver Palace` folder (default: from the launcher's uninstall entry) |
| `SP_KEYS` | JSON file with the pak keys |
| `SP_TOOLS` | Folder containing `repak.exe` / `retoc.exe` |
| `UNREAL_PAK` | `UnrealPak.exe`, used for `-Test` (skipped when unset) |
| `SP_OODLE` | `oo2core_9_win64.dll` (default: from the engine next to `UNREAL_PAK`) |
| `SP_WORK` | UI mods only: decrypted `tocs\` and `containers\` |

## A release

```powershell
pwsh -File scripts\release.ps1
```

1. Builds `helper.exe` with PyInstaller (`helper.exe coffee|combat|hilbert|lockbox …`). It bundles the RapidOCR models and
   `assets\`, which is not in git because it is cut from the game: `assets\combat\rmb.png`, `shift.png` (the Parry / Dodge
   prompt icons), `xbox_lt.png`, `xbox_a.png`, `ps_lt.png`, `ps_a.png` (the same prompts on a gamepad), `hud_casual.png`
   (the Casual Mode badge), `hud_lockon.png`, `hud_dodge.png`, `hud_parry.png` (the combat key hints), optional
   `bg01.png` / `bg02.png`, and
   `assets\lockbox.npz` (minimap features near every lockbox, with their positions and codes, built from the city map tiles
   and the `c_safetable` / `c_tasktaskuitable_poi` tables). `python -m automation.tasks.combat --self-test`,
   `python -m automation.tasks.hilbert --self-test` and `python -m unittest automation.tests.test_lockbox` check them.
2. Copies every `build\mods\…\build` into `build\resources\mods`, adds the manifests of earlier releases
   (`release-manifests\`) so the Bureau recognises, updates and removes files older versions installed, and records the
   game version the mods were built for (`release.json`).
3. Packages the installer and the portable zip with electron-builder, and `SHA256SUMS.txt`.

Commit `release-manifests\<version>` with the release. After a game update: rebuild the mods, bump `app/package.json`'s
version, run the script, and publish the files in `build\dist`.

The game's exe also changes with most updates, and then Play with mods refuses to start until the app knows the new exe.
In `app/src/main/mod-session.js` set `SEED_TRUSTED_EXE_SHA256` to the new exe's SHA-256, and once Aurora has published an
Everlight for that game version, set `EVERLIGHT.commit` and the five `EVERLIGHT.files` hashes to that commit's `Bin/sp` files.
Check it with one real modded session (the mods show in game, the game folder is stock after it closes) before releasing.

## Screenshots

`cd app && npx electron ../scripts/screenshots.js` renders the README screenshots offscreen into `docs/images`.
