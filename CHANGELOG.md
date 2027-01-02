# Changelog

## 1.7.0 · 2027-01-01

- Coffeehouse can travel, serve drinks and collect rewards in the background. Daily rewards, Property, Training, Craft and Curio can also run behind another window. Keep the game open and unminimized.
- Hilbert’s Hotel can navigate in the background with the optional Hilbert navigation mod. Standard Launch keeps visual steering. The runner waits for focus when it needs the camera, distinguishes chest prompts from pause menus and rereads unclear Claim buttons.
- Combat Assist recognizes Xbox LB and PlayStation shoulder prompts and refreshes a stalled attack after controller input.
- Pin up to four characters in the Compendium and switch between their rotations at the selected skill level.
- Hot patch restarts keep the mod session active. Launch and marker errors include the reason for the failure.

## 1.6.2 · 2026-12-31

- **Combat Assist & automations (#15)** — Combat Assist now suspends automatically during Coffeehouse (including scheduled daily runs), Scarlet Gambit, Hilbert's Hotel and non-combat routines. It resumes afterward unless you turned it off manually. Thanks to @FuzionMuzion.
- **Exploration checklist (#17)** — Exploration markers v18 separates postboxes from chests and shows district counts for paintings, records and mapped Compendium unlocks in the Compendium. Thanks to @hfjohn123.
- **Live language switching (#18)** — Switching between English and 简体中文 in Settings now takes effect immediately, keeping your routine, target or offer, quantity, character and skill level. Thanks to @hfjohn123.

## 1.6.1 · 2026-12-30

- Training, Craft, Curio purchases, Daily rewards and City Property Assistance now stop when they detect the battle pause menu and ask you to leave the battle first.
- The latest routine result now shows which routine ran and when it finished, even after you reopen Bureau.
- All Mods and Combat Assist are out of Beta. Daily rewards, City Property Assistance, Training, Craft and Curio purchases are marked Beta.

## 1.6.0 · 2026-12-29

- Added Daily rewards and a separate City Property Assistance run with Quick Assist.
- Added Training, Craft and Curio purchases for selected panels in the English game at 16:9. Check costs before starting. F10 stops the helper.
- Added a bilingual character guide with 20 kits and skill values for levels 1–20.
- Improved Hilbert's Hotel door tracking, shop purchases, event prompts and checkout. Optional mid-run Vitality rewards no longer interrupt door selection.

## 1.5.6 · 2026-12-25

- **Scarlet Gambit stability** skips locked decks, verifies Wax Seal purchases and slots, and skips seals that won’t open. Targeted OCR recovers dimmed Play buttons. The bot now recognizes narrow J cards, resyncs glass cards, retries missed selections, identifies shop editions from unambiguous prices, and handles interrupted travel and active races cleanly.
- **Scarlet Gambit** always skips repeat-reward Free Time prompts. The Spend Free Time option has been removed. Coffeehouse handles Free Time spending. First-clear rewards are unaffected.
- **Coffeehouse** ignores mouse jitter and resumes 0.35 seconds after you stop moving or release the mouse.
- **Combat Assist** checks the combat HUD when the cursor returns after switching apps. **Chest markers** filter basement chests on the surface while keeping multi-level sewer markers visible.

## 1.5.5 · 2026-12-23

- **Scarlet Gambit** now recognizes Difficulty VIII in Simplified Chinese when the card reader duplicates part of the numeral.
- **Scarlet Gambit** preserves capitalization in status messages so multi-sentence notices display in Chinese.

## 1.5.4 · 2026-12-23

- **Update & restart** replaces the blank console window with a dark progress dialog showing localized stages (Closing, Installing, Restarting) and elapsed time. A clear error dialog appears if installation fails.
- **Update download** shows the live percentage and megabytes transferred out of the total in English and Simplified Chinese.

## 1.5.3 · 2026-12-23

- **Scarlet Gambit, Coffeehouse and Hilbert's Hotel** bring the game forward and start checking the screen as soon as you press Start. There is no startup countdown.
- **Scarlet Gambit** reports startup progress, stops with guidance during combat and tries to walk up to a nearby table before travelling. If deck or difficulty selection stalls, the helper saves a screenshot and logs what it could not read.

## 1.5.2 · 2026-12-23

- **Scarlet Gambit** brings the game forward on Start and reports startup problems clearly. Simplified Chinese support for 红藤秘弈 covers menus, travel, shop cards, editions, Fate, difficulties and results.
- **Hilbert's Hotel** supports Simplified Chinese in 16:9. You can resume a stopped stay with counters intact or start a new stay. Navigation diagnostics are optional. Thanks to @VailElla (#8).

## 1.5.1 · 2026-12-23

- **Coffeehouse** brings the game forward as soon as you press Start. Move the mouse to pause. Play resumes after 2 seconds without mouse movement while the game is in front.
- The bot explains pauses and startup problems in English and Simplified Chinese.

## 1.5.0 · 2026-12-22

- **Scarlet Gambit level clearer (beta)**: plays every level you haven't cleared, deck by deck, and tries again after a
  loss. F10 stops it and a stopped level goes on where it was. Spending Free Time on the repeat rewards is off by default.
  Needs the game text in English and a 16:9 window.
- **Exploration markers**: no more marker on a chest the game never spawns, and unopened chests stay marked up close.
- **Coffeehouse bot** reads a Free Time balance above 300.

## 1.4.4 · 2026-12-22

- **Mainland China client (experimental)**: the Bureau finds the CN launcher and game (1.0.0.36) and uses the same Play
  button. Only Solid characters and Exploration markers are confirmed there so far. Thanks to VailElla.
- **Combat Assist** recognizes the Simplified Chinese key hints, so it notices fights sooner. Thanks to hfjohn123.
- **Combat Assist** no longer attacks in town when scenery looks like a Parry icon, and picks its attack up again if the
  key hints briefly disappear mid-fight.
- **Safe passcodes** also show the code for the two Special Response safes (Finance Quarter and UMI).
- **After a game update** the Bureau now warns you instead of blocking mods. Choose Standard Launch or Play with mods anyway.

## 1.4.3 · 2026-12-20

- Added optional support for Aurora Launcher by Daturaxoxo. Choose mods in the Bureau and launch from Aurora. Session cleanup now preserves other loaders.

## 1.4.2 · 2026-12-19

- **Map legend** (Gameplay → Exploration): 18 switches choose which marker kinds show (chests, balloon chests, postboxes,
  paintings, Words on the Street, mini-games, puzzle items, Nightmare loot …). They work live while you play; the
  checklist still counts everything.
- **Exploration markers**: no more markers on empty spots (collected chests, empty book carts and crates); locked chests
  within 100 m show again; balloon chests and exploration events are marked.

## 1.4.1 · 2026-12-19

- Install 1.4.1 manually once. For future releases, click **Update & restart** in either edition. Your settings stay in place.
- Added a moonlit city illustration to the desktop launcher.
- If the official launcher is installed separately, Play now asks where it is and remembers the selection for both launch buttons. Change it under Settings → Game folder → Choose launcher.
- Fixed a blank area below the window when toggling Spend Vitality or other options in a scrolled panel.

## 1.4.0 · 2026-12-19

- Exploration markers now follow the current map layer. The checklist lists sewer finds separately and includes chests without map icons.
- Fixed session cleanup when the Bureau is started from PowerShell 7.
- **Exploration markers** also mark postboxes, paintings, records, some Classical Curations, Fine and Festive Chests, and
  the Words on the Street conversations (until their Compendium entry unlocks). Thanks to @hfjohn123 (#3).
- **Coffeehouse bot**: works with the game in Simplified Chinese (experimental), no longer double-clicks ingredients (`--pace` below 1 makes it play faster), aims for the
  inner froth band, and checks the chest count and Free Time twice before claiming. A window that is not 16:9 now stops
  the bot instead of warning. Chinese UI crops from Gloaming02/silverpalace-auto (MIT). Thanks to @VailElla (#6).

## 1.3.1 · 2026-12-18

- Fixed: in 1.3.0 most of the Bureau window stopped working (settings, Combat Assist and Hilbert's Hotel switches did
  not load) because of a broken lockbox switch.
- **Safe passcodes** is back as an in-game mod (Gameplay → Puzzles, and the tray): a Challenger's Lockbox objective shows
  the safe's code. It loads with Play and switches on and off while you play. The screen-reading lockbox overlay is removed.

## 1.3.0 · 2026-12-18

Tested on Silver Palace 1.0.1.11 (global PC client).

- **Mute in background** (Interface): mutes Silver Palace while another window is in front and unmutes when you come back.
  Uses the same Windows volume control as the Volume Mixer; no game files, no game memory. The game is unmuted again
  when you switch it off, when the game closes and when the Bureau quits (even if it crashes).
- **Combat Assist**: also answers Xbox and PlayStation Parry / Dodge prompts; recognises fights without the Casual Mode
  badge (open-world fights) by the Lock-On / Dodge / Parry hints, also against bright backgrounds; presses Basic Attack
  again after a Parry or Dodge so combos go on; a manual click no longer leaves the attack released.
- **Hilbert's Hotel**: picks reward cards by key and only confirms once the button is lit; walks through doors without
  circling (fixed turn rate, backs off swung-open doors); ignores the bonus door in the last room. New option **Spend
  Vitality for rewards** (off by default): claims the Check-In Incentives in the last room before checking out, never using
  top-up items. Combat Assist no longer restarts while Hilbert's Hotel is still starting.

## 1.2.0 · 2026-12-17

Tested on Silver Palace 1.0.1.11 (global PC client).

- **Mods work again, one session at a time.** Switches now only choose mods. **Play Silver Palace** copies them into
  `Content\Paks\BureauMods` together with **Everlight**, the loader from [Aurora Launcher](https://github.com/Daturaxoxo/Aurora)
  by Daturaxoxo, and opens the official launcher. When the game closes, everything is removed and the game folder is stock
  again; if the Bureau was closed first, a background script cleans up. **Standard Launch** plays without mods.
- Everlight is not shipped with the Bureau: the first Play with mods downloads it from Aurora's GitHub at a pinned commit and
  checks every file's SHA-256. Settings → Mod loader picks the wrapper DLL (`dbghelp.dll`, `winhttp.dll` or `winmm.dll`).
  Everlight patches the game's mod checks in memory while it runs; see the FAQ on risk.
- The game's exe is checked before every modded Play. After a game update, mods wait for a Bureau release with an Everlight
  that supports it.
- **New look**: with the game closed the Bureau is a desktop launcher (movable, in the taskbar, minimise); with the game
  running it is the overlay drawer as before, with a strip showing the running session.
- Mod files that Bureau 1.0/1.1 installed straight into `Content\Paks` are removed automatically (the game unloads them anyway).
- Tray menu: Play, Standard Launch, Restore game folder. Command line: `--launch-modded`, `--launch-vanilla`.
- MCP `set_mod` now chooses mods for the next Play.

## 1.1.0 · 2026-12-17

Tested on Silver Palace 1.0.1.11 (global PC client).

- **Combat Assist** (beta): for Casual Mode. Locks on when a fight starts, holds Basic Attack, answers the slow-motion Parry
  and Dodge prompts and lets go when the fight ends; keeps fighting while you use another window. F9 in game turns it on or
  off. Off until you switch it on; then it starts with the game. Works with any game text language.
- **Hilbert's Hotel auto run** (beta): starts battles, fights, picks the best reward card, spends Hospitality Vouchers in
  shops (Doubled Chips first, then gold, purple, blue), walks to the next door and checks out. F10 stops it. Needs the game
  text in English.
- **Lockbox passcodes** (beta): a screen overlay shows the safe's code beside the minimap near a Challenger's Lockbox. It
  recognises the minimap, so it changes no game files and works on the current game; English or Chinese game text. It
  replaces the safe passcodes mod.
- Game 1.0.1.9 and later unload every mod at startup and log them, so the Bureau no longer turns mods on there and offers to
  switch off any that are installed. The manual-install zip is no longer published.
- The bot is now `helper.exe` (Coffeehouse bot, Combat Assist, Hilbert's Hotel, lockbox overlay in one bundle).

## 1.0.0 · 2026-12-16

First public release, built for Silver Palace 1.0.1.8 (global PC client).

- Mod manager: one-click install and removal, SHA-256 checked; queues changes while the game runs and applies them when
  it closes; live switches for exploration markers, puzzle item markers, safe passcodes and solid characters.
- Finds the game automatically (launcher registry entry or the usual folders), or pick the folder in Settings.
- Mods: exploration markers (incl. every chest in Collective Nightmares), puzzle item markers, safe passcodes, native
  subtitles, hide UID & ping, free camera pitch, solid characters, Munin short ponytail / no front curl.
- Coffeehouse bot with optional daily run; exploration checklist; gift guide in English and Chinese.
- English and Simplified Chinese interface.
- MCP server for AI assistants.
- Update check against GitHub releases; warns when the game is newer than the mods' build.
