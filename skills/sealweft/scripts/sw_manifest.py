"""Bounded transfer inventories. Never use a path from a receipt to open a file."""
from __future__ import annotations

from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import stat
import unicodedata

from sw_io import Problem, changed, identity, inspect_path, open_stable

MAX_METADATA = 16 * 1024 * 1024
MAX_ENTRIES = 50_000
FORMAT = "sealweft/v1"
HEX = re.compile(r"[0-9a-f]{64}")
RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(\..*)?", re.I)


def digest(path: Path, algorithm: str = "sha256") -> str:
    with open_stable(path) as stream:
        return file_digest(stream, algorithm).hexdigest()


def check_name(name: str) -> None:
    if (not name or name.endswith((" ", ".")) or RESERVED.fullmatch(name)
            or any(c in '<>:"/\\|?*' or unicodedata.category(c) in {"Cc", "Cf", "Cs"}
                   or c in "\u2028\u2029" for c in name)):
        raise Problem("unsupported_name", "Use portable, visible file names without path aliases.")


def register(path: str, seen: set[str]) -> None:
    if len(seen) >= MAX_ENTRIES or len(path.encode("utf-8")) > 4096 or path.count("/") >= 64:
        raise Problem("tree_limit", "Split the delivery into smaller or shallower folders.")
    key = path.casefold()
    if key in seen:
        raise Problem("ambiguous_name", "Two entries collide after normalization or case folding.")
    seen.add(key)


def inventory(root: Path) -> dict:
    """Take two path/stat inventories around the streaming read."""
    def walk() -> dict:
        if not stat.S_ISDIR(inspect_path(root).st_mode):
            raise Problem("not_directory", "Select a directory for the transfer.")
        found = {}
        seen = set()

        def visit(folder: Path, prefix: str) -> None:
            with os.scandir(folder) as entries:
                for entry in entries:
                    name = unicodedata.normalize("NFC", entry.name)
                    check_name(name)
                    rel = prefix + name
                    register(rel, seen)
                    path = folder / entry.name
                    info = inspect_path(path)
                    is_dir = stat.S_ISDIR(info.st_mode)
                    if not is_dir and not stat.S_ISREG(info.st_mode):
                        raise Problem("not_regular", "Transfer only ordinary files and directories.")
                    found[rel] = (path, is_dir, identity(info))
                    if is_dir:
                        visit(path, rel + "/")
        visit(root, "")
        return found

    before = walk()
    dirs, files = [], []
    for name, (path, is_dir, stamp) in sorted(before.items()):
        if is_dir:
            dirs.append(name)
        else:
            files.append({"path": name, "bytes": stamp[2], "sha256": digest(path)})
    if before != walk():
        raise changed()
    return {"format": FORMAT, "directories": dirs, "files": files}


def encode(manifest: dict) -> bytes:
    data = (json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(data) > MAX_METADATA:
        raise Problem("size_limit", "Split the folder. The manifest would exceed 16 MiB.")
    return data


def invalid() -> Problem:
    return Problem("invalid_manifest", "Expected a complete, unambiguous SealWeft v1 manifest.")


def unique_object(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise invalid()
    return result


def parse(data: bytes) -> dict:
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise invalid() from None
    if (not isinstance(obj, dict) or set(obj) != {"format", "directories", "files"}
            or obj["format"] != FORMAT or not isinstance(obj["directories"], list)
            or not isinstance(obj["files"], list)):
        raise invalid()
    seen = set()
    parents = {""}

    def record(path: str) -> None:
        if not isinstance(path, str) or unicodedata.normalize("NFC", path) != path:
            raise invalid()
        for part in path.split("/"):
            check_name(part)
        register(path, seen)
        if path.rpartition("/")[0] not in parents:
            raise invalid()

    for path in obj["directories"]:
        record(path)
        parents.add(path)
    for row in obj["files"]:
        if (not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] < 2**63
                or not isinstance(row["sha256"], str) or not HEX.fullmatch(row["sha256"])):
            raise invalid()
        record(row["path"])
    return obj


def compare(old: dict, new: dict, details: bool) -> dict:
    left = {row["path"]: row for row in old["files"]}
    right = {row["path"]: row for row in new["files"]}
    groups = {
        "missing": left.keys() - right.keys(),
        "added": right.keys() - left.keys(),
        "changed": {p for p in left.keys() & right.keys() if left[p] != right[p]},
        "directories_missing": set(old["directories"]) - set(new["directories"]),
        "directories_added": set(new["directories"]) - set(old["directories"]),
    }
    result = {"counts": {k: len(v) for k, v in groups.items()},
              "integrity": "mismatch" if any(groups.values()) else "match"}
    if details:
        result["details"] = {k: sorted(v)[:20] for k, v in groups.items()}
        result["truncated"] = any(len(v) > 20 for v in groups.values())
    return result


def select_sum(data: bytes, entry: str) -> str:
    """Read strict GNU SHA256SUMS. Names are exact strings, never filesystem targets."""
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        raise Problem("sums_encoding", "Use an unescaped UTF-8 SHA256SUMS list.") from None
    sums = {}
    for line in text.replace("\r\n", "\n").split("\n"):
        if line == "":
            continue
        match = re.fullmatch(r"([a-fA-F0-9]{64}) [ *](.+)", line)
        if not match:
            raise Problem("invalid_sums", "Expected GNU SHA256SUMS lines with a two-character separator.")
        value, name = match.groups()
        for part in name.split("/"):
            check_name(part)
        if name in sums:
            raise Problem("duplicate_entry", "The checksum list repeats a filename.")
        if len(sums) >= MAX_ENTRIES:
            raise Problem("size_limit", "Checksum list exceeds the entry limit.")
        sums[name] = value.lower()
    if entry not in sums:
        raise Problem("entry_missing", "Select an exact relative name from the checksum list.")
    return sums[entry]
