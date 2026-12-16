"""Build a camera pitch unlock: widen every capped PitchLimit in the camera configs to +/-89.9 deg.

Exploration is capped at -60/+35 (60 deg down, 35 deg up); indoor, crouch and battle states are
tighter. The game's own Close/Mid/Observe states already use +/-89.9. Each PitchLimit is a native
Vector2D (two doubles), so the patch rewrites 16 bytes in place and every package keeps its size
and imports.

  python -m builder.camera_unlock
"""

import hashlib, json, struct, subprocess, tempfile
from pathlib import Path
from builder.config import GAME, OUT, UNREAL_PAK, tool
from builder.native_subtitles import (
    extract_store_imports,
    build_multi_container_header,
    package_id,
    ROOT,
    chunk,
    Pak,
    UNREAL_PAK,
)
from builder.ui_zen import decode, tags

STEM = "pakchunk0-CameraUnlock-WindowsClient_99_P"
SOURCE = "BaseSpecial-1.0.0.15-Base1-003__pakchunk1-BaseLogicRes-WindowsClient.utoc"
LIMIT = struct.unpack("<f", struct.pack("<f", 89.9))[0]  # same value the game's unlocked states store
EP = "/Game/LogicRes/Configs/Data/CameraEntryPointConfig/"
NAMES = (
    "Alf Argos Ashley AshleyQuestOnly Bentham Cordelia Cynthia Faessy Firtho Gratia Grimm Guna "
    "Hugin Lisa Lorin Morgane Munin RexHero RoleDefaultTemplate Rosy Skink Susan System Tinsley "
    "VehicleDefaultTemplate VehicleHorse VehicleRaceHorse"
).split()
TEMPLATES = "Common_Template Explore_Template InBattle_Template InBattle_CynthiaCustom_Template".split()
ASSETS = [
    *(f"{EP}CameraProxyTemplates/DA_EntryPointConfig_{n}" for n in TEMPLATES),
    *(f"{EP}DA_EntryPointConfig_{n}" for n in NAMES),
    "/Game/LogicRes/Configs/DataAsset/DA_ExploreCameraStateConfig",
    "/Game/LogicRes/Configs/SPCharacterDataDriven/InstanceCharacterData/VehicleHorse/"
    "CameraProxyData/DA_ExploreCameraStateConfig_Horse",
]


def patch(b):
    """Return (patched bytes, [(offset, old_min, old_max)]) for every capped PitchLimit."""
    names, _ = decode(b)
    out, hits = bytearray(b), []
    if "PitchLimit" not in names:
        return out, hits
    needle = struct.pack("<II", names.index("PitchLimit"), 0)
    p = b.find(needle)
    while p != -1:
        _, t, x, z, f = next(tags(b, p, len(b), names))
        if t[:2] != ["StructProperty", "Vector2D"] or z != 16 or not f & 8:
            raise ValueError(f"Unexpected PitchLimit tag at {p}: {t} size={z} flags={f}")
        lo, hi = struct.unpack_from("<dd", b, x)
        # (0, 0) marks a fixed camera; +/-89 is photo mode, already free.
        if (lo, hi) != (0, 0) and (lo > -89 or hi < 89):
            struct.pack_into("<dd", out, x, -LIMIT, LIMIT)
            hits.append((x, lo, hi))
        p = b.find(needle, p + 1)
    # Self-check: only the PitchLimit values changed, and a second pass finds nothing left.
    restored = bytearray(out)
    for x, _, _ in hits:
        restored[x : x + 16] = b[x : x + 16]
    assert restored == b, "bytes outside PitchLimit values changed"
    assert not hits or not patch(bytes(out))[1], "patch is not idempotent"
    return out, hits


def build():
    src_hdr = chunk(SOURCE)
    cid = package_id(STEM)
    parent = OUT / "camera-unlock"
    parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=parent))
    raw = tmp / "raw"
    (raw / "chunks").mkdir(parents=True)
    out = tmp / "build"
    out.mkdir()

    bodies, paths, store, packages = {}, {}, [], []
    for asset in ASSETS:
        pid = package_id(asset)
        body, hits = patch(bytes(chunk(SOURCE, pid)))
        name = asset.rsplit("/", 1)[1]
        if not hits:
            print(f"unchanged {name}")
            continue
        aid = struct.pack("<Q3xB", pid, 1).hex()
        bodies[aid] = bytes(body)
        paths[aid] = "../../../SilverPalace/Content/" + asset[6:] + ".uasset"
        store.append((pid, extract_store_imports(src_hdr, pid)))
        old = sorted({(lo, hi) for _, lo, hi in hits})
        packages.append(dict(asset=asset, patched=len(hits), old_limits=old))
        print(f"patched   {name}: {len(hits)} limits, was {old}")
    if not packages:
        raise ValueError("No capped PitchLimit found; different game data revision?")

    hid = struct.pack("<Q3xB", cid, 6).hex()
    bodies[hid] = build_multi_container_header(store, cid)
    for key, data in bodies.items():
        (raw / "chunks" / key).write_bytes(data)
    manifest = dict(chunk_paths=paths, version="RemovedOnDemandMetaData", mount_point="../../../")
    (raw / "manifest.json").write_text(json.dumps(manifest))
    toc = out / (STEM + ".utoc")
    pak = out / (STEM + ".pak")
    retoc = tool("retoc.exe")
    repak = tool("repak.exe")

    def run(*args):
        subprocess.run(args, check=True)

    run(retoc, "pack-raw", raw, toc)
    run(retoc, "verify", toc)
    check = tmp / "check"
    run(retoc, "unpack-raw", toc, check)
    if json.loads((check / "manifest.json").read_bytes()) != manifest or any(
        (check / "chunks" / k).read_bytes() != v for k, v in bodies.items()
    ):
        raise ValueError("Round trip mismatch")
    name = "SilverPalace/Content/Bureau/CameraUnlock.txt"
    marker = tmp / "marker" / name
    marker.parent.mkdir(parents=True)
    marker.write_text("Camera pitch limits widened to +/-89.9 degrees")
    run(repak, "pack", "--version", "V11", tmp / "marker", pak)
    run(UNREAL_PAK, toc, "-List")
    run(UNREAL_PAK, pak, "-Test")
    if Pak(pak).read("../../../" + name) != marker.read_bytes():
        raise ValueError("PAK marker mismatch")
    files = {
        p.name: dict(size=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        for p in sorted(out.iterdir())
    }
    (out / "SHA256SUMS.json").write_text(
        json.dumps(dict(stem=STEM, files=files, packages=packages), indent=2)
    )
    target = parent / "build"
    if target.exists():
        target.rename(tmp / "previous")
    out.rename(target)
    print(target)


if __name__ == "__main__":
    build()
