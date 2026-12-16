"""Where the builders find the game and the tools. Everything comes from environment variables;
see docs/building.md.

  SP_GAME_DIR  the "Silver Palace" folder (found through the launcher's uninstall entry if unset)
  SP_KEYS      a JSON file with the game's pak keys: {"mainKey": "0x...", "dynamicKeys": [{"guid": "...", "key": "0x..."}]}
  SP_TOOLS     a folder holding repak.exe (script mods) and retoc.exe (UI mods)
  UNREAL_PAK   UnrealPak.exe from an Unreal Engine 5 install, used to test each pak (skipped if unset)
  SP_OODLE     oo2core_9_win64.dll (default: next to UnrealPak in the engine's AutomationTool folder)
  SP_WORK      UI mods only: a folder with tocs/ and containers/ (decrypted .utoc/.ucas copies)
"""

import os
import winreg
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "build" / "mods"


def _game_dir():
    if os.environ.get("SP_GAME_DIR"):
        return Path(os.environ["SP_GAME_DIR"])
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in ("SOFTWARE\\WOW6432Node", "SOFTWARE"):
            try:
                key = f"{view}\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\SilverPalaceLauncherGlobal"
                with winreg.OpenKey(hive, key) as k:
                    return Path(winreg.QueryValueEx(k, "InstallLocation")[0]) / "Silver Palace"
            except OSError:
                pass
    raise SystemExit("Silver Palace not found: set SP_GAME_DIR to its 'Silver Palace' folder.")


def _path(name, default=None):
    value = os.environ.get(name)
    return Path(value) if value else default


GAME = _game_dir() / "SilverPalace"
KEYS = _path("SP_KEYS")
UNREAL_PAK = _path("UNREAL_PAK", Path("UnrealPak.exe-not-set"))
OODLE = _path("SP_OODLE", UNREAL_PAK.parents[1] / "DotNET/AutomationTool/oo2core_9_win64.dll")
WORK = _path("SP_WORK", REPO / "build" / "work")


def tool(name):
    """repak.exe or retoc.exe from SP_TOOLS."""
    folder = _path("SP_TOOLS")
    found = folder and next(folder.rglob(name), None)
    if not found:
        raise SystemExit(f"{name} not found: set SP_TOOLS to the folder that holds it.")
    return found
