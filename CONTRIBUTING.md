# Contributing

Thanks for helping! Bug reports, translations, new mod ideas and pull requests are all welcome. 欢迎用中文提交 issue 和 PR。

## Reporting a bug

Use the [bug report form](https://github.com/MurasakiYou/silver-palace-bureau/issues/new?template=bug_report.yml).
Attach `bureau.log` from **Settings → About → Open log folder**. Never post your UID, account name, or screenshots
showing them.

## Pull requests

1. Fork, branch from `main`, keep the change focused.
2. `cd app && npm install && npm test` must pass. Add a test for new logic in `app/test/`.
3. Python: `python -m py_compile` on the files you touched.
4. User-facing text: add the Chinese string to `app/src/renderer/js/i18n.js` (use the game's own Chinese terms) and keep
   `README.md` / `README.zh-CN.md` in step.
5. Do not commit game files (`.pak`, `.utoc`, `.ucas`, `.luac`), keys or logs.

## Ground rules for mods and automation

- Nothing that reads or writes the game's memory, hooks the game, or changes its network traffic.
- Nothing that unlocks paid content or gives an advantage over other players.
- Automation reads the screen and sends ordinary input at a human pace.

## New script mods

`builder/lua_patch.py` replaces one function in a compiled Lua script. A builder holds the decompiled original function,
the new one, and a `check()` that runs the patched script in Lua 5.4 against stand-ins and asserts the behaviour. See
`builder/safe_code.py` for a small example, and [docs/building.md](docs/building.md).
