"""Inspect UE5 global script imports on an offline Silver Palace global.ucas copy."""
import argparse
from pathlib import Path
import re
import struct


def script_imports(data: bytes):
    count, length = struct.unpack_from("<II", data)
    headers = 16 + count * 8
    start = pos = headers + count * 2
    if start + length + 4 > len(data):
        raise ValueError("Incomplete or compressed global name batch")
    names = []
    for i in range(count):
        header = struct.unpack_from(">H", data, headers + 2 * i)[0]
        wide = bool(header & 0x8000)
        end = pos + (header & 0x7fff) * (2 if wide else 1)
        names.append(data[pos:end].decode("utf-16-le" if wide else "utf-8"))
        pos = end
    if pos != start + length:
        raise ValueError("Name batch size mismatch")

    entries, = struct.unpack_from("<I", data, pos)
    objects = {}
    for i in range(entries):
        index, number, key, outer, _ = struct.unpack_from("<IIQQQ", data, pos + 4 + 32 * i)
        name = names[index & 0x3fffffff]
        objects[key] = (name if not number else f"{name}_{number - 1}", outer)
    for key in objects:
        path, visited = [], set()
        while key in objects and key not in visited:
            visited.add(key)
            name, key = objects[key]
            path.append(name)
        yield ".".join(reversed(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    parser.add_argument("--match", default=r"SP(RichTextBlock|GlobalFontManager|FontScaleData|TextFontThemeConfig|RichTextStyle)|Typewriter")
    args = parser.parse_args()
    pattern = re.compile(args.match, re.I)
    for item in sorted(script_imports(args.copy.read_bytes())):
        if pattern.search(item):
            print(item)
