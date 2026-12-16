"""Offline reader for Silver Palace's encrypted UE 5.4 UI container copies."""

import struct
from builder.config import WORK as ROOT
from builder.ui_pak import keys, decrypt, decompress


def chunk(file, key=None, kind=1):
    b = (ROOT / "tocs" / file).read_bytes()
    h, n, blocks, bs = struct.unpack_from("<IIII", b, 20)
    target = (
        struct.pack("<Q", key) + bytes((0, 0, 0, kind))
        if key is not None
        else b[56:64] + b"\0\0\0\6"
    )
    idx = b.index(target, h, h + 12 * n)
    assert (idx - h) % 12 == 0
    start = h + 12 * n + 10 * ((idx - h) // 12)
    pos = int.from_bytes(b[start : start + 5], "big")
    size = int.from_bytes(b[start + 5 : start + 10], "big")
    blocksize = struct.unpack_from("<I", b, 44)[0]
    table = (
        h
        + n * 22
        + 4 * (struct.unpack_from("<I", b, 84)[0] + struct.unpack_from("<I", b, 96)[0])
    )
    aes = keys()[b[64:80].hex()]
    data = bytearray()
    with (ROOT / "containers" / file.replace(".utoc", ".ucas")).open("rb") as f:
        for i in range(pos // blocksize, (pos + size - 1) // blocksize + 1):
            off = table + i * bs
            location = int.from_bytes(b[off : off + 5], "little")
            comp = int.from_bytes(b[off + 5 : off + 8], "little")
            raw = int.from_bytes(b[off + 8 : off + 11], "little")
            assert (
                0 < raw <= blocksize and 0 < comp <= blocksize and b[off + 11] in (0, 1)
            )
            f.seek(location)
            block = decrypt(aes, f.read((comp + 15) & ~15))[:comp]
            data.extend(decompress(block, raw) if b[off + 11] else block)
    return data[pos % blocksize : pos % blocksize + size]


def decode(b):
    i = 72 + struct.unpack_from("<I", b, 68)[0] * 20
    n, l = struct.unpack_from("<II", b, i)
    a = i + 16 + 8 * n
    pos = a + 2 * n
    names = []
    for j in range(n):
        h = int.from_bytes(b[a + 2 * j : a + 2 * j + 2], "big")
        sz = (h & 32767) * (1 + (h >> 15))
        names.append(b[pos : pos + sz].decode("utf-16-le" if h >> 15 else "utf8"))
        pos += sz
    header = struct.unpack_from("<I", b, 4)[0]
    start, end = struct.unpack_from("<II", b, 32)
    exports = []
    for i in range(start, end, 72):
        off, size, name, num = struct.unpack_from("<QQII", b, i)
        exports.append(
            (names[name] + ("_" + str(num - 1) if num else ""), header + off, size)
        )
    return names, exports


def tags(b, pos, end, names):
    while pos + 8 <= end:
        k, num = struct.unpack_from("<II", b, pos)
        pos += 8
        if names[k] == "None":
            return
        count = 1
        types = []
        while count:
            t, _, m = struct.unpack_from("<III", b, pos)
            pos += 12
            count += m - 1
            types.append(names[t])
        size, flags = struct.unpack_from("<IB", b, pos)
        pos += 5
        if flags & 1:
            pos += 4
        if flags & 2:
            pos += 16
        assert pos + size <= end, (names[k], types, size, flags)
        yield names[k], types, pos, size, flags
        pos += size


def walk(b, pos, end, names, pre=""):
    for k, t, x, z, f in tags(b, pos, end, names):
        if t[0] == "StructProperty" and not f & 8:
            yield from walk(b, x, x + z, names, pre + k + ".")
        else:
            yield pre + k, t[0], x, z, f
