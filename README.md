<div align="center">

<img src="app/src/renderer/assets/icon-256.png" width="112" alt="Silver Palace Bureau logo">

# Silver Palace Bureau

**The quality-of-life toolkit for _Silver Palace_ (白银之城) on PC.**<br>
Exploration markers · Combat Assist (auto parry and dodge) · Hilbert's Hotel auto run · Scarlet Gambit auto-play · Coffeehouse auto-play ·
checklist and gift guide · a few mods of its own. Works alongside Aurora Launcher.

[![Latest release](https://img.shields.io/github/v/release/MurasakiYou/silver-palace-bureau?label=download&color=e2c18b)](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/MurasakiYou/silver-palace-bureau/total?color=80ddc3)](https://github.com/MurasakiYou/silver-palace-bureau/releases)
![Windows 10/11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-1f6feb)
[![MCP ready](https://img.shields.io/badge/AI-MCP%20ready-b9a6ff)](docs/mcp.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

**English** · [简体中文](README.zh-CN.md)

<img src="docs/images/launcher-en.png" alt="The Bureau's launcher: Play Silver Palace with six mods for this session only, and the mod switches" width="100%">

</div>

> [!NOTE]
> **Looking for a mod manager for GameBanana mods?** Use [Aurora Launcher](https://github.com/Daturaxoxo/Aurora) by
> Daturaxoxo. The Bureau isn't one: it's a set of tools that runs next to the game however you start it. Already use Aurora?
> Turn on **I use Aurora Launcher** in Settings and the Bureau's own mods load through Aurora too
> ([FAQ](#faq)). Without Aurora, the Bureau's **Play** button loads its mods for one session through Everlight, Aurora's
> loader, and removes them when the game closes.

## Download

[**Download the Windows installer**](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest/download/Silver-Palace-Bureau-Setup.exe)

Close the game and the Bureau, then run the installer. If you used the portable version, open the Bureau from the Start menu afterward. Your settings carry over. For future releases, click **Update & restart**.

Built for the **global PC client**, tested on game version **1.0.1.11**. The **mainland China client (1.0.0.36)** is **experimental**.
Any screen size and window mode; Windows display scaling is handled.

## Features

- **Daily rewards** visits City Property, Agenda and Truthfinder's Warrant from the open world. **City Property Assistance** runs just the property visit, collects Stocks and repeats completed teams with Quick Assist.
- **Training & Craft** work on the panel you open. If a routine detects the battle pause menu, it stops. Leave the battle and restart the routine. Enter the selected character or Motive level change (`1>20`), new Potential Break cap (`50/60`) or Method name. Check the costs before starting. For Craft, select the recipe at quantity 1 and enter its English name and desired quantity.
- **Curio purchases** supports 19 materials. Show the item in Curio Exchange or open its panel at quantity 1, then choose the material and quantity in Bureau. Check the Antique Coin total before starting. The helper checks each quantity and price before confirming once.
- The new helpers require the **English game in 16:9**. Keep the game open and unminimized. These routines can run behind another window. F10 stops the helper. A sent action still needs an in-game result check. Background clicks briefly move the pointer and restore it. Avoid dragging during a click.
- **Background play in 1.7.0** covers Coffeehouse travel, service and rewards without mods. For full background movement in Hilbert’s Hotel, enable **Hilbert navigation** under Exploration before Play with mods. It writes room guidance to the game’s local cache during a stay. Standard Launch uses screen cues and asks you to bring the game forward for camera turns. Combat Assist also recognizes controller shoulder prompts.
- **Compendium → Character kits** covers 20 characters, opening moves, loops and skill values by level. This offline reference works in both Bureau languages. Pin up to four characters to switch rotations at the selected skill level. Rotations are suggestions.

| | Feature | What it does |
|---|---|---|
| ▶️ | **Play with mods** | Pick your mods, press **Play Silver Palace**. The Bureau copies them and Everlight into the game folder, opens the official launcher, and cleans up after the game closes (even if the Bureau was closed first). Nothing stays in the game folder between sessions. |
| 🧭 | **Exploration markers** | Marks the 5 nearest finds within 100 m, or the nearest on the current map layer if none are nearby. Markers show through walls. Includes chests, Lost Packages, postboxes, paintings, records, some Classical Curations, Words on the Street, mini-games and undiscovered Cognito Pins. NPC markers appear once their locations load. Conversations may have prerequisites. In **Collective Nightmares** (no minimap there) it marks every chest left (with Puzzle item markers on too). |
| 🔌 | **Puzzle item markers** | While a puzzle runs, marks every item it sends you to find: **Electrified Cores** (Grid Shutdown, Mislocked Electric Gate), **Streetscape Recreation** objects, **Ruins Restoration** shards and **Spinotrode Voltacells**. Each marker goes once its item is in place. |
| ⚔️ | **Combat Assist** | For Casual Mode. When a fight starts it locks on and holds Basic Attack, answers the slow-motion **Parry** and **Dodge** prompts (keyboard, Xbox or PlayStation), and lets go when the fight ends. Keeps fighting when you switch to another window. **F9** in game turns it on or off. Any game language. |
| 📅 | **Daily rewards & City Property Assistance** <sup>beta</sup> <sup>new</sup> | Collect Stocks and repeat completed Assistance teams. Daily rewards also claims Agenda and Warrant rewards. English game, 16:9. **F10** stops the helper. |
| 🛠️ | **Training, Craft & Curio purchases** <sup>beta</sup> <sup>new</sup> | Open the relevant panel and check costs before starting an upgrade, crafting a recipe or buying materials. English game, 16:9. **F10** stops the helper. |
| 📖 | **Character kits** <sup>new</sup> | Browse opening moves, suggested rotations and skill values by level for 20 characters offline in English or Simplified Chinese. |
| 🏨 | **Hilbert's Hotel auto run** <sup>beta</sup> | Plays a Hilbert's Hotel stay for you: starts battles, fights, picks the best reward card, spends Hospitality Vouchers in shops (best quality first), walks to the next door and checks out. Optional: spend Vitality on the last room's Check-In Incentives. **F10** stops it. Supports English and Simplified Chinese in 16:9, including 2560×1440. |
| 🃏 | **Scarlet Gambit level clearer** <sup>beta</sup> | Plays every Scarlet Gambit level you haven't cleared, deck by deck: picks the hands and discards, buys and sells Informants, uses Wax Seals, and tries again after a loss. Travels to the card table by itself. In my run it cleared 19 levels with 4 losses, about 6-11 minutes each. **F10** stops it, and a stopped level goes on where it was. Supports English and Simplified Chinese in 16:9; keep the game in front. |
| 🔐 | **Safe passcodes** | A Challenger's Lockbox objective shows the safe's 4-digit code right in the objective line. Loads with Play; switches on and off while you play. |
| 💬 | **Native subtitles** | Larger dialogue text (120%) with a stacked gold speaker name on a soft dark backdrop. |
| 🔇 | **Mute in background** | Mutes the game while another window is in front and unmutes it when you come back, through the Windows volume mixer. |
| 🙈 | **Hide UID & ping** | Removes the UID and latency from the bottom-left corner, for streams, videos and screenshots. |
| 🎥 | **Free camera pitch** | Look up and down to 89.9° instead of the 35° up / 60° down limit. |
| 🧍 | **Solid characters** | Characters stop turning see-through when the camera comes close. |
| 💇 | **Munin: short ponytail · no front curl** | Two separate switches for the female lead: the long ponytail becomes short, separate locks, and the drill curl in front of her shoulder goes away. |
| ☕ | **Coffeehouse bot** | From anywhere in the game: travels to the Coffeehouse, plays **Peak Service** and claims the rewards until your Free Time is down to the floor you set. Optional daily run when you are away from the PC. |
| 🗺️ | **Exploration checklist** | Remaining and total Chests, Lost Packages, Postboxes, Paintings and Records by district, with separate sewer counts. Once the Compendium loads, also tracks Classical Curations and Words on the Street entries with known locations. Updates while you play. |
| 🎁 | **Gift guide** | Every character's favourite gifts with the Trust they give and their price at the Curio Exchange, in English and Chinese. |
| 🤖 | **AI-assistant ready** | A built-in [MCP server](docs/mcp.md) lets Claude, ChatGPT, Cursor and other assistants read and switch your mods. |

Combat Assist, Hilbert's Hotel, Scarlet Gambit and the Coffeehouse bot only read the screen and use the keyboard and mouse, like a person
would; they never touch the game's files, memory or network traffic. They ask
for administrator rights once per start, because the game runs as administrator and Windows only lets an equal process send it input.
<sup>beta</sup> = works in my tests, still waiting for wider feedback. [Tell me how it went.](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose)

## Quick start

1. **Download and run** `Silver-Palace-Bureau-Setup.exe`. Windows SmartScreen may warn about an unknown publisher
   (the app is not code-signed): click **More info → Run anyway**.
2. **Open the Bureau.** It finds your game automatically. If it can't, go to **Settings → Game folder → Change folder**
   and pick your `SilverPalaceLauncherGlobal` or `SilverPalaceLauncherCN` folder.
   If the launcher is installed separately, select its official `Launcher.exe` when prompted. You can change it under **Settings → Game folder → Choose launcher**.
3. **Switch on what you like, then press Play Silver Palace** and click Start Game in the official launcher. The first Play
   with mods downloads Everlight from Aurora's GitHub. In game, **Alt+D** opens the drawer over the game (change it in Settings).

That's all. Turn **Settings → Start with Windows** on if you want the shortcut ready whenever you play.

### Resuming Hilbert's Hotel

After **Stop** or **F10**, choose **Resume stay** only if you are still in the same stay. The runner reads the current screen and restores room progress, combat and card counts, purchases, vouchers and whether you finished the current shop. It cannot reload a game save. **New stay** starts with fresh counters. Both use your current settings. Resuming skips further Vitality claims if one was already attempted.

To investigate a navigation problem, switch on **Navigation diagnostics** under **Automation → Hilbert's Hotel**. Use **Open log folder** to find `hilbert.log`. While the runner is observing the game, the extra lines record the state, room, target position and recognition time about every three seconds. This is off by default and stays on until you switch it off. You can toggle it during a run.

For the command line, use `helper.exe hilbert --resume-current` with the same `--log-file` as the stopped run. The runner reads `status.json` next to that log. Creating or removing an empty `watch-now` file in that folder also switches diagnostics on or off.

## How it works

- The mods are ordinary Unreal Engine 5 **pak / IoStore files**. Switches only choose them. **Play** copies them into
  `Content\Paks\BureauMods`, puts Everlight in `Binaries\Win64\Everlight` with a small wrapper DLL (`dbghelp.dll` by
  default) that loads it, and opens the official launcher. **Every file is checked by SHA-256** before and after it is copied.
- **Everlight** is not part of the Bureau. The first Play with mods downloads it from
  [Aurora's GitHub](https://github.com/Daturaxoxo/Aurora) at a pinned commit and refuses it unless every file's SHA-256
  matches. While the game runs, it patches the game's startup pak check so the `BureauMods` folder stays loaded. It is
  under Aurora's own license; credit for the loader and the approach goes to the Aurora team.
- **When the game closes**, the Bureau removes the mods, Everlight and the wrapper DLL (only files that are byte-for-byte
  its own). If the Bureau was closed first, a small background script does it. Before every Play it checks the game's exe;
  if I haven't tested mods on that version, it warns you and lets you choose Standard Launch or mods anyway.
- Live mods read a small flag file in the game's `Saved\Bureau` folder, which is how they switch instantly in a session.
- The **script mods** each replace one function in one of the game's Lua scripts; every other byte of the script stays
  the game's own. Their sources are in [`builder/`](builder/).
- The **Coffeehouse bot** reads the screen and sends ordinary mouse clicks and key presses, like a player would. It does
  not read or write game memory. See [how it plays](docs/coffeehouse-notes.md).
- The Bureau itself never reads or writes the game's memory and never touches its network traffic. Everlight, when you
  play with mods, does change the game's code in memory (only its mod checks). The Bureau sends nothing anywhere except an
  optional "is there a newer release?" check to GitHub and the one-time Everlight download.

## Use it with your AI assistant (MCP)

The Bureau ships a [Model Context Protocol](https://modelcontextprotocol.io) server, so an AI assistant can answer
"which chests are left in Dayfair Way?" or "turn on exploration markers". In the Bureau: **Settings → AI assistants →
Copy MCP config**, paste it into your client (Claude Desktop, Claude Code, Cursor, ChatGPT desktop, VS Code…), restart it.

Tools: `get_status`, `set_mod`, `exploration_left`, `gift_guide`, `coffee_bot`. Details and examples: [docs/mcp.md](docs/mcp.md).
AI models looking for a summary of this project can read [`llms.txt`](llms.txt).

## FAQ

**Using Aurora Launcher?**

In Settings → Mod loader, turn on **I use Aurora Launcher**. Choose mods in the Bureau and start the game from [Aurora Launcher](https://github.com/Daturaxoxo/Aurora) by Daturaxoxo. The Bureau updates its files in `AuroraMods` while the game is closed. Live switches still work in game. Turn the setting off to remove the Bureau’s files.

<details>
<summary><b>Can I get banned for using it?</b></summary>

Using any mod or automation with an online game is against most terms of service, and nobody can promise you will never be
banned. What I can tell you: the mods only change what your own game shows you, and the automation plays from outside the
game. **Playing with mods is the riskiest part**: since 1.0.1.9 it needs Everlight, which patches the game's mod checks in
memory, in a game protected by AntiCheatExpert. It worked in my tests, and I know of no ban reports for pak mods, but that
is no guarantee. If you want to stay careful, use **Standard Launch** and the out-of-game features only. Use it at your own risk.
</details>

<details>
<summary><b>The game was updated and something looks wrong.</b></summary>

When the game's exe changes, the Bureau warns you before it loads mods: they may not load, and the game may detect them.
**Standard Launch** is the careful choice. **Play with mods anyway** is remembered until the exe changes again. Check the [releases](https://github.com/MurasakiYou/silver-palace-bureau/releases); the
Bureau also tells you when one is out. If a mod looks wrong after a game update, switch it off for the next session.
</details>

<details>
<summary><b>"Windows blocked writing to the game folder".</b></summary>

Your game is installed in a protected folder such as `C:\Program Files`. Quit the Bureau, then right-click it and choose
**Run as administrator**. (This also skips the permission prompt when the helpers start.)
</details>

<details>
<summary><b>The Coffeehouse bot doesn't start or gets lost.</b></summary>

- Accept the Windows permission prompt: the game runs as administrator, so the bot has to as well.
- Use **English** or **Simplified Chinese** (experimental) in a **16:9** window or full screen, including 2560×1440. Start in the open world with Fast Travel available. If navigation stalls, open Peak Service manually.
- Turn off overlays that cover the top or the right side of the game (FPS counters and the like).
- Its log and snapshots of screens it did not recognise are in `%APPDATA%\Silver Palace Bureau\coffee`. Attach them to an issue.
</details>

<details>
<summary><b>My antivirus flags helper.exe.</b></summary>

The helpers are a Python program packed with PyInstaller, which some antivirus engines flag by habit. It is built from
[`automation/`](automation/) by [`scripts/release.ps1`](scripts/release.ps1); every release lists SHA-256 checksums.
</details>

<details>
<summary><b>How do I uninstall?</b></summary>

Close the game first (the Bureau restores the game folder when it closes), then uninstall the Bureau from Windows Settings →
Apps. Your settings, logs and the downloaded Everlight are in `%APPDATA%\Silver Palace Bureau`. To clean by hand with the game
closed: delete `Content\Paks\BureauMods`, `Binaries\Win64\Everlight` and the `dbghelp.dll` (or `winhttp.dll` / `winmm.dll`)
the Bureau put next to `SilverPalaceClient-Win64-Shipping.exe` and in the `Silver Palace` folder. Files from Bureau 1.0/1.1
start with `pakchunk0-` and end in `_99_P` in `Content\Paks`; 1.2 removes those by itself.
</details>

<details>
<summary><b>Does it work with the Chinese (mainland) client, the Epic/Steam version, consoles or mobile?</b></summary>

Mainland China is experimental. It uses the same mod switches and Play button, but the mods are built from the global game files. If two copies are present, the Bureau prefers
`Silver Palace\SilverPalaceGames\Silver Palace`. Select the matching official launcher in Settings if needed.
Only Solid characters and Exploration markers have been confirmed on CN 1.0.0.36. If another mod misbehaves, switch it off and tell me in an issue.
Epic and Steam are unverified. Consoles and mobile are unsupported.
</details>

## Reporting problems

[Open an issue](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose) with what you did, what you
expected, and the log from **Settings → About → Open log folder**. Please never post your UID, account name or a full
screenshot with personal details. Ideas and questions are welcome in [Discussions](https://github.com/MurasakiYou/silver-palace-bureau/discussions).

## Build it yourself

The app is Electron (`app/`), the bot is Python (`automation/`), and the mod builders are Python (`builder/`).
See [docs/building.md](docs/building.md). `cd app && npm install && npm test` runs the tests without the game.

## Contributing

Pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Legal

Silver Palace Bureau is a fan-made, unofficial tool. It is not affiliated with, endorsed or sponsored by Silver Studio,
Happy Elements or Elementa. "Silver Palace" and all game content belong to their owners. The source code in this
repository is MIT-licensed. Everlight belongs to the Aurora team and is downloaded from their repository, never shipped
in this one. It contains no game files: the bot's recognition templates are small crops of the
game's interface, and the builders quote only the few script functions they change. Rights holders who want something changed or removed:
please [open an issue](https://github.com/MurasakiYou/silver-palace-bureau/issues) and I will respond promptly.
