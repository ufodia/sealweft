"""Measure or compare bounded ZIP32 deliveries without extracting any archive path."""
from __future__ import annotations

from hashlib import file_digest, sha256, sha512
from io import BytesIO
from pathlib import Path
import stat
import struct
from typing import BinaryIO, NamedTuple
import unicodedata
import zlib

from sw_io import Problem, open_stable
from sw_manifest import check_name, compare, register

MAX_ARCHIVE = 128 * 1024**2
MAX_DIRECTORY = 4 * 1024**2
MAX_ENTRIES = 10_000
MAX_INFLATED = 512 * 1024**2
MAX_RATIO = 200
BLOCK = 64 * 1024

# ZIP32 records. Skip timestamps and internal attributes. Read the bounded
# central directory first so declared limits apply before any inflation.
END = struct.Struct("<4s4H2IH")
CENTRAL = struct.Struct("<4s4H4x3I4H2x2I")
LOCAL = struct.Struct("<4s3H4x3I2H")


class Member(NamedTuple):
    offset: int
    name: bytes
    path: str
    flags: int
    method: int
    crc: int
    packed: int
    size: int


def require(valid: bool) -> None:
    if not valid:
        raise Problem("invalid_zip", "Use an intact single-volume ZIP32 with ordinary stored or deflated files.")


def limit(valid: bool) -> None:
    if not valid:
        raise Problem("zip_limit", "The archive exceeds a ZIP comparison limit.")


def extras(data: bytes) -> None:
    """Only timestamp and Unix owner metadata. No path overrides or link records."""
    pos = 0
    while pos < len(data):
        tag, length = struct.unpack_from("<HH", data, pos)
        pos += 4 + length
        require(tag in (0x5455, 0x7875, 0x000A) and pos <= len(data))


def directory(src: BinaryIO) -> tuple[int, list[Member]]:
    size = src.seek(0, 2)
    limit(size <= MAX_ARCHIVE)
    src.seek(max(0, size - END.size - 65535))
    tail = src.read(END.size + 65535)
    index = tail.rfind(b"PK\x05\x06")
    require(index >= 0)
    _, disk, first, count, total, length, start, comment = END.unpack_from(tail, index)
    require(disk == first == 0 and count == total and index + END.size + comment == len(tail)
            and start + length + END.size + comment == size)
    limit(count <= MAX_ENTRIES and length <= MAX_DIRECTORY)
    src.seek(start)
    data = BytesIO(src.read(length))
    members, seen, explicit, folders = [], set(), set(), set()
    inflated = 0
    for _ in range(count):
        (marker, creator, version, flags, method, crc, packed, size, names, extra, note,
         disk, attrs, offset) = CENTRAL.unpack(data.read(CENTRAL.size))
        require(marker == b"PK\x01\x02" and disk == 0 and version <= 20 and creator >> 8 in (0, 3, 10))
        # Only the UTF-8 bit, a data descriptor and DEFLATE levels are supported.
        require(method in (0, 8) and not flags & ~(0x808 | (6 if method else 0)))
        require(method == 8 or size == packed)
        inflated += size
        limit(inflated <= MAX_INFLATED and size <= MAX_RATIO * packed and names <= 4096)
        raw = data.read(names)
        extras(data.read(extra))
        data.seek(note, 1)
        require(data.tell() <= length)
        name = raw.decode("utf-8" if flags & 0x800 else "ascii")
        folder = name.endswith("/")
        path = unicodedata.normalize("NFC", name.removesuffix("/"))
        kind = stat.S_IFMT(attrs >> 16)
        # Reject non-regular Unix types and Windows volume, device or reparse attributes.
        require(kind in (0, stat.S_IFDIR if folder else stat.S_IFREG) and not attrs & 0x448)
        require((folder and size == 0) or (not folder and not attrs & 0x10))
        # Include implicit ancestors to catch file/folder and case aliases even
        # when no directory record exists. Explicit directories may come last.
        require(path not in explicit and (folder or path not in folders))
        explicit.add(path)
        parts = path.split("/")
        limit(len(parts) <= 64 and len(path.encode()) <= 4096)
        for i, part in enumerate(parts, 1):
            check_name(part)
            prefix = "/".join(parts[:i])
            if prefix not in folders:
                register(prefix, seen)
            if i < len(parts) or folder:
                folders.add(prefix)
        members.append(Member(offset, raw, path, flags, method, crc, packed, size))
    require(data.tell() == length)
    return start, sorted(members, key=lambda m: m.offset)


def payload_digest(src: BinaryIO, item: Member, algorithm: str = "sha256") -> str:
    """Count the actual stream, including bytes past an incorrect size declaration."""
    digest = {"sha256": sha256, "sha512": sha512}[algorithm]()
    decoder = zlib.decompressobj(-15) if item.method else None
    remaining, size, crc = item.packed, 0, 0
    while remaining:
        block = src.read(min(remaining, BLOCK))
        require(bool(block))
        remaining -= len(block)
        while block:
            out = decoder.decompress(block, BLOCK) if decoder else block
            block = decoder.unconsumed_tail if decoder else b""
            size += len(out)
            require(size <= item.size and not (decoder and decoder.unused_data))
            crc = zlib.crc32(out, crc)
            digest.update(out)
    require((not decoder or decoder.eof) and size == item.size and crc == item.crc)
    return digest.hexdigest()


def _inventory(path: Path, algorithm: str) -> tuple[str, dict]:
    with open_stable(path) as src:
        start, members = directory(src)
        files = []
        src.seek(0)
        for item in members:
            require(src.tell() == item.offset)
            marker, version, flags, method, crc, packed, size, names, extra = LOCAL.unpack(src.read(LOCAL.size))
            require(marker == b"PK\x03\x04" and version <= 20 and (flags, method) == (item.flags, item.method))
            require(src.read(names) == item.name)
            extras(src.read(extra))
            require(src.tell() + item.packed <= start)
            expected = (item.crc, item.packed, item.size)
            require((crc, packed, size) == expected or (flags & 8 and (crc, packed, size) == (0, 0, 0)))
            digest = payload_digest(src, item, algorithm)
            if flags & 8:
                head = src.read(4)
                descriptor = src.read(12) if head == b"PK\x07\x08" else head + src.read(8)
                require(struct.unpack("<III", descriptor) == expected)
            if not item.name.endswith(b"/"):
                files.append({"path": item.path, "bytes": item.size, algorithm: digest})
        require(src.tell() == start)
        src.seek(0)
        return file_digest(src, "sha256").hexdigest(), {"files": files, "directories": []}


def inventory(path: Path, algorithm: str = "sha256") -> tuple[str, dict]:
    """Measure the archive in SHA-256 and its members in the requested algorithm."""
    try:
        return _inventory(path, algorithm)
    except (UnicodeError, struct.error, zlib.error):
        raise Problem("invalid_zip", "The ZIP data or filename encoding is invalid.") from None


def compare_archives(left: Path, right: Path, details: bool) -> dict:
    """Raw hashes decide integrity. File paths and digests explain a repack."""
    a, before = inventory(left)
    b, after = inventory(right)
    result = compare(before, after, details)
    result["payload"] = result["integrity"]
    result.update(left_sha256=a, right_sha256=b, integrity="match" if a == b else "mismatch")
    return result
