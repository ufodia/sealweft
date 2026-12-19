"""Exercise OpenSSH with disposable synthetic keys. Never use an existing identity."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "sealweft" / "scripts"))
from sw_io import Problem, resolve_tool
import sw_sign


class InputChecks(unittest.TestCase):
    def test_malformed_key_and_extra_lines(self):
        blob = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + bytes(range(32))
        line = b"ssh-ed25519 " + base64.b64encode(blob) + b" comment\r\n"
        with tempfile.TemporaryDirectory() as temp:
            key = Path(temp).resolve() / "key.pub"
            for entry in (
                b"", line + line, b"* " + line, b"ssh-rsa AAAA\n",
                line + b"extra", line.replace(b"comment", b"bad\x00comment"),
                line.replace(base64.b64encode(blob), base64.b64encode(blob[::-1])),
                line.replace(base64.b64encode(blob), b"=" * 68),
            ):
                with self.subTest(entry=entry):
                    key.write_bytes(entry)
                    with self.assertRaises(Problem) as caught:
                        sw_sign.fingerprint(key)
                    self.assertEqual(caught.exception.code, "invalid_public_key")

    def test_partial_pins_rejected_before_reading_files(self):
        for pin in ("", "sha256:test", "SHA256:" + "A" * 42, "SHA256:" + "B" * 43):
            with self.subTest(pin=pin), self.assertRaises(Problem) as caught:
                sw_sign.verify(b"sample", Path("missing"), Path("missing"), pin)
            self.assertEqual(caught.exception.code, "invalid_fingerprint")


class OpenSSHChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.tool = resolve_tool("ssh-keygen", None)
        except Problem as exc:
            raise unittest.SkipTest("OpenSSH ssh-keygen is required for integration tests") from exc

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sealweft test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.public = self.root / "fixture.pub"
        self.sig = self.root / "manifest.sig"
        self.data = b'{"fixture":"\xc3\xa9"}\r\n\x00\x1a\n'
        self.keygen("-q", "-t", "ed25519", "-f", "fixture", "-N", "", "-C", "test")
        self.pin = self.keygen("-l", "-E", "sha256", "-f", "fixture.pub").decode("ascii").split()[1]

    def keygen(self, *args):
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ProgramData") if k in os.environ}
        env["SSH_ASKPASS_REQUIRE"] = "never"
        return subprocess.run(
            [self.tool, *args], cwd=self.root, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=20, check=True,
        ).stdout

    def sign(self, namespace="sealweft-v1"):
        (self.root / "manifest").write_bytes(self.data)
        self.keygen("-Y", "sign", "-f", "fixture", "-n", namespace, "manifest")

    def check_failure(self, code, status, *, pin=None, data=None):
        with self.assertRaises(Problem) as caught:
            sw_sign.verify(self.data if data is None else data, self.sig, self.public, pin or self.pin)
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status))

    def test_pin_matches_openssh_and_binary_input_is_exact(self):
        self.sign()
        line = self.public.read_bytes().split()
        self.public.write_bytes(b" ".join(line[:2]) + b" arbitrary label\r\n")
        self.sig.write_bytes(self.sig.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(sw_sign.fingerprint(self.public), self.pin)
        self.assertEqual(sw_sign.verify(self.data, self.sig, self.public, self.pin, self.tool), self.pin)
        for changed in (self.data[:-1] + b"Z", self.data.replace(b"\r\n", b"\n"), self.data + b"\n"):
            with self.subTest(data=changed):
                self.check_failure("signature_rejected", 1, data=changed)

    def test_wrong_pin_stops_before_verifier(self):
        other = "SHA256:" + ("A" if self.pin[7] != "A" else "B") + self.pin[8:]
        with patch("sw_sign.subprocess.run") as process:
            self.check_failure("signer_mismatch", 1, pin=other)
            process.assert_not_called()

    def test_signed_list_and_independent_digest_through_cli(self):
        package = self.root / "package"
        package.write_bytes(b"synthetic contents")
        self.data = hashlib.sha256(package.read_bytes()).hexdigest().encode() + b"  package\n"
        self.sign()
        cli = Path(sw_sign.__file__).with_name("sealweft.py")
        args = [sys.executable, "-I", "-B", cli, "--json", "check", package,
                "--sums", self.root / "manifest", "--entry", "package", "--signature", self.sig,
                "--public-key", self.public, "--fingerprint", self.pin, "--pin"]
        digest = hashlib.sha256(self.data).hexdigest()

        def invoke(pin, status):
            run = subprocess.run([*args, pin], capture_output=True, timeout=20)
            self.assertEqual(run.returncode, status, run.stdout)
            result = json.loads(run.stdout)
            self.assertEqual(result["exit"], status)
            return result

        matched = invoke(digest, 0)
        self.assertEqual(matched["anchor"], "signature_and_digest")
        self.assertEqual(matched["authenticity"], "pinned_key")
        package.write_bytes(b"changed")
        failure = invoke(digest, 1)
        self.assertEqual((failure["authenticity"], failure["integrity"]), ("pinned_key", "mismatch"))
        package.unlink()
        self.assertEqual(invoke("0" * 64, 1)["code"], "reference_mismatch")
        changed = self.data.replace(b"\n", b"\r\n")
        (self.root / "manifest").write_bytes(changed)
        self.assertEqual(invoke(hashlib.sha256(changed).hexdigest(), 1)["code"], "signature_rejected")

    def test_signed_complete_sha512_list_requires_original_bytes_and_complete_tree(self):
        folder = self.root / "delivery"
        folder.mkdir()
        (folder / "a").write_bytes(b"left")
        (folder / "b").write_bytes(b"right")
        self.data = b"".join(hashlib.sha512((folder / name).read_bytes()).hexdigest().encode()
                             + b"  " + name.encode() + b"\r\n" for name in ("a", "b"))
        self.sign()
        listing = self.root / "manifest"
        cli = Path(sw_sign.__file__).with_name("sealweft.py")
        args = [sys.executable, "-I", "-B", cli, "--json", "verify", folder,
                "--sums512", listing, "--signature", self.sig,
                "--public-key", self.public, "--fingerprint", self.pin]

        def invoke(status):
            run = subprocess.run(args, capture_output=True, timeout=20)
            self.assertEqual(run.returncode, status, run.stdout)
            return json.loads(run.stdout)

        matched = invoke(0)
        self.assertEqual((matched["anchor"], matched["coverage"]), ("signature", "files_only"))
        self.assertEqual((matched["algorithm"], matched["listed_files"]), ("sha512", 2))
        (folder / "b").unlink()
        failure = invoke(1)
        self.assertEqual((failure["authenticity"], failure["counts"]["missing"]), ("pinned_key", 1))
        (folder / "a").unlink()
        folder.rmdir()
        listing.write_bytes(self.data.replace(b"\r\n", b"\n"))
        self.assertEqual(invoke(1)["code"], "signature_rejected")

    def test_signed_single_receipt_entry_authenticates_the_entire_reference(self):
        restored = self.root / "restored"
        restored.write_bytes(b"notes")
        row = {"path": "docs/notes", "bytes": 5, "sha256": hashlib.sha256(b"notes").hexdigest()}
        self.data = json.dumps({"format": "sealweft/v1", "directories": ["docs"],
                                "files": [row, dict(row, path="other")]}).encode()
        self.sign()
        listing = self.root / "manifest"
        cli = Path(sw_sign.__file__).with_name("sealweft.py")
        args = [sys.executable, "-I", "-B", cli, "--json", "check", restored, "--manifest", listing,
                "--entry", "docs/notes", "--signature", self.sig, "--public-key", self.public,
                "--fingerprint", self.pin]

        def invoke(status):
            run = subprocess.run(args, capture_output=True, timeout=20)
            self.assertEqual(run.returncode, status, run.stdout)
            return json.loads(run.stdout)

        matched = invoke(0)
        self.assertEqual((matched["verification_target"], matched["authenticity"]), ("manifest_entry", "pinned_key"))
        self.assertEqual(matched["anchor"], "signature")
        args.extend(["--pin", hashlib.sha256(self.data).hexdigest()])
        self.assertEqual(invoke(0)["anchor"], "signature_and_digest")
        restored.unlink()
        listing.write_bytes(self.data.replace(b"other", b"changed"))
        args[-1] = hashlib.sha256(listing.read_bytes()).hexdigest()
        self.assertEqual(invoke(1)["code"], "signature_rejected")

    def test_signed_zip_file_list_covers_members_and_precedes_zip_access(self):
        archive = self.root / "sample.zip"
        self.data = hashlib.sha512(b"v1").hexdigest().encode() + b"  reports/notes\r\n"
        self.sign()
        listing = self.root / "manifest"
        cli = Path(sw_sign.__file__).with_name("sealweft.py")
        args = [sys.executable, "-I", "-B", cli, "--json", "verify-zip", archive,
                "--sums512", listing, "--signature", self.sig,
                "--public-key", self.public, "--fingerprint", self.pin]

        def invoke(status):
            run = subprocess.run(args, capture_output=True, timeout=20)
            self.assertEqual(run.returncode, status, run.stdout)
            return json.loads(run.stdout)

        with ZipFile(archive, "w") as z:
            z.writestr("reports/notes", b"v1")
        matched = invoke(0)
        self.assertEqual((matched["anchor"], matched["archive_integrity"]), ("signature", "unverified"))
        self.assertEqual(matched["signer"], self.pin)
        args.extend(["--pin", hashlib.sha256(self.data).hexdigest()])
        with ZipFile(archive, "w") as z:
            z.writestr("reports/notes", b"v2")
        mismatch = invoke(1)
        self.assertEqual((mismatch["authenticity"], mismatch["anchor"]), ("pinned_key", "signature_and_digest"))
        self.assertEqual((mismatch["integrity"], mismatch["counts"]["changed"]), ("mismatch", 1))
        archive.unlink()
        listing.write_bytes(self.data.replace(b"\r\n", b"\n"))
        args[-1] = hashlib.sha256(listing.read_bytes()).hexdigest()
        self.assertEqual(invoke(1)["code"], "signature_rejected")

    def test_other_key_signature_rejected_even_with_matching_provided_pin(self):
        self.sign()
        self.keygen("-q", "-t", "ed25519", "-f", "other", "-N", "", "-C", "test")
        self.public = self.root / "other.pub"
        self.check_failure("signature_rejected", 1, pin=sw_sign.fingerprint(self.public))

    def test_wrong_namespace(self):
        self.sign(namespace="file")
        self.check_failure("signature_rejected", 1)

    def test_malformed_or_multiple_signatures(self):
        self.sign()
        valid = self.sig.read_bytes()
        for broken in (b"", valid[:-15], valid + valid, b"extra\n" + valid, valid + b"extra"):
            with self.subTest(size=len(broken)):
                self.sig.write_bytes(broken)
                self.check_failure("invalid_signature", 2)

    def test_timeout_is_an_operational_failure(self):
        self.sign()
        with patch("sw_sign.subprocess.run", side_effect=subprocess.TimeoutExpired("verify", 20)):
            self.check_failure("verifier_unavailable", 2)

    def test_missing_explicit_tool_never_falls_back_to_path(self):
        self.sign()
        with self.assertRaises(Problem) as caught:
            sw_sign.verify(self.data, self.sig, self.public, self.pin, str(self.root / "missing.exe"))
        self.assertEqual((caught.exception.code, caught.exception.status), ("tool_unavailable", 2))


if __name__ == "__main__":
    unittest.main()
