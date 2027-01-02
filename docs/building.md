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
They need the game's pak encryption keys, which this repository does not contain.

```powershell
.venv\Scripts\pip install lupa cityhash numpy
$env:SP_KEYS = "C:\path\to\credentials.json"  # see builder/config.py for the JSON format
$env:SP_TOOLS = "C:\path\to\tools"            # holds repak.exe (and retoc.exe for the UI mods)
$env:UNREAL_PAK = "C:\UE_5.x\Engine\Binaries\Win64\UnrealPak.exe"   # optional: tests each pak
# $env:SP_GAME_DIR = "C:\path\to\Silver Palace"  # only if the launcher's registry entry is missing

.venv\Scripts\python -m builder.hilbert_nav        # optional Hotel room guidance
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

## Daily rewards, upgrades and the character guide

The helper uses the existing OCR models and combat HUD assets. The release script includes the price list in `app/src/main/curio.json` and the app ships `app/src/renderer/js/kits.js`. No additional game files are needed. Run `helper.exe <command> --self-test` with `training`, `craft`, `curio`, `rewards` or `property`. Set `SP_REWARDS` to a directory of labeled replay images for the optional full visit test.

## A release

```powershell
pwsh -File scripts\release.ps1
```

1. Builds `helper.exe` with PyInstaller (`helper.exe coffee|combat|gambit|hilbert …`). It bundles the RapidOCR models and
   `assets\`, which is not in git because it is cut from the game: `assets\combat\rmb.png`, `shift.png` (the Parry / Dodge
   prompt icons), `xbox_lt.png`, `xbox_a.png`, `ps_lt.png`, `ps_a.png`, `xbox_lb.png`, `ps_lb.png` (the same prompts on a gamepad), `hud_casual.png`
   (the Casual Mode badge), `hud_lockon.png`, `hud_dodge.png`, `hud_parry.png` (the combat key hints), optional
   `bg01.png` / `bg02.png`. `python -m automation.tasks.combat --self-test` and
   `python -m automation.tasks.hilbert --self-test` check them. `assets\gambit` comes from `python -m builder.gambit_rules`
   (below).
2. Copies every `build\mods\…\build` into `build\resources\mods`, adds the manifests of earlier releases
   (`release-manifests\`) so the Bureau recognises, updates and removes files older versions installed, and records the
   game version the mods were built for (`release.json`).
3. Packages the Windows installer with electron-builder and writes `SHA256SUMS.txt`.

Commit `release-manifests\<version>` with the release. After a game update: rebuild the mods, bump `app/package.json`'s
version, run the script, and publish the files in `build\dist`.

The game's exe also changes with most updates, and then Play with mods shows a warning until the app knows the new exe.
In `app/src/main/mod-session.js` set `SEED_TRUSTED_EXE_SHA256` (mainland China: `CN_EXE_SHA256`) to the new exe's SHA-256, and once Aurora has published an
Everlight for that game version, set `EVERLIGHT.commit` and the five `EVERLIGHT.files` hashes to that commit's `Bin/sp` files.
Check it with one real modded session (the mods show in game, the game folder is stock after it closes) before releasing.

## Scarlet Gambit

The player thinks with the game's own compiled rule scripts and tables, run in a private Lua state. They are not in git.

```powershell
.venv\Scripts\python -m builder.gambit_rules                              # copies them from the installed game to assets\gambit
.venv\Scripts\python -m automation.gambit.sim --levels 104 108 --runs 40   # win rate on simulated runs
.venv\Scripts\python -m automation.tasks.gambit --self-test                # screen reading, needs captures in SP_FRAMES\gambit\real
```

Run `builder.gambit_rules` again after a game update. It refuses rules the player can't win level 101 with.

## Optional Simplified Chinese combat hints

Use a native-resolution combat frame of the game client with clear white key hints on the right.
Keep the frame and crops out of git. The bottom-center defense prompt is a separate detector.

1. For a client of width `w` and height `h` in physical pixels, use `hud_rect_local(w, h)` from
   `automation.tasks.combat` to get `(x, y, width, height)`. At 5120×1440 this is `(4774, 576, 317, 360)`.
   Crop that region, convert to grayscale, then resize both axes by `1080 / h` using OpenCV
   `INTER_AREA` when shrinking or `INTER_LINEAR` when enlarging. Skip Windows display scaling.
2. Crop each label tightly from the normalized region, keeping its one-pixel dark outline and excluding
   key icons. Save grayscale PNGs under `assets/combat/` as 锁定 → `hud_lockon_zh.png`,
   闪避 → `hud_dodge_zh.png`, 化解 → `hud_parry_zh.png`. The matcher skips missing labels.
   `scripts/release.ps1` bundles the whole assets directory, so include these files before building.
3. Run `python -m unittest automation.tests.test_combat_hud` for synthetic 16:9 and 32:9 checks.
   For real-frame checks, point `SP_FRAMES` at a directory with combat JPGs under `combat/real_frames/`
   (include badge-free fights) and idle samples under `hilbert/real/` including `door_*.jpg` and `store.png`.
   Run `python -m automation.tasks.combat --self-test --assets-dir assets/combat` with the complete
   asset set. Check for a combat HUD PASS. A SKIP leaves real-frame detection unverified.

## Screenshots

`cd app && npx electron ../scripts/screenshots.js` renders the README screenshots offscreen into `docs/images`.
