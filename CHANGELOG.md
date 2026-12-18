# Changelog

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
