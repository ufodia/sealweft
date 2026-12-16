"""Single-file encryption for an independently pinned age hybrid recipient."""
from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import BinaryIO

from sw_io import Problem, open_stable, publish, read_small, resolve_tool


# age v1.4.0 encodes 1,216 public bytes as 1,946 Bech32 digits plus 6 checksum digits.
# Only native hybrid recipients reach age. Its parser checks the actual encoding.
_PUBLIC = re.compile(rb"age1pq1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{1952}")
_PREFIX = b"age-encryption.org/v1\n-> mlkem768x25519 "


def _candidate(path: Path) -> tuple[bytes, str]:
    public = read_small(path, 4096).strip(b" \t\r\n")
    if not _PUBLIC.fullmatch(public):
        raise Problem("invalid_recipient", "Supply exactly one age1pq1 public recipient without comments.")
    return public, hashlib.sha256(public).hexdigest()


def recipient(path: Path) -> dict:
    """Return a candidate pin. This does not authenticate or validate the key."""
    return {"recipient_type": "age1pq", "recipient_sha256": _candidate(path)[1], "validation": "shape_only"}


def _check_output(dst: BinaryIO, plaintext_size: int) -> int:
    """Catch incomplete writes. Only a separate restore can establish recoverability."""
    # In age v1 the MAC line ends the header. A 16-byte nonce precedes 64 KiB
    # chunks, each with one 16-byte tag, including the final (possibly empty) chunk.
    size = dst.seek(0, os.SEEK_END)
    dst.seek(0)
    header = dst.read(4096)
    end = re.search(rb"\n--- [A-Za-z0-9+/]{43}\n", header)
    chunks = max(1, (plaintext_size + 65535) // 65536)
    if not (header.startswith(_PREFIX) and end and size == end.end() + 16 + plaintext_size + 16 * chunks):
        raise Problem("age_output", "Incomplete or unexpected ciphertext. Check age and available disk space.")
    dst.seek(0)
    return size


def encrypt(
    source: Path, recipient_file: Path, pin: str, out: Path, age_bin: str | None = None
) -> dict:
    if not re.fullmatch(r"[0-9a-fA-F]{64}", pin):
        raise Problem("invalid_pin", "Supply all 64 hexadecimal digits of the trusted recipient SHA-256.")
    public, digest = _candidate(recipient_file)
    if not hmac.compare_digest(digest, pin.lower()):
        raise Problem("pin_mismatch", "Recipient mismatch. Reconfirm the pin independently.", status=1)

    tool = resolve_tool("age", age_bin)
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    try:
        version = subprocess.run(
            [tool, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Problem("age_failed", "Could not run age. Check the trusted executable.") from None
    if version.returncode or version.stdout.strip() != b"v1.4.0":
        raise Problem("age_version", "Use the tested official age v1.4.0 executable.")

    with publish(out) as dst, open_stable(source) as src:
        source_size = os.fstat(src.fileno()).st_size
        # Use only the pinned in-memory snapshot, never reopen the original recipient
        # by name. No key, plaintext or user filename appears on the command line.
        with tempfile.TemporaryDirectory(prefix="sealweft-age-") as tmp:
            (Path(tmp) / "recipient.txt").write_bytes(public + b"\n")
            try:
                result = subprocess.run(
                    [tool, "--encrypt", "--recipients-file", "recipient.txt"],
                    stdin=src, stdout=dst, stderr=subprocess.DEVNULL, cwd=tmp, env=env, check=False,
                )
            except OSError:
                raise Problem("age_failed", "Could not start age. Check the trusted executable.") from None
            if result.returncode:
                raise Problem("age_failed", "Encryption failed. Check the public recipient and disk space.")
        size = _check_output(dst, source_size)
        checksum = hashlib.file_digest(dst, "sha256").hexdigest()
    return {
        "recipient_sha256": digest, "recipient_type": "age1pq", "age_version": "v1.4.0",
        "ciphertext_sha256": checksum, "ciphertext_bytes": size, "restore_tested": False,
    }
