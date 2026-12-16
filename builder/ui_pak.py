"""Read files from Silver Palace's UE5.4 PAK v11 archives (AES-256 index and payloads, Oodle blocks)."""

import base64
import ctypes
import hashlib
import json
import struct
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path

from builder.config import KEYS, OODLE


def parse_key(raw: str) -> bytes:
    s = raw.strip()
    if s.lower().startswith("0x"):
        s = s[2:]
    if len(s) == 64:
        try:
            return bytes.fromhex(s)
        except ValueError:
            pass
    try:
        b = base64.b64decode(s, validate=True)
        if len(b) == 32:
            return b
    except Exception:
        pass
    raise ValueError("Key must be 64 hex chars (optional 0x prefix) or 44-char base64 (32 bytes).")


def decrypt(key32: bytes, ciphertext: bytes) -> bytes:
    bcrypt = ctypes.WinDLL("bcrypt")
    h_alg = ctypes.c_void_p()
    if bcrypt.BCryptOpenAlgorithmProvider(ctypes.byref(h_alg), "AES", None, 0) != 0:
        raise OSError("BCryptOpenAlgorithmProvider failed")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeECB")
        if bcrypt.BCryptSetProperty(h_alg, "ChainingMode", mode, ctypes.sizeof(mode), 0) != 0:
            raise OSError("BCryptSetProperty failed")
        h_key = ctypes.c_void_p()
        if bcrypt.BCryptGenerateSymmetricKey(h_alg, ctypes.byref(h_key), None, 0, key32, 32, 0) != 0:
            raise OSError("BCryptGenerateSymmetricKey failed")
        try:
            out = ctypes.create_string_buffer(len(ciphertext))
            cb = wintypes.ULONG(0)
            st = bcrypt.BCryptDecrypt(h_key, ciphertext, len(ciphertext), None, None, 0, out, len(ciphertext), ctypes.byref(cb), 0)
            if st != 0:
                raise OSError(f"BCryptDecrypt failed: {st:#x}")
            return out.raw[:cb.value]
        finally:
            bcrypt.BCryptDestroyKey(h_key)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(h_alg, 0)


def read_pak_index(pak_path: Path):
    data = pak_path.read_bytes()
    idx = data.rfind(b"\xe1\x12\x6f\x5a", max(0, len(data) - 512))
    if idx < 17:
        raise ValueError(f"UE5 Pak magic not found in {pak_path}")
    start = idx - 17
    guid = data[start:start + 16].hex()
    enc_idx = data[start + 16]
    _magic, ver, index_off, index_sz = struct.unpack_from("<IIQQ", data, start + 17)
    sha1 = data[start + 41:start + 61]
    return guid, enc_idx, ver, data[index_off:index_off + index_sz], sha1


@lru_cache
def keys():
    source = json.loads(KEYS.read_bytes())
    result = {"0" * 32: parse_key(source["mainKey"])}
    for entry in source["dynamicKeys"]:
        guid = bytes.fromhex(entry["guid"].replace("-", ""))
        value = parse_key(entry["key"])
        result[guid.hex()] = value
        result[b"".join(guid[i : i + 4][::-1] for i in range(0, 16, 4)).hex()] = value
    return result


@lru_cache
def oodle():
    dll = ctypes.WinDLL(str(OODLE))
    fn = dll.OodleLZ_Decompress
    fn.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_ssize_t,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ssize_t,
        ctypes.c_int,
    ]
    fn.restype = ctypes.c_ssize_t
    return fn


def decompress(data, size):
    out = ctypes.create_string_buffer(size)
    if (
        oodle()(data, len(data), out, size, 1, 0, 0, None, 0, None, None, None, 0, 3)
        != size
    ):
        raise ValueError("Oodle output size mismatch")
    return out.raw


def string(data, pos):
    (n,) = struct.unpack_from("<i", data, pos)
    end = pos + 4 + (n if n >= 0 else -2 * n)
    return data[pos + 4 : end].decode("utf8" if n >= 0 else "utf-16-le").rstrip(
        "\0"
    ), end


class Pak:
    def __init__(self, path):
        self.path = path
        guid, enc, version, index, digest = read_pak_index(path)
        self.key = keys()[guid]
        if enc:
            index = decrypt(self.key, index)
        if version != 11 or hashlib.sha1(index).digest() != digest:
            raise ValueError(f"Invalid index for {path.name}")
        mount, start = string(index, 0)
        self.mount = mount
        offset, size, sha = struct.unpack_from("<QQ20s", index, start + 56)
        with path.open("rb") as fh:
            fh.seek(offset)
            directory = fh.read(size)
        if enc:
            directory = decrypt(self.key, directory)
        if hashlib.sha1(directory).digest() != sha:
            raise ValueError("Directory hash mismatch")
        self.files = {}
        pos = 4
        for _ in range(struct.unpack_from("<I", directory)[0]):
            folder, pos = string(directory, pos)
            (count,) = struct.unpack_from("<I", directory, pos)
            pos += 4
            for _ in range(count):
                name, pos = string(directory, pos)
                (loc,) = struct.unpack_from("<i", directory, pos)
                pos += 4
                if loc < 0:
                    continue
                cursor = start + 96 + loc
                (bits,) = struct.unpack_from("<I", index, cursor)
                cursor += 4 if bits & 63 != 63 else 8
                (entry,) = struct.unpack_from(
                    "<I" if bits >> 31 else "<Q", index, cursor
                )
                self.files[mount + folder.lstrip("/") + name] = entry

    def read(self, name):
        offset = self.files[name]
        with self.path.open("rb") as f:
            f.seek(offset)
            _, size, raw, method, sha = struct.unpack("<QQQI20s", f.read(48))
            if method:
                (count,) = struct.unpack("<I", f.read(4))
                blocks = list(struct.iter_unpack("<QQ", f.read(16 * count)))
            flags, block_size = struct.unpack("<BI", f.read(5))
            start = f.tell() - offset
            payload = f.read((size + 15) & ~15 if flags & 1 else size)
        if hashlib.sha1(payload[:size]).digest() != sha:
            raise ValueError(f"Stored payload mismatch {name}")
        if flags & 1:
            payload = decrypt(self.key, payload)
        if not method:
            return payload[:raw]
        if method != 1:
            raise ValueError("Unexpected compression method")
        result = bytearray()
        for a, b in blocks:
            result.extend(
                decompress(
                    payload[a - start : b - start], min(raw - len(result), block_size)
                )
            )
        if len(result) != raw:
            raise ValueError("Incomplete data")
        return bytes(result)
