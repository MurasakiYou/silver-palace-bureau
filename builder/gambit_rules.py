"""Copy Scarlet Gambit's rule scripts and tables from the installed game to assets/gambit, for automation/tasks/gambit.py.

  python -m builder.gambit_rules
"""

import json, re, shutil
from builder.config import GAME, REPO
from builder.gift_guide import fields, load, varint
from builder.ui_pak import Pak

OUT = REPO / "assets/gambit"
SCRIPT = re.compile(r"(lc_B_\w+|(SL|SM|SMC)_Common_Balatro|SM_Balatro_ClientProto|DataEnumTypeConfig|ProtoCommMacroEnum)\.luac")
TABLE = re.compile(r"[cp]_balatro\w+\.data")
SHOP = ("p_balatrojokerstable", "p_balatroplanetstable", "p_balatrotarotstable")


def newest():
    """File name -> its bytes, from the pak with the highest patch number."""
    paks = [p for p in GAME.rglob("*.pak") if re.search("ScriptRelease|Table", p.name)]
    paks.sort(key=lambda p: int((re.search(r"_(\d+)_P\.pak", p.name) or [0, -1])[1]))
    found = {}
    for pak in map(Pak, paks):
        for f in pak.files:
            name = f.rsplit("/", 1)[1]
            if SCRIPT.fullmatch(name) or TABLE.fullmatch(name):
                found[name] = pak, f
    return {name: pak.read(f) for name, (pak, f) in found.items()}


def decode(data):
    """Rows of a .data file: its own proto2 schema as text (field 1), then the rows (field 2)."""
    schema, body = (v for _, v in list(fields(data))[:2])
    message = re.search(r"message\s+\w+\s*\{(.*?)\n?\}", schema.decode(), re.S)[1]
    columns = {int(n): (rule == "repeated", kind, name) for rule, kind, name, n in
               re.findall(r"(optional|repeated|required)\s+(\w+)\s+(\w+)\s*=\s*(\d+)", message)}
    out = []
    for _, row in fields(body):
        d = {}
        for n, v in fields(row):
            repeated, kind, name = columns[n]
            if kind == "bytes":
                v = v.decode("utf8", "replace")
            elif isinstance(v, bytes):  # packed numbers
                p = 0
                while p < len(v):
                    x, p = varint(v, p)
                    d.setdefault(name, []).append(x)
                continue
            elif kind == "int32" and v >= 1 << 63:
                v -= 1 << 64
            elif kind == "bool":
                v = bool(v)
            if repeated:
                d.setdefault(name, []).append(v)
            else:
                d[name] = v
        out.append(d)
    return out


if __name__ == "__main__":
    files = newest()
    tables = {n.removesuffix(".data"): decode(b) for n, b in files.items() if n.endswith(".data")}
    loaded = load(["c_en", "c_zh"])
    text = {dict(r)[1]: dict(r).get(2, b"").decode() for r in loaded["c_en"]}
    text_zh = {dict(r)[1]: dict(r).get(2, b"").decode() for r in loaded["c_zh"]}
    names = {row["CardName"]: text[row["CardName"]] for t in SHOP for row in tables[t]}
    names_zh = {row["CardName"]: text_zh[row["CardName"]] for t in SHOP for row in tables[t] if row["CardName"] in text_zh}
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    for n, b in files.items():
        if n.endswith(".luac"):
            (OUT / n).write_bytes(b)
    (OUT / "rules.json").write_text(
        json.dumps({"tables": tables, "names": names, "names_zh": names_zh}, ensure_ascii=False), encoding="utf8"
    )
    # The player must still win the first level with these rules, against the game's own scoring.
    from automation.gambit.sim import play
    result = play((101, 1000, None, False, {}))
    assert result["win"], result
    print(f"{len(files)} files, {len(names)} shop items ({len(names_zh)} zh) -> {OUT}; level 101 won in {result['sec']:.0f} s")
