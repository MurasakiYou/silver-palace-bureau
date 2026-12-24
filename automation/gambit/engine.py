"""Run Scarlet Gambit's own rule scripts in a private Lua state (no game process involved).

The scripts and tables are copies of the game's files that builder/gambit_rules.py puts in assets/gambit.
"""
import json
import sys
from pathlib import Path

from lupa import lua54

HERE = Path(__file__).parent
DEFAULT_LIVE = Path("build/gambit")
SRC = Path(getattr(sys, "_MEIPASS", HERE.parents[1])) / "assets/gambit"
_schema_defaults = {"p_balatropvefieldtable": {"RewardID": 0, "ShopID": 0}, "c_balatrohandstable": {"GrowthRate": 0}}


def rules():
    return json.loads((SRC / "rules.json").read_text(encoding="utf8"))


def new_state():
    lua = lua54.LuaRuntime(unpack_returned_tuples=True, encoding="utf-8")
    g = lua.globals()
    g.TABLES = lua.table_from({
        name: {row["ID"]: {**_schema_defaults.get(name, {}), **row} for row in rows}
        for name, rows in rules()["tables"].items()}, recursive=True)
    load = lua.eval("function(s, n) return assert(load(s, n, 'b')) end")

    def load_script(name):
        f = SRC / f"{name}.luac"
        # Only UI/JSON helpers the rules never call are missing from the copy.
        return load(f.read_bytes(), "@" + name) if f.exists() else lua.eval("function() return {} end")
    g.LOAD = load_script
    lua.execute((HERE / "shim.lua").read_text(encoding="utf8"), name="@shim")
    return lua
