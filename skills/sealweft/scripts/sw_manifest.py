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


def _scan(root: Path, algorithm: str) -> tuple[list[str], list[dict]]:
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
            files.append({"path": name, "bytes": stamp[2], algorithm: digest(path, algorithm)})
    if before != walk():
        raise changed()
    return dirs, files


def inventory(root: Path) -> dict:
    dirs, files = _scan(root, "sha256")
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


def _file_groups(left: dict, right: dict) -> dict[str, set[str]]:
    return {
        "missing": left.keys() - right.keys(),
        "added": right.keys() - left.keys(),
        "changed": {p for p in left.keys() & right.keys() if left[p] != right[p]},
    }


def _report(groups: dict[str, set[str]], details: bool) -> dict:
    result = {"counts": {k: len(v) for k, v in groups.items()},
              "integrity": "mismatch" if any(groups.values()) else "match"}
    if details:
        result["details"] = {k: sorted(v)[:20] for k, v in groups.items()}
        result["truncated"] = any(len(v) > 20 for v in groups.values())
    return result


def compare(old: dict, new: dict, details: bool) -> dict:
    groups = _file_groups({row["path"]: row for row in old["files"]},
                          {row["path"]: row for row in new["files"]})
    groups["directories_missing"] = set(old["directories"]) - set(new["directories"])
    groups["directories_added"] = set(new["directories"]) - set(old["directories"])
    return _report(groups, details)


def compare_entry(path: Path, manifest: dict, entry: str) -> dict:
    """Select from the validated receipt by exact key. Open only the caller's file."""
    row = next((item for item in manifest["files"] if item["path"] == entry), None)
    if row is None:
        raise Problem("entry_missing", "Select an exact relative file path from the receipt.")
    with open_stable(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        observed = file_digest(stream, "sha256").hexdigest()
    matches = size == row["bytes"] and observed == row["sha256"]
    return {"algorithm": "sha256", "observed": observed, "integrity": "match" if matches else "mismatch"}


def _sums(data: bytes, algorithm: str) -> dict[str, str]:
    """Read strict GNU lists. Names are comparison keys, never filesystem targets."""
    width = {"sha256": 64, "sha512": 128}[algorithm]
    line_format = re.compile(rf"([a-fA-F0-9]{{{width}}}) [ *](.+)")
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        raise Problem("sums_encoding", "Use an unescaped UTF-8 checksum list.") from None
    sums = {}
    for line in text.replace("\r\n", "\n").split("\n"):
        if line == "":
            continue
        match = line_format.fullmatch(line)
        if not match:
            raise Problem("invalid_sums", f"Expected GNU {algorithm.upper()}SUMS lines with a two-character separator.")
        value, name = match.groups()
        for part in name.split("/"):
            check_name(part)
        if name in sums:
            raise Problem("duplicate_entry", "The checksum list repeats a filename.")
        if len(sums) >= MAX_ENTRIES:
            raise Problem("size_limit", "Checksum list exceeds the entry limit.")
        sums[name] = value.lower()
    if not sums:
        raise Problem("empty_sums", "The checksum list contains no file entries.")
    return sums


def select_sum(data: bytes, entry: str, algorithm: str = "sha256") -> str:
    sums = _sums(data, algorithm)
    if entry not in sums:
        raise Problem("entry_missing", "Select an exact relative name from the checksum list.")
    return sums[entry]


def portable_sums(data: bytes, algorithm: str) -> dict[str, str]:
    """Validate the entire reference before reading the directory or ZIP."""
    expected = _sums(data, algorithm)
    seen, directories = set(), set()
    for name in expected:
        if unicodedata.normalize("NFC", name) != name:
            raise Problem("sums_name", "Use NFC relative paths in a complete checksum list.")
        register(name, seen)
        parent = name.rpartition("/")[0]
        while parent and parent not in directories:
            # Register implicit directories too, so a and A/file cannot both pass.
            register(parent, seen)
            directories.add(parent)
            parent = parent.rpartition("/")[0]

    return expected


def report_sums(expected: dict[str, str], files: list[dict], algorithm: str, details: bool) -> dict:
    observed = {row["path"]: row[algorithm] for row in files}
    return dict(algorithm=algorithm, coverage="files_only", files=len(files),
                listed_files=len(expected), **_report(_file_groups(expected, observed), details))


def compare_sums(root: Path, data: bytes, algorithm: str, details: bool) -> dict:
    expected = portable_sums(data, algorithm)
    _, files = _scan(root, algorithm)
    return report_sums(expected, files, algorithm, details)
