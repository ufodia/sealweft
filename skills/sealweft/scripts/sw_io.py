"""Local file boundaries shared by SealWeft commands. Standard library only."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat
import tempfile
from typing import BinaryIO, Iterator


class Problem(Exception):
    """Messages may be displayed to the caller, including in privacy mode."""

    def __init__(self, code: str, message: str, *, status: int = 2):
        super().__init__(message)
        self.code = code
        self.status = status


def identity(info: os.stat_result) -> tuple[int, ...]:
    # Windows path and handle stat can disagree on ctime (creation vs change).
    base = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    return base if os.name == "nt" else (*base, info.st_ctime_ns)


def inspect_path(path: Path) -> os.stat_result:
    """Check each existing component. Do not traverse links, junctions or devices."""
    if ".." in path.parts:
        raise Problem("ambiguous_path", "Use a normalized path without parent segments.")
    path = path.absolute()
    if os.name == "nt" and (path.drive.startswith("\\") or any(
        ":" in part or part.endswith((" ", ".")) for part in path.parts[1:]
    )):
        raise Problem("unsupported_path", "Choose an ordinary local path without streams or aliases.")
    for entry in (*reversed(path.parents), path):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise Problem("link", "A link or reparse point was encountered. Use an ordinary local copy.")
    return info


def changed() -> Problem:
    return Problem("input_changed", "The input changed during the operation. Retry on a stable copy.")


@contextmanager
def open_stable(path: Path) -> Iterator[BinaryIO]:
    before = inspect_path(path)
    if not stat.S_ISREG(before.st_mode):
        raise Problem("not_regular", "Select a regular file.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        initial = identity(os.fstat(stream.fileno()))
        if initial != identity(before):
            raise changed()
        yield stream
        if initial != identity(os.fstat(stream.fileno())) or initial != identity(path.lstat()):
            raise changed()


def read_small(path: Path, limit: int) -> bytes:
    with open_stable(path) as src:
        data = src.read(limit + 1)
        if len(data) > limit:
            raise Problem("size_limit", "The metadata exceeds the supported size.")
        return data


@contextmanager
def publish(path: Path) -> Iterator[BinaryIO]:
    """Commit a private, complete output only if the destination is still absent."""
    if not stat.S_ISDIR(inspect_path(path.parent).st_mode):
        raise Problem("not_directory", "Choose an existing output directory.")
    if not path.name or (os.name == "nt" and (":" in path.name or path.name.endswith((" ", ".")))):
        raise Problem("output_name", "Choose a regular output name.")
    if os.path.lexists(path):
        raise Problem("exists", "The destination exists. Choose a new filename.")
    fd, temp = tempfile.mkstemp(prefix=".sealweft-", dir=path.parent)
    try:
        with os.fdopen(fd, "w+b") as stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # rename is no-replace on Windows. POSIX link creates a new name or fails.
            if os.name == "nt":
                os.rename(temp, path)
            else:
                os.link(temp, path)
        except FileExistsError:
            raise Problem("exists", "The destination appeared during writing. Nothing was replaced.") from None
    finally:
        Path(temp).unlink(missing_ok=True)


def resolve_tool(name: str, explicit: str | None) -> str:
    """Use native executables only. Skip relative and working-directory PATH entries."""
    if explicit is not None:
        chosen = Path(explicit)
        if not chosen.is_absolute():
            raise Problem("tool_path", "Pass an absolute path to the trusted program.")
        candidates = [chosen]
    else:
        binary = name + (".exe" if os.name == "nt" else "")
        candidates = [Path(d) / binary for d in os.get_exec_path()
                      if Path(d).is_absolute() and Path(d).resolve() != Path.cwd().resolve()]
    for candidate in candidates:
        if os.name == "nt" and candidate.suffix.lower() != ".exe":
            continue
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.resolve(strict=True))
    raise Problem("tool_unavailable", f"Provide a trusted installation of {name} or its absolute executable path.")
