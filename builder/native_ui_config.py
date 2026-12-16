"""Check native Unreal property flags on an offline Silver Palace Win64 copy.

This inspects generated property descriptors, not Blueprint defaults or custom
config parsers. A config flag alone does not establish that a widget uses a key.
"""
import argparse
from pathlib import Path
import re
import struct

CPF_CONFIG = 0x4000
FIELDS = struct.Struct("<QQQIIQQHH")
DEFAULT = r"ApplicationScale|SubtitleFontName|bSubtitlesEnabled|bSubtitlesForcedOff|BackgroundOpacityPercentage|FontScaleTable(Path)?|CommonStyleSetTable|bOverrideFontSize|OverrideFontSize|DefaultPlayTime|AlphaTime|EndHoldTime|TextCommonData|FontThemeConfig"


def read_properties(data):
    pe, = struct.unpack_from("<I", data, 60)
    if data[pe:pe+4] != b"PE\0\0" or struct.unpack_from("<H", data, pe+24)[0] != 0x20B:
        raise ValueError("Expected Win64 PE image")
    base, = struct.unpack_from("<Q", data, pe+48)
    count, = struct.unpack_from("<H", data, pe+6)
    opt, = struct.unpack_from("<H", data, pe+20)
    # This shipping build uses identical section names. Match by mapped range.
    sections = []
    for index in range(count):
        header = pe + 24 + opt + 40 * index
        rva, size, offset = struct.unpack_from("<III", data, header+12)
        flags, = struct.unpack_from("<I", data, header+36)
        if size and flags & 0x40000000 and not flags & 0x20000000:
            sections.append((base+rva, offset, size))

    # FPropertyParamsBase: the generated object flags observed on this build
    # are Public | MarkAsNative | MarkAsRootSet (0x45).
    for va, offset, size in sections:
        for hit in re.compile(rb"\x45\0\0\0").finditer(data, offset, offset+size):
            start = hit.start() - 28
            if start % 8 or start < offset or start+FIELDS.size > offset+size:
                continue
            ptr, _, flags, kind, _, _, _, dim, _ = FIELDS.unpack_from(data, start)
            if dim != 1 or not 0 < kind < 256 or not va <= ptr < va+size:
                continue
            pos = offset + ptr - va
            name = data[pos:pos+128].partition(b"\0")[0]
            if re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", name):
                yield name.decode("ascii"), flags


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("copy", type=Path)
    cli.add_argument("--match", default=DEFAULT, help="Full property name regex")
    cli.add_argument("--config-only", action="store_true")
    args = cli.parse_args()
    selected = re.compile(args.match, re.I)
    props = set(read_properties(args.copy.read_bytes()))
    if not any(name == "ApplicationScale" and flags & CPF_CONFIG for name, flags in props):
        cli.error("ApplicationScale control missing. Check the build and descriptor layout.")
    for name, flags in sorted(props):
        config = bool(flags & CPF_CONFIG)
        if (config or not args.config_only) and selected.fullmatch(name):
            print(f"{name:32} CPF_Config={str(config):5} 0x{flags:016x}")
