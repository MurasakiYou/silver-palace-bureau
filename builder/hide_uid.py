"""Build a verified offline UE5.4 patch hiding Silver Palace's bottom-left UID & latency HUD.

Targets `/Game/StartUpDev/UI/UIBP_P/CommonUI/UMG_Common_BottomPlayerInfo` (the single widget that
renders `UID: <id>`, the divider `Img_Line`, and the green/yellow/red signal icon + `<N>ms` latency
text). Lives in base `Content/Paks/pakchunk0-Project-WindowsClient.utoc` (package 8e390fec636b1900)
with zero hot-update overrides in `PersistentDownloadDir/Paks/`.

Run offline (never writes into the game install):
  python -m builder.hide_uid
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess

from builder.config import GAME, OUT, UNREAL_PAK, tool
from builder.native_ui_packages import export_index, package_id
from builder.ui_pak import Pak
from builder.ui_zen import ROOT, chunk, decode, walk

REPO = Path(__file__).resolve().parents[2]
ASSET = "/Game/StartUpDev/UI/UIBP_P/CommonUI/UMG_Common_BottomPlayerInfo"
SOURCE_TOC = "Paks__pakchunk0-Project-WindowsClient.utoc"
STEM = "pakchunk0-HideUID-WindowsClient_99_P"
ORIGINAL_SHA256 = "8850b63b82a19c0036827c55d07af59423a0fa676bd5b4598b205a01fcf782ce"
OUT_ROOT = OUT / "hide-uid"


def patch_widget(data: bytes) -> bytes:
    """Apply fixed-width 4-byte float edits to hide all UID, divider, and latency elements."""
    if hashlib.sha256(data).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("UMG_Common_BottomPlayerInfo changed; aborting patch")
    out = bytearray(data)
    names, exports = decode(data)

    def fields(index: int, expected_name: str) -> dict[str, tuple[int, int]]:
        actual, start, length = exports[index]
        if actual != expected_name:
            raise ValueError(f"Export {index} expected {expected_name}, got {actual}")
        return {k: (x, z) for k, _t, x, z, _f in walk(data, start + 1, start + length, names)}

    def set_f32(offset: int, expected: float, new_value: float, tol: float = 1e-4) -> None:
        (cur,) = struct.unpack_from("<f", data, offset)
        if not math.isclose(cur, expected, rel_tol=0.0, abs_tol=tol):
            raise ValueError(f"Float mismatch at {offset}: got {cur}, expected {expected}")
        struct.pack_into("<f", out, offset, new_value)

    # 1. Move root bottom-left slot completely off-screen (Lua never touches CanvasPanelSlot_1).
    slot = fields(7, "CanvasPanelSlot_1")
    set_f32(slot["LayoutData.Offsets.Left"][0], 74.0, -5000.0)
    set_f32(slot["LayoutData.Offsets.Top"][0], -10.0, 5000.0)

    # 2. Zero alpha on every signal icon, divider line, and text block (belt-and-suspenders).
    for idx, ename, exp_a in [
        (29, "Image_Signal_Green", 0.8),
        (30, "Image_Signal_Red", 0.8),
        (31, "Image_Signal_Yellow", 0.8),
        (32, "Img_Line", 0.172549),
    ]:
        f = fields(idx, ename)
        off, length = f["ColorAndOpacity"]
        if length != 16:
            raise ValueError(f"Unexpected ColorAndOpacity length on {ename}: {length}")
        set_f32(off + 12, exp_a, 0.0)

    for idx, ename, exp_a in [
        (46, "Text_Signal_Green", 0.8),
        (47, "Text_Signal_Red", 0.8),
        (48, "Text_Signal_Yellow", 0.8),
        (49, "Txt_TestTips", 0.4),
        (50, "Txt_UIDContent", 0.8),
        (51, "Txt_UIDDesc", 0.8),
    ]:
        f = fields(idx, ename)
        off, length = f["ColorAndOpacity.SpecifiedColor"]
        if length != 16:
            raise ValueError(f"Unexpected SpecifiedColor length on {ename}: {length}")
        set_f32(off + 12, exp_a, 0.0)

    # Verify our patched buffer still decodes cleanly and every patched value reads back as expected.
    pnames, pexports = decode(bytes(out))
    assert len(pnames) == len(names) and len(pexports) == len(exports)
    slot_props = {k: (x, z) for k, _t, x, z, _f in walk(bytes(out), pexports[7][1] + 1, pexports[7][1] + pexports[7][2], pnames)}
    assert struct.unpack_from("<f", out, slot_props["LayoutData.Offsets.Left"][0])[0] == -5000.0
    assert struct.unpack_from("<f", out, slot_props["LayoutData.Offsets.Top"][0])[0] == 5000.0
    return bytes(out)


def build_container_header(source_hdr: bytes, pkg_key: int, cid: int) -> bytes:
    """Extract single-package ContainerHeader (v4 SoftPackageReferences) preserving its 3 imports."""
    magic, version, _, count = struct.unpack_from("<IIQI", source_hdr)
    if (magic, version) != (0x496F436E, 4):
        raise ValueError(f"Expected UE5.4 store header v4, got magic={magic:#x} v={version}")
    idx = struct.unpack_from(f"<{count}Q", source_hdr, 20).index(pkg_key)
    start = 24 + count * 8 + idx * 16
    n, delta, shaders, _ = struct.unpack_from("<IIII", source_hdr, start)
    if n != 3 or shaders != 0:
        raise ValueError(f"Unexpected dependencies for BottomPlayerInfo: n={n}, shaders={shaders}")
    imports = source_hdr[start + delta : start + delta + 8 * n]
    entry = struct.pack("<IIII", n, 16, 0, 0) + imports
    return struct.pack("<IIQIQI", magic, version, cid, 1, pkg_key, len(entry)) + entry + bytes(24)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> Path:
    retoc = tool("retoc.exe")
    repak = tool("repak.exe")

    key = package_id(ASSET)
    hits = export_index(ROOT / "tocs").get(key, [])
    if hits != [(SOURCE_TOC, 36722, True)]:
        raise ValueError(f"Unexpected UTOC ownership for {ASSET}: {hits}")

    original = chunk(SOURCE_TOC, key)
    patched = patch_widget(original)

    if OUT_ROOT.exists():
        shutil.rmtree(OUT_ROOT)
    raw = OUT_ROOT / "raw"
    (raw / "chunks").mkdir(parents=True)
    out = OUT_ROOT / "build"
    out.mkdir(parents=True)

    cid = package_id(STEM)
    asset_id = struct.pack("<Q3xB", key, 1).hex()
    header_id = struct.pack("<Q3xB", cid, 6).hex()
    (raw / "chunks" / asset_id).write_bytes(patched)
    (raw / "chunks" / header_id).write_bytes(build_container_header(chunk(SOURCE_TOC), key, cid))

    manifest = {
        "chunk_paths": {
            asset_id: "../../../SilverPalace/Content/" + ASSET[6:] + ".uasset",
        },
        "version": "RemovedOnDemandMetaData",
        "mount_point": "../../../",
    }
    (raw / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    toc = out / f"{STEM}.utoc"
    ucas = out / f"{STEM}.ucas"
    pak = out / f"{STEM}.pak"

    def run(*args) -> None:
        subprocess.run([str(a) for a in args], check=True)

    run(retoc, "pack-raw", raw, toc)
    run(retoc, "info", toc)
    run(retoc, "verify", toc)

    check = OUT_ROOT / "check"
    run(retoc, "unpack-raw", toc, check)
    if json.loads((check / "manifest.json").read_bytes()) != manifest:
        raise ValueError("retoc round-trip manifest mismatch")
    for item in (raw / "chunks").iterdir():
        if item.read_bytes() != (check / "chunks" / item.name).read_bytes():
            raise ValueError(f"retoc round-trip chunk mismatch: {item.name}")

    marker_rel = "SilverPalace/Content/Bureau/HideUID.txt"
    marker = OUT_ROOT / "marker" / marker_rel
    marker.parent.mkdir(parents=True)
    marker.write_text("Silver Palace native HideUID patch (UMG_Common_BottomPlayerInfo)\n", encoding="utf-8")
    run(repak, "pack", "--version", "V11", OUT_ROOT / "marker", pak)

    if UNREAL_PAK.is_file():
        run(UNREAL_PAK, "-List", toc)
        run(UNREAL_PAK, pak, "-Test")

    archive = Pak(pak)
    if list(archive.files) != ["../../../" + marker_rel] or archive.read("../../../" + marker_rel) != marker.read_bytes():
        raise ValueError("Companion PAK read-back failed")

    sums = {
        "stem": STEM,
        "asset": ASSET,
        "package_id": f"{key:016x}",
        "files": {
            f.name: {"size": f.stat().st_size, "sha256": sha256_file(f)}
            for f in (pak, toc, ucas)
        },
    }
    (out / "SHA256SUMS.json").write_text(json.dumps(sums, indent=2) + "\n", encoding="utf-8")
    print(f"\nVerified offline build: {out}")
    for name, meta in sums["files"].items():
        print(f"  {name}: {meta['size']} B  sha256={meta['sha256'][:16]}...")
    return out


if __name__ == "__main__":
    build()
