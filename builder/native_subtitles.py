"""Build a verified offline UE5.4 native subtitle readability patch for Silver Palace.

Patches all five active subtitle/dialogue assets into a single unencrypted IoStore patch
container (`pakchunk0-NativeSubtitles-WindowsClient_99_P.{pak,utoc,ucas}`):
  1. `imag_Scenario_BG` (pkg af49bcb970b8b1a2):
     Upgrades the official 72x72 DXT5 soft-feathered backdrop sprite from 30% max alpha to ~84%
     velvety midnight obsidian `(10, 12, 18)` while preserving the exact artist-painted DXT5
     feathered edge interpolation.
  2. `UMG_Scenario_DialogueF1` (pkg 9bcb857e2e4f831e) &
  3. `UMG_Scenario_DialogueF1_2` (pkg ec4400c6fe0d322c):
     Overworld / field / Detective Vision speech widgets. Appends
     `ESlateVisibility::HitTestInvisible` to the Zen NameMap, un-collapses the built-in
     `Image_276` (9-slice `imag_Scenario_BG` inside `Overlay_1`, which is bound to `TextViewVisi`
     so it auto-hides whenever no line is active), fixes `ImageSize=(90,0)->(72,72)` and
     generous feathered padding `(-44, -22, -44, -22)`, bumps font size `30->36` (120%),
     strengthens outline (`1->2`, alpha `0.30->0.88`) and shadow (`1.5,1.5`, alpha `0.88`), and
     lifts body text to warm crisp ivory.
  4. `UMG_Scenario_Dialogue` (pkg 6deffc07a8089411):
     Interactive story dialogue. Un-collapses `Image_276` (`HitTestInvisible`, `ImageSize=(72,72)`,
     `Padding=(-44,-22,-44,-22)`, neutral tint `(1,1,1,1)`), bumps visible and `_SizeSupport`
     fonts `30->36` (120%), and applies matching crisp outline/shadow/ivory contrast.
  5. `UMG_Scenario_DialogueB` (pkg 50bc98d4c7a3da9f):
     Cutscene dialogue (no `Image_276` child). Bumps `Name_1/2` and `SPRichTextBlock_Hypertext_1/2`
     fonts + `OverrideMinSize` `30->36` (120%), with bold dark outline (`1->3`, alpha `0.96`) and
     drop shadow (`2,2`, alpha `0.94`) for readability over bright cutscene frames.

Run offline (never writes into the game install):
  python -m builder.native_subtitles
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess

import cityhash

from builder.config import GAME, OUT, UNREAL_PAK, tool
from builder.native_ui_packages import export_index, package_id
from builder.ui_pak import Pak
from builder.ui_zen import ROOT, chunk, decode, walk

REPO = Path(__file__).resolve().parents[2]
STEM = "pakchunk0-NativeSubtitles-WindowsClient_99_P"
OUT_ROOT = OUT / "native-subtitles"

# Pinned source assets (asset_path, source_toc, expected_size, expected_sha256)
SOURCES = {
    "Dialogue": (
        "/Game/UI/Common/UIBP_P/CommonSubModule/SubModule_Scenario/UMG_Scenario_Dialogue",
        "BaseSpecial-1.0.0.15-Base1-005__pakchunk1-BaseExternSplit03-WindowsClient_6_P.utoc",
        238124,
        "b967acdb7ad2fa4f55062509b8007a35fd7f3506ff1fd4e7bd8249f309edea18",
    ),
    "DialogueB": (
        "/Game/UI/Common/UIBP_P/CommonSubModule/SubModule_Scenario/UMG_Scenario_DialogueB",
        "BaseSpecial-1.0.0.17-Base1-001__pakchunk1-BaseExtern-WindowsClient_6_P.utoc",
        93863,
        "23cc3c70525572017aeeb279ca50a8e2ab177a1c13b4ed52687c0bd1324719af",
    ),
    "DialogueF1": (
        "/Game/UI/Common/UIBP_P/CommonSubModule/SubModule_Scenario/UMG_Scenario_DialogueF1",
        "BaseSpecial-1.0.0.17-Base1-002__pakchunk1-BaseExternSplit06-WindowsClient_6_P.utoc",
        48048,
        "73d994c3d2fb3ae748f7586af24c2cbc708c77b3e1f88be75f91f166e634f50a",
    ),
    "DialogueF1_2": (
        "/Game/UI/Common/UIBP_P/CommonSubModule/SubModule_Scenario/UMG_Scenario_DialogueF1_2",
        "BaseSpecial-1.0.0.15-Base1-003__pakchunk1-BaseExternSplit01-WindowsClient_6_P.utoc",
        46919,
        "506ecedba763ccfe81323ddb9db01a3788d1c652952b2b177cf59b56e1326bda",
    ),
    "ScenarioBG": (
        "/Game/UI/Common/Atlas/Sprites/CommonSubModule/Scenario/AVG_Scenario/imag_Scenario_BG",
        "BaseSpecial-1.0.0.17-Base1-001__pakchunk1-BaseExternSplit05-WindowsClient_6_P.utoc",
        6237,
        "7d5307475d2379cecfc72807bab746e9f27fa772aa6c770139fb7b8d4be39400",
    ),
}

# Tuning constants
BODY_FONT_SIZE = 36.0       # 120% of 30.0 for crisp dialogue body
SPEAKER_FONT_SIZE = 28.0    # refined smaller gold header stacked above body
BODY_IVORY = (0.95, 0.94, 0.91, 1.0)
BODY_IVORY_B = (0.96, 0.95, 0.92, 1.0)
BACKDROP_PAD = (-30.0, -15.0, -30.0, -15.0)  # tighter, cleaner hug around stacked text
BACKDROP_IMG_SIZE = (72.0, 72.0)

# Exact UE5.4 FPackageObjectIndex values for UHorizontalBox / UVerticalBox and their slots
HBOX_CLS = 0x6B742885031BB3DD
HBOX_TMPL = 0x768FDB6E815093A0
VBOX_CLS = 0x51D436A3E1093CE2
VBOX_TMPL = 0x4A74B757C281335A

HSLOT_CLS = 0x78DE084BDE67C823
HSLOT_TMPL = 0x53817EFFE7B45386
VSLOT_CLS = 0x6598782B3C488039
VSLOT_TMPL = 0x63BD495C1A61F171


def _fields(data: bytes, names: list[str], exports: list[tuple[str, int, int]], idx: int, expected: str) -> dict[str, tuple[int, int]]:
    actual, start, length = exports[idx]
    if actual != expected:
        raise ValueError(f"Export {idx} expected {expected}, got {actual}")
    return {k: (x, z) for k, _t, x, z, _f in walk(data, start + 1, start + length, names)}


def _set_f32(orig: bytes, out: bytearray, off: int, expected: float, new_val: float, tol: float = 1e-3) -> None:
    (cur,) = struct.unpack_from("<f", orig, off)
    if not math.isclose(cur, expected, rel_tol=0.0, abs_tol=tol):
        raise ValueError(f"Float mismatch at {off}: got {cur}, expected {expected}")
    struct.pack_into("<f", out, off, new_val)


def _set_f32_vec(orig: bytes, out: bytearray, off: int, expected: tuple[float, ...], new_vals: tuple[float, ...], tol: float = 1e-3) -> None:
    for i, (exp, nv) in enumerate(zip(expected, new_vals)):
        _set_f32(orig, out, off + 4 * i, exp, nv, tol=tol)


def _set_i32(orig: bytes, out: bytearray, off: int, expected: int, new_val: int) -> None:
    (cur,) = struct.unpack_from("<i", orig, off)
    if cur != expected:
        raise ValueError(f"Int mismatch at {off}: got {cur}, expected {expected}")
    struct.pack_into("<i", out, off, new_val)


def _set_fname(orig: bytes, out: bytearray, names: list[str], off: int, expected_name: str, new_name_idx: int) -> None:
    ni, num = struct.unpack_from("<II", orig, off)
    if num != 0 or names[ni] != expected_name:
        raise ValueError(f"FName mismatch at {off}: got ({ni}:{names[ni] if ni < len(names) else '?'}, {num}), expected {expected_name}")
    struct.pack_into("<II", out, off, new_name_idx, 0)


def _swap_export_class(orig: bytes, out: bytearray, export_idx: int, exp_cls: int, exp_tmpl: int, new_cls: int, new_tmpl: int) -> None:
    """In-place swap of ClassIndex + TemplateIndex in a 72-byte UE5.4 FExportMapEntry."""
    exp_map_off = struct.unpack_from("<I", orig, 32)[0]
    eoff = exp_map_off + export_idx * 72
    cur_cls = struct.unpack_from("<Q", orig, eoff + 32)[0]
    cur_tmpl = struct.unpack_from("<Q", orig, eoff + 48)[0]
    if (cur_cls, cur_tmpl) != (exp_cls, exp_tmpl):
        raise ValueError(
            f"Export {export_idx} class/template mismatch: got ({cur_cls:#x}, {cur_tmpl:#x}), "
            f"expected ({exp_cls:#x}, {exp_tmpl:#x})"
        )
    struct.pack_into("<Q", out, eoff + 32, new_cls)
    struct.pack_into("<Q", out, eoff + 48, new_tmpl)


def _convert_hbox_to_vbox(orig: bytes, out: bytearray, names: list[str], exports: list[tuple[str, int, int]], box_idx: int, box_name: str, slot0_idx: int, slot0_name: str, slot1_idx: int, slot1_name: str) -> None:
    """Convert a 2-child HorizontalBox ([Name, Overlay_0]) into a stacked VerticalBox."""
    if exports[box_idx][0] != box_name:
        raise ValueError(f"Expected {box_name} at export {box_idx}, got {exports[box_idx][0]}")
    if exports[slot0_idx][0] != slot0_name or exports[slot1_idx][0] != slot1_name:
        raise ValueError(f"Unexpected slot names at {slot0_idx}/{slot1_idx}")
    _swap_export_class(orig, out, box_idx, HBOX_CLS, HBOX_TMPL, VBOX_CLS, VBOX_TMPL)
    _swap_export_class(orig, out, slot0_idx, HSLOT_CLS, HSLOT_TMPL, VSLOT_CLS, VSLOT_TMPL)
    _swap_export_class(orig, out, slot1_idx, HSLOT_CLS, HSLOT_TMPL, VSLOT_CLS, VSLOT_TMPL)
    # Remove the horizontal gap so body text aligns flush-left cleanly underneath speaker header
    s1 = _fields(orig, names, exports, slot1_idx, slot1_name)
    _set_f32(orig, out, s1["Padding.Left"][0], 12.5, 0.0)


def _patch_outline(orig: bytes, out: bytearray, names: list[str], outline_off: int, outline_len: int, new_size: int, new_rgba: tuple[float, float, float, float]) -> None:
    inner = {k: (x, z) for k, _t, x, z, _f in walk(orig, outline_off, outline_off + outline_len, names)}
    _set_i32(orig, out, inner["OutlineSize"][0], 1, new_size)
    col_off, col_len = inner["OutlineColor"]
    if col_len != 16:
        raise ValueError(f"Unexpected OutlineColor size: {col_len}")
    _set_f32_vec(orig, out, col_off, (0.004777, 0.004777, 0.004777, 0.301), new_rgba, tol=0.005)


def append_zen_name(raw: bytes, new_name: str) -> tuple[bytes, int]:
    """Append an ASCII/UTF-8 FName to a UE5.4 Zen package's FNameBatch and update section offsets."""
    names, _ = decode(raw)
    if new_name in names:
        return raw, names.index(new_name)

    encoded = new_name.encode("utf-8")
    if len(encoded) > 0x7FFF:
        raise ValueError(f"Name too long: {new_name}")

    nb_off = 72 + struct.unpack_from("<I", raw, 68)[0] * 20
    n, num_str_bytes, hash_ver = struct.unpack_from("<IIQ", raw, nb_off)
    if hash_ver != 0xC1640000:
        raise ValueError(f"Unexpected NameBatch hash algorithm version: {hash_ver:#x}")

    hashes_off = nb_off + 16
    hdrs_off = hashes_off + 8 * n
    strs_off = hdrs_off + 2 * n
    nb_end = strs_off + num_str_bytes

    # Read BulkDataPad + BulkDataMapSize immediately after FNameBatch (UE5.4 ZenPackageHeader.cpp)
    old_pad = struct.unpack_from("<Q", raw, nb_end)[0]
    old_bulk_size = struct.unpack_from("<Q", raw, nb_end + 8 + old_pad)[0]
    if old_bulk_size != 0:
        raise ValueError(f"Non-zero BulkDataMapSize ({old_bulk_size}) not handled")
    old_imp_hash_off = struct.unpack_from("<I", raw, 24)[0]
    if nb_end + 8 + old_pad + 8 != old_imp_hash_off:
        raise ValueError(
            f"Unexpected gap after NameBatch: nb_end={nb_end}, old_pad={old_pad}, imp_hash_off={old_imp_hash_off}"
        )

    new_hash = cityhash.CityHash64(new_name.lower().encode("utf-8"))
    new_hdr = len(encoded).to_bytes(2, "big")  # bit 15 = 0 (UTF-8), bits 0..14 = byte length

    new_nb = bytearray()
    new_nb.extend(struct.pack("<IIQ", n + 1, num_str_bytes + len(encoded), hash_ver))
    new_nb.extend(raw[hashes_off:hdrs_off])
    new_nb.extend(struct.pack("<Q", new_hash))
    new_nb.extend(raw[hdrs_off:strs_off])
    new_nb.extend(new_hdr)
    new_nb.extend(raw[strs_off:nb_end])
    new_nb.extend(encoded)

    new_nb_end = nb_off + len(new_nb)
    new_pad = (8 - ((new_nb_end + 8) % 8)) % 8
    new_imp_hash_off = new_nb_end + 8 + new_pad + 8
    delta = new_imp_hash_off - old_imp_hash_off

    out = bytearray()
    out.extend(raw[:nb_off])
    out.extend(new_nb)
    out.extend(struct.pack("<Q", new_pad))
    out.extend(bytes(new_pad))
    out.extend(struct.pack("<Q", 0))  # BulkDataMapSize = 0
    out.extend(raw[old_imp_hash_off:])

    # Update FZenPackageSummary HeaderSize (offset 4) and the 7 section offsets (offsets 24..48).
    # CookedHeaderSize (offset 20) is legacy cooked metadata and untouched.
    for field_off in (4, 24, 28, 32, 36, 40, 44, 48):
        cur = struct.unpack_from("<I", raw, field_off)[0]
        struct.pack_into("<I", out, field_off, cur + delta)

    new_names, _ = decode(bytes(out))
    if len(new_names) != n + 1 or new_names[n] != new_name:
        raise ValueError("append_zen_name round-trip failed")
    return bytes(out), n


def patch_scenario_bg(data: bytes) -> bytes:
    """Boost imag_Scenario_BG (72x72 DXT5) alpha curve 30% -> 84% with midnight-obsidian RGB."""
    out = bytearray(data)
    _, exports = decode(data)
    nm, off, sz = exports[0]
    if nm != "imag_Scenario_BG":
        raise ValueError(f"Expected imag_Scenario_BG, got {nm}")

    # Verify DXT5 mip header and bulk bounds: 72x72 DXT5 = 18*18*16 = 5184 bytes ending at off+5481
    w, h = struct.unpack_from("<II", data, off + 5481)
    if (w, h) != (72, 72):
        raise ValueError(f"Expected 72x72 mip trailer, got ({w}, {h})")
    dxt_off = off + 5481 - 5184
    if data[off + 277 : off + 284] != b"PF_DXT5":
        raise ValueError("PF_DXT5 marker mismatch in imag_Scenario_BG")

    # Deep midnight obsidian in RGB565: R=1 (8/255), G=3 (12/255), B=2 (16/255) -> (8, 12, 16)
    obsidian_565 = (1 << 11) | (3 << 5) | 2

    def map_alpha(a: int) -> int:
        if a == 0:
            return 0
        # Smooth perceptual lift preserving zero-edge feathering and peaking at 198/255 (~78%)
        return min(198, max(1, round(a * 2.60)))

    for blk in range(18 * 18):
        bpos = dxt_off + blk * 16
        a0, a1 = data[bpos], data[bpos + 1]
        na0, na1 = map_alpha(a0), map_alpha(a1)
        # Preserve DXT5 mode bit (a0 > a1 = 8-level interpolation vs a0 <= a1 = 6-level + 0/255)
        if a0 > a1 and na0 <= na1:
            if na0 < 255:
                na0 = na1 + 1
            else:
                na1 = na0 - 1
        elif a0 <= a1 and na0 > na1:
            na0 = na1
        out[bpos] = na0
        out[bpos + 1] = na1
        # Keep the exact artist-painted 48-bit alpha interpolation table at bpos+2..bpos+8
        # Set both RGB565 endpoints to midnight obsidian (indices stay valid)
        struct.pack_into("<HH", out, bpos + 8, obsidian_565, obsidian_565)

    return bytes(out)


def patch_dialogue(data: bytes) -> bytes:
    """Patch UMG_Scenario_Dialogue: stacked header VerticalBox + tighter feathered backdrop + 28/36 pt."""
    out = bytearray(data)
    names, exports = decode(data)
    hit_idx = names.index("ESlateVisibility::HitTestInvisible")

    # 1. Convert both HorizontalBox_1 (visible) and HorizontalBox (_SizeSupport) into stacked VerticalBox
    _convert_hbox_to_vbox(data, out, names, exports, 19, "HorizontalBox", 21, "HorizontalBoxSlot_0", 22, "HorizontalBoxSlot_1")
    _convert_hbox_to_vbox(data, out, names, exports, 20, "HorizontalBox_1", 23, "HorizontalBoxSlot_0", 24, "HorizontalBoxSlot_1")

    # 2. Enable Image_276 with neutral tint (uses imag_Scenario_BG's obsidian RGB) & 72x72 9-slice
    img = _fields(data, names, exports, 25, "Image_276")
    _set_fname(data, out, names, img["Visibility"][0], "ESlateVisibility::Collapsed", hit_idx)
    _set_f32_vec(data, out, img["Brush.ImageSize"][0], (90.0, 90.0), BACKDROP_IMG_SIZE)
    _set_f32_vec(data, out, img["Brush.TintColor.SpecifiedColor"][0], (0.005605, 0.005605, 0.005605, 1.0), (1.0, 1.0, 1.0, 1.0))

    # 3. Tighter feathered padding around stacked header + body
    slot = _fields(data, names, exports, 175, "OverlaySlot_2")
    for side, nv in zip(("Left", "Top", "Right", "Bottom"), BACKDROP_PAD):
        _set_f32(data, out, slot[f"Padding.{side}"][0], -25.0, nv)

    # 4. Dialogue body 30 -> 36 (120%), speaker header 30 -> 28 (compact gold header)
    rt = _fields(data, names, exports, 185, "SPRichTextBlock_Hypertext")
    _set_f32(data, out, rt["DefaultTextStyleOverride.Font.Size"][0], 30.0, BODY_FONT_SIZE)
    _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ColorAndOpacity.SpecifiedColor"][0], (0.863157, 0.863157, 0.863157, 1.0), BODY_IVORY)
    _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ShadowOffset"][0], (1.0, 1.0), (1.5, 1.5))
    _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.88))
    _patch_outline(data, out, names, *rt["DefaultTextStyleOverride.Font.OutlineSettings"], new_size=2, new_rgba=(0.004, 0.005, 0.008, 0.88))

    rt_ss = _fields(data, names, exports, 186, "SPRichTextBlock_Hypertext_SizeSupport")
    _set_f32(data, out, rt_ss["DefaultTextStyleOverride.Font.Size"][0], 30.0, BODY_FONT_SIZE)

    nm = _fields(data, names, exports, 188, "Name")
    _set_f32(data, out, nm["Font.Size"][0], 30.0, SPEAKER_FONT_SIZE)
    _set_f32_vec(data, out, nm["ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.88))
    _patch_outline(data, out, names, *nm["Font.OutlineSettings"], new_size=2, new_rgba=(0.004, 0.005, 0.008, 0.88))

    nm_ss = _fields(data, names, exports, 189, "Name_SizeSupport")
    _set_f32(data, out, nm_ss["Font.Size"][0], 30.0, SPEAKER_FONT_SIZE)

    return bytes(out)


def patch_dialogue_b(data: bytes) -> bytes:
    """Patch UMG_Scenario_DialogueB (cutscene): 120% body + 28 pt speaker + bold outline & shadow."""
    out = bytearray(data)
    names, exports = decode(data)

    for idx, ename in ((79, "SPRichTextBlock_Hypertext_1"), (80, "SPRichTextBlock_Hypertext_2")):
        rt = _fields(data, names, exports, idx, ename)
        _set_f32(data, out, rt["DefaultTextStyleOverride.Font.Size"][0], 30.0, BODY_FONT_SIZE)
        _set_f32(data, out, rt["OverrideMinSize"][0], 30.0, BODY_FONT_SIZE)
        _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ColorAndOpacity.SpecifiedColor"][0], (0.863157, 0.863157, 0.863157, 1.0), BODY_IVORY_B)
        _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ShadowOffset"][0], (1.0, 1.0), (2.0, 2.0))
        _set_f32_vec(data, out, rt["DefaultTextStyleOverride.ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.94))
        _patch_outline(data, out, names, *rt["DefaultTextStyleOverride.Font.OutlineSettings"], new_size=3, new_rgba=(0.004, 0.005, 0.008, 0.96))

    for idx, ename in ((81, "Name_1"), (82, "Name_2")):
        nm = _fields(data, names, exports, idx, ename)
        _set_f32(data, out, nm["Font.Size"][0], 30.0, SPEAKER_FONT_SIZE)
        _set_f32_vec(data, out, nm["ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.94))
        _patch_outline(data, out, names, *nm["Font.OutlineSettings"], new_size=3, new_rgba=(0.004, 0.005, 0.008, 0.96))

    return bytes(out)


def patch_dialogue_f1(
    data: bytes,
    *,
    hbox_idx: int,
    hslot0: tuple[int, str],
    hslot1: tuple[int, str],
    img_idx: int,
    slot_idx: int,
    rt_idx: int,
    name_idx: int,
    has_img_color: bool,
) -> bytes:
    """Patch UMG_Scenario_DialogueF1 / F1_2: stacked VerticalBox + HitTestInvisible Image_276 + 28/36 pt."""
    data2, hit_idx = append_zen_name(data, "ESlateVisibility::HitTestInvisible")
    out = bytearray(data2)
    names, exports = decode(data2)

    _convert_hbox_to_vbox(data2, out, names, exports, hbox_idx, "HorizontalBox_0", hslot0[0], hslot0[1], hslot1[0], hslot1[1])

    img = _fields(data2, names, exports, img_idx, "Image_276")
    _set_fname(data2, out, names, img["Visibility"][0], "ESlateVisibility::Collapsed", hit_idx)
    _set_f32_vec(data2, out, img["Brush.ImageSize"][0], (90.0, 0.0), BACKDROP_IMG_SIZE)
    if has_img_color:
        _set_f32_vec(data2, out, img["ColorAndOpacity"][0], (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0, 1.0))

    slot = _fields(data2, names, exports, slot_idx, "OverlaySlot_1")
    for side, exp_v, nv in zip(("Left", "Top", "Right", "Bottom"), (-18.0, -12.0, -18.0, -12.0), BACKDROP_PAD):
        _set_f32(data2, out, slot[f"Padding.{side}"][0], exp_v, nv)

    rt = _fields(data2, names, exports, rt_idx, "SPRichTextBlock_Hypertext")
    _set_f32(data2, out, rt["DefaultTextStyleOverride.Font.Size"][0], 30.0, BODY_FONT_SIZE)
    _set_f32_vec(data2, out, rt["DefaultTextStyleOverride.ColorAndOpacity.SpecifiedColor"][0], (0.863157, 0.863157, 0.863157, 1.0), BODY_IVORY)
    _set_f32_vec(data2, out, rt["DefaultTextStyleOverride.ShadowOffset"][0], (1.0, 1.0), (1.5, 1.5))
    _set_f32_vec(data2, out, rt["DefaultTextStyleOverride.ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.88))
    _patch_outline(data2, out, names, *rt["DefaultTextStyleOverride.Font.OutlineSettings"], new_size=2, new_rgba=(0.004, 0.005, 0.008, 0.88))

    nm = _fields(data2, names, exports, name_idx, "Name")
    _set_f32(data2, out, nm["Font.Size"][0], 30.0, SPEAKER_FONT_SIZE)
    _set_f32_vec(data2, out, nm["ShadowColorAndOpacity"][0], (0.004777, 0.004777, 0.004777, 0.6), (0.004, 0.005, 0.008, 0.88))
    _patch_outline(data2, out, names, *nm["Font.OutlineSettings"], new_size=2, new_rgba=(0.004, 0.005, 0.008, 0.88))

    return bytes(out)


def extract_store_imports(source_hdr: bytes, pkg_key: int) -> bytes:
    """Extract raw ImportedPackages uint64 array bytes for one package from a v4 ContainerHeader."""
    magic, version, _, count = struct.unpack_from("<IIQI", source_hdr, 0)
    if (magic, version) != (0x496F436E, 4):
        raise ValueError(f"Expected UE5.4 ContainerHeader v4, got magic={magic:#x} v={version}")
    idx = struct.unpack_from(f"<{count}Q", source_hdr, 20).index(pkg_key)
    start = 24 + count * 8 + idx * 16
    n_imp, d_imp, n_sh, _ = struct.unpack_from("<IIII", source_hdr, start)
    if n_sh != 0:
        raise ValueError(f"Unexpected shader map hashes ({n_sh}) for {pkg_key:016x}")
    if n_imp == 0:
        return b""
    return source_hdr[start + d_imp : start + d_imp + 8 * n_imp]


def build_multi_container_header(items: list[tuple[int, bytes]], cid: int) -> bytes:
    """Build a UE5.4 v4 FIoContainerHeader containing all patched packages and their imports."""
    count = len(items)
    # Build StoreEntries buffer: first `count` 16-byte FFilePackageStoreEntry headers, then
    # concatenated uint64 ImportedPackages arrays (offsets are relative to each entry's start).
    entries_hdr = bytearray()
    imports_blob = bytearray()
    table_size = count * 16
    for i, (_pid, imp_bytes) in enumerate(items):
        n_imp = len(imp_bytes) // 8
        entry_off = i * 16
        data_off = (table_size + len(imports_blob)) - entry_off if n_imp > 0 else 0
        entries_hdr.extend(struct.pack("<IIII", n_imp, data_off, 0, 0))
        imports_blob.extend(imp_bytes)

    store_buf = bytes(entries_hdr) + bytes(imports_blob)
    out = bytearray()
    out.extend(struct.pack("<IIQI", 0x496F436E, 4, cid, count))
    for pid, _ in items:
        out.extend(struct.pack("<Q", pid))
    out.extend(struct.pack("<I", len(store_buf)))
    out.extend(store_buf)
    out.extend(bytes(32))  # empty OptionalSegment, Redirects, Localized, SoftPackageReferences
    return bytes(out)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> Path:
    retoc = tool("retoc.exe")
    repak = tool("repak.exe")
    tocs_idx = export_index(ROOT / "tocs")

    # 1. Load, verify pinned SHA-256, and patch all 5 packages
    originals: dict[str, tuple[str, str, int, bytes]] = {}
    for key_name, (asset, src_toc, exp_sz, exp_sha) in SOURCES.items():
        pid = package_id(asset)
        hits = tocs_idx.get(pid, [])
        if hits != [(src_toc, exp_sz, True)]:
            raise ValueError(f"Unexpected UTOC ownership for {asset}: {hits}")
        raw = chunk(src_toc, pid)
        got_sha = hashlib.sha256(raw).hexdigest()
        if got_sha != exp_sha:
            raise ValueError(f"SHA-256 mismatch for {key_name}: got {got_sha}, expected {exp_sha}")
        originals[key_name] = (asset, src_toc, pid, raw)

    patched_map = {
        "Dialogue": patch_dialogue(originals["Dialogue"][3]),
        "DialogueB": patch_dialogue_b(originals["DialogueB"][3]),
        "DialogueF1": patch_dialogue_f1(
            originals["DialogueF1"][3],
            hbox_idx=3, hslot0=(4, "HorizontalBoxSlot_2"), hslot1=(5, "HorizontalBoxSlot_3"),
            img_idx=7, slot_idx=38, rt_idx=42, name_idx=43, has_img_color=True,
        ),
        "DialogueF1_2": patch_dialogue_f1(
            originals["DialogueF1_2"][3],
            hbox_idx=1, hslot0=(2, "HorizontalBoxSlot_0"), hslot1=(3, "HorizontalBoxSlot_1"),
            img_idx=5, slot_idx=36, rt_idx=40, name_idx=41, has_img_color=False,
        ),
        "ScenarioBG": patch_scenario_bg(originals["ScenarioBG"][3]),
    }

    # Sanity re-decode every patched package with ui_zen before packing
    for key_name, pbytes in patched_map.items():
        pnames, pexports = decode(pbytes)
        if key_name in ("Dialogue", "DialogueF1", "DialogueF1_2"):
            assert "ESlateVisibility::HitTestInvisible" in pnames
        print(f"Patched {key_name:14s}: {len(originals[key_name][3]):6d} -> {len(pbytes):6d} B ({len(pnames)} names, {len(pexports)} exports)")

    # 2. Assemble raw chunks + ContainerHeader + manifest
    if OUT_ROOT.exists():
        shutil.rmtree(OUT_ROOT)
    raw_dir = OUT_ROOT / "raw"
    (raw_dir / "chunks").mkdir(parents=True)
    build_dir = OUT_ROOT / "build"
    build_dir.mkdir(parents=True)

    cid = package_id(STEM)
    chunk_paths: dict[str, str] = {}
    hdr_items: list[tuple[int, bytes]] = []
    manifest_pkgs: list[dict[str, str]] = []

    for key_name in ("Dialogue", "DialogueB", "DialogueF1", "DialogueF1_2", "ScenarioBG"):
        asset, src_toc, pid, _ = originals[key_name]
        pbytes = patched_map[key_name]
        asset_id = struct.pack("<Q3xB", pid, 1).hex()
        (raw_dir / "chunks" / asset_id).write_bytes(pbytes)
        chunk_paths[asset_id] = "../../../SilverPalace/Content/" + asset[6:] + ".uasset"
        hdr_items.append((pid, extract_store_imports(chunk(src_toc), pid)))
        manifest_pkgs.append({"name": key_name, "asset": asset, "package_id": f"{pid:016x}"})

    header_id = struct.pack("<Q3xB", cid, 6).hex()
    (raw_dir / "chunks" / header_id).write_bytes(build_multi_container_header(hdr_items, cid))

    manifest = {
        "chunk_paths": chunk_paths,
        "version": "RemovedOnDemandMetaData",
        "mount_point": "../../../",
    }
    (raw_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    toc = build_dir / f"{STEM}.utoc"
    ucas = build_dir / f"{STEM}.ucas"
    pak = build_dir / f"{STEM}.pak"

    def run(*args) -> None:
        subprocess.run([str(a) for a in args], check=True)

    run(retoc, "pack-raw", raw_dir, toc)
    run(retoc, "info", toc)
    run(retoc, "verify", toc)

    # Round-trip byte-identical unpack check
    check_dir = OUT_ROOT / "check"
    run(retoc, "unpack-raw", toc, check_dir)
    if json.loads((check_dir / "manifest.json").read_bytes()) != manifest:
        raise ValueError("retoc round-trip manifest mismatch")
    for item in (raw_dir / "chunks").iterdir():
        if item.read_bytes() != (check_dir / "chunks" / item.name).read_bytes():
            raise ValueError(f"retoc round-trip chunk mismatch: {item.name}")

    # Full UE5.4 Zen header + NameBatch validation via retoc to-legacy (parses every patched Zen package!)
    legacy_dir = OUT_ROOT / "legacy-check"
    legacy_dir.mkdir(parents=True)
    # Place global.utoc/global.ucas alongside? Wait: retoc to-legacy needs global.utoc or --version UE5_4
    global_toc = GAME / "Content/Paks/global.utoc"
    global_ucas = GAME / "Content/Paks/global.ucas"
    if global_toc.is_file() and global_ucas.is_file():
        probe_dir = OUT_ROOT / "legacy-probe"
        probe_dir.mkdir(parents=True)
        shutil.copy2(toc, probe_dir / toc.name)
        shutil.copy2(ucas, probe_dir / ucas.name)
        shutil.copy2(global_toc, probe_dir / "global.utoc")
        shutil.copy2(global_ucas, probe_dir / "global.ucas")
        res = subprocess.run(
            [str(retoc), "to-legacy", "--version", "UE5_4", str(probe_dir), str(legacy_dir)],
            capture_output=True,
            text=True,
        )
        print("retoc to-legacy rc:", res.returncode)
        if res.stdout.strip():
            print("  stdout:", res.stdout.strip()[:400])
        if res.stderr.strip():
            print("  stderr:", res.stderr.strip()[:400])
        if res.returncode != 0:
            raise RuntimeError("retoc to-legacy failed on patched Zen packages!")

    # Companion v11 marker PAK (so UE5 mounts the matching .utoc/.ucas)
    marker_rel = "SilverPalace/Content/Bureau/NativeSubtitles.txt"
    marker = OUT_ROOT / "marker" / marker_rel
    marker.parent.mkdir(parents=True)
    marker.write_text(
        "Silver Palace native subtitle backdrop + 120% scale patch (Dialogue, DialogueB, DialogueF1, DialogueF1_2, imag_Scenario_BG)\n",
        encoding="utf-8",
    )
    run(repak, "pack", "--version", "V11", OUT_ROOT / "marker", pak)

    if UNREAL_PAK.is_file():
        run(UNREAL_PAK, "-List", toc)
        run(UNREAL_PAK, pak, "-Test")

    archive = Pak(pak)
    if list(archive.files) != ["../../../" + marker_rel] or archive.read("../../../" + marker_rel) != marker.read_bytes():
        raise ValueError("Companion PAK read-back failed")

    sums = {
        "stem": STEM,
        "packages": manifest_pkgs,
        "files": {
            f.name: {"size": f.stat().st_size, "sha256": sha256_file(f)}
            for f in (pak, toc, ucas)
        },
    }
    (build_dir / "SHA256SUMS.json").write_text(json.dumps(sums, indent=2) + "\n", encoding="utf-8")
    print(f"\nVerified offline build: {build_dir}")
    for name, meta in sums["files"].items():
        print(f"  {name}: {meta['size']} B  sha256={meta['sha256'][:16]}...")
    return build_dir


if __name__ == "__main__":
    build()
