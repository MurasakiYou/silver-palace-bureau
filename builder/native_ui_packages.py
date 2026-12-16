"""Match native UI package paths to UE5 export bundle IDs using offline UTOC copies.

Requires cityhash. This returns package identity, not decrypted content or widget usage.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import struct

from cityhash import CityHash64


def package_id(path):
    return CityHash64(path.lower().encode("utf-16-le"))


def export_index(folder):
    index = defaultdict(list)
    for path in sorted(folder.glob("*.utoc")):
        data = path.read_bytes()
        if not data.startswith(b"-==--==--==--==-") or data[16] != 7:
            raise ValueError(f"Expected a v7 IoStore header: {path}")
        header, count = struct.unpack_from("<II", data, 20)
        if header < 81 or header + count * 22 > len(data):
            raise ValueError(f"Invalid chunk table: {path}")
        for i in range(count):
            key, kind = struct.unpack_from("<Q3xB", data, header + i * 12)
            if kind == 1:
                offset = header + count * 12 + i * 10
                size = int.from_bytes(data[offset+5:offset+10], "big")
                index[key].append((path.name, size, bool(data[80] & 2)))
    return index


def font_candidates():
    for lang in ("EN", "ZH", "JA", "KO", "TH", "RU", "FR", "DE", "ES", "PT", "ID", "VI", "TW"):
        yield f"/Game/Font/Packs/{lang}/SPUIFont_{lang}_Default"
        for name in ("FontScale", "FontScaleTable", "SPFontScale", "SPFontScaleData", "SPUIFontScale"):
            for prefix in ("DT_", "", "DT_SP_"):
                for suffix in ("", "_Default"):
                    yield f"/Game/Font/Packs/{lang}/{prefix}{name}_{lang}{suffix}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("paths", nargs="*", help="Additional /Game/... package paths without extensions")
    args = parser.parse_args()
    index = export_index(args.folder)
    for path in dict.fromkeys([*font_candidates(), *args.paths]):
        key = package_id(path)
        for archive, size, encrypted in index.get(key, []):
            print(f"{path}\t{key:016x}\t{archive}\t{size}\tencrypted={encrypted}")
