"""Offline OpenSSH signature verification for a pinned Ed25519 public key."""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

from sw_io import Problem, read_small, resolve_tool


# RFC 8709, section 4. One SSH string for the algorithm and one 32-byte key.
_ED25519 = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
_KEY = re.compile(rb"ssh-ed25519[ \t]+([A-Za-z0-9+/]{68})(?:[ \t]+[^\x00-\x1f\x7f]*)?(?:\r?\n)?")
_ARMOR = re.compile(
    rb"-----BEGIN SSH SIGNATURE-----\n([A-Za-z0-9+/=\n]+)\n-----END SSH SIGNATURE-----(?:\n)?"
)


def _parse_key(path: Path) -> tuple[bytes, str]:
    # Ignore comments. Never copy options, principals or additional keys from the file.
    key = _KEY.fullmatch(read_small(path, 16_384))
    if key is not None:
        encoded = key.group(1)
        blob = base64.b64decode(encoded, validate=True)
        if blob.startswith(_ED25519) and len(blob) == len(_ED25519) + 32:
            digest = base64.b64encode(hashlib.sha256(blob).digest()).rstrip(b"=")
            return encoded, "SHA256:" + digest.decode("ascii")
    raise Problem("invalid_public_key", "Supply one OpenSSH ssh-ed25519 public key line without options.")


def fingerprint(public_key: Path) -> str:
    """Report the candidate key fingerprint. Its trust must be established separately."""
    return _parse_key(public_key)[1]


def _signature(path: Path) -> bytes:
    # OpenSSH performs the cryptographic checks. Require a single, complete envelope.
    data = read_small(path, 16_384).replace(b"\r\n", b"\n")
    block = _ARMOR.fullmatch(data)
    if block is not None:
        body = block.group(1).replace(b"\n", b"")
        try:
            blob = base64.b64decode(body, validate=True)
        except binascii.Error:
            pass
        else:
            if blob.startswith(b"SSHSIG") and base64.b64encode(blob) == body:
                return data.rstrip(b"\n") + b"\n"
    raise Problem("invalid_signature", "Supply one complete armored OpenSSH signature file.")


def verify(
    data: bytes,
    signature: Path,
    public_key: Path,
    expected: str,
    ssh_keygen: str | None = None,
) -> str:
    """Verify the exact supplied bytes. Never infer a trusted pin from the delivery."""
    # A 32-byte SHA-256 digest encodes to 43 characters with two zero padding bits.
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]", expected):
        raise Problem("invalid_fingerprint", "Supply the full unpadded SHA256: fingerprint from a trusted source.")
    encoded, actual = _parse_key(public_key)
    if actual != expected:
        raise Problem("signer_mismatch", "Key fingerprint mismatch. Reconfirm the signer independently.", status=1)
    armor = _signature(signature)
    tool = resolve_tool("ssh-keygen", ssh_keygen)
    # Windows OpenSSH exits with 255 if ProgramData is absent.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ProgramData") if k in os.environ}
    env["SSH_ASKPASS_REQUIRE"] = "never"
    try:
        with tempfile.TemporaryDirectory(prefix="sealweft-verify-") as temp:
            root = Path(temp)
            (root / "allowed").write_bytes(b"sealweft ssh-ed25519 " + encoded + b"\n")
            (root / "signature").write_bytes(armor)
            result = subprocess.run(
                [tool, "-Y", "verify", "-I", "sealweft", "-n", "sealweft-v1",
                 "-f", "allowed", "-s", "signature"],
                input=data, cwd=temp, env=env, timeout=20, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
    except (OSError, subprocess.TimeoutExpired):
        raise Problem(
            "verifier_unavailable", "OpenSSH verification could not finish. Check ssh-keygen and temporary storage."
        ) from None
    if result.returncode:
        raise Problem(
            "signature_rejected",
            "OpenSSH did not verify this signature. Check the original bytes, signer and sealweft-v1 namespace.",
            status=1,
        )
    return actual
