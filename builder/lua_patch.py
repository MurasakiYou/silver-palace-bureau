"""Swap single functions inside Silver Palace's compiled Lua 5.4 scripts and pack the result as a pak mod.

Every byte outside the replaced function stays the game's own. Needs lupa (pip install lupa).
"""

import hashlib, json, subprocess, tempfile
from pathlib import Path
from lupa import lua54
from builder.config import GAME, OUT, UNREAL_PAK, tool
from builder.ui_pak import Pak

BASE = GAME / "Content/Paks/pakchunk0_ScriptRelease-WindowsClient.pak"
SCRIPTS = "SilverPalace/Content/ScriptBytecode/PC/"


def off_check(mod):
    """Lua expression: is this mod switched off right now? The Bureau creates and deletes
    <game>/SilverPalace/Saved/Bureau/<mod>.off; the path is built the way the game's own PathUtil does it.
    Any error counts as "on", so the check can never break the game function it sits in."""
    return ('(select(2, pcall(function() return UE.UBlueprintPathsLibrary.FileExists(_SP.PathUtil.CombinePathByType('
            f'"Bureau/{mod}.off", _SP.PathUtil.DirectoryType.Saved)) end)) == true)')


def varint(b, p):
    """Lua 5.4 dump size: big-endian 7-bit groups, the last one flagged."""
    n = 0
    while True:
        c = b[p]
        p += 1
        n = n << 7 | c & 127
        if c & 128:
            return n, p


def text(b, p):
    n, p = varint(b, p)
    return p + max(n - 1, 0)


def proto(b, p):
    """Return (end, code/constants/upvalues bytes, [(start, end) of nested functions])."""
    p = text(b, p)
    _, p = varint(b, p)
    _, p = varint(b, p)
    body = p
    n, p = varint(b, p + 3)
    p += 4 * n
    n, p = varint(b, p)
    for _ in range(n):
        kind, p = b[p], p + 1
        if kind in (0x04, 0x14):
            p = text(b, p)
        elif kind in (0x03, 0x13):
            p += 8
        elif kind not in (0x00, 0x01, 0x11):
            raise ValueError(f"Unknown constant type {kind:#x}")
    n, p = varint(b, p)
    p += 3 * n
    core = b[body:p]
    n, p = varint(b, p)
    nested = []
    for _ in range(n):
        start = p
        p = proto(b, p)[0]
        nested.append((start, p))
    n, p = varint(b, p)
    p += n
    n, p = varint(b, p)
    for _ in range(2 * n):
        _, p = varint(b, p)
    n, p = varint(b, p)
    for _ in range(n):
        p = text(b, p)
        _, p = varint(b, p)
        _, p = varint(b, p)
    n, p = varint(b, p)
    for _ in range(n):
        p = text(b, p)
    return p, core, nested


def replace_function(original, old, new):
    """Replace the one function whose compiled code equals the last function in `old` with the one in `new`.

    Both are Lua sources that declare the script's top-level locals in order, then the function.
    """
    dump = lua54.LuaRuntime(encoding=None).eval(
        b"function(s) return string.dump(assert(load(s, '=SilverMod', 't'))) end"
    )

    def function(source):
        b = dump(source.encode())
        assert b[:31] == original[:31], "Lua bytecode format differs"
        start, end = proto(b, 32)[2][-1]
        return b[start:end]

    end, _, nested = proto(original, 32)  # 31-byte header + upvalue count
    assert end == len(original)
    want = proto(function(old), 0)[1]
    (start, stop), = [(s, e) for s, e in nested if proto(original, s)[1] == want]
    return original[:start] + function(new) + original[stop:]


def build(name, folder, script, patch, check, version=""):
    """Patch `script` with patch(bytes), test it with check(bytes), and write build/mods/<folder>/build."""
    path = SCRIPTS + script + ".luac"
    owners = [p for p in GAME.rglob("*Script*.pak") if any(f.endswith(path) for f in Pak(p).files)]
    if owners != [BASE]:
        raise ValueError(f"The script is now patched by the game too: {owners}")
    original = Pak(BASE).read("../../../" + path)
    patched = patch(original)
    check(patched)

    stem = f"pakchunk0-{name}-WindowsClient_99_P"
    parent = OUT / folder
    parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=parent))
    raw, out = tmp / "raw", tmp / "build"
    out.mkdir()
    (raw / path).parent.mkdir(parents=True)
    (raw / path).write_bytes(patched)
    pak = out / (stem + ".pak")
    repak = tool("repak.exe")
    subprocess.run([repak, "pack", "--version", "V11", raw, pak], check=True)
    if UNREAL_PAK.is_file():
        subprocess.run([UNREAL_PAK, pak, "-Test"], check=True)
    if list(Pak(pak).files) != ["../../../" + path] or Pak(pak).read("../../../" + path) != patched:
        raise ValueError("PAK read-back mismatch")
    files = {pak.name: dict(size=pak.stat().st_size, sha256=hashlib.sha256(pak.read_bytes()).hexdigest())}
    (out / "SHA256SUMS.json").write_text(json.dumps(dict(stem=stem, version=version, files=files), indent=2))
    target = parent / "build"
    if target.exists():
        target.rename(tmp / "previous")
    out.rename(target)
    print(f"{len(original)} -> {len(patched)} bytes; {target}")
