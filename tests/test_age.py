"""Run against disposable data and synthetic identities, never a user key."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "sealweft" / "scripts"))
from sw_io import Problem, resolve_tool
import sw_age


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sealweft age test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.public = self.root / "recipient.txt"
        self.source = self.root / "source.bin"
        self.out = self.root / "copy.age"
        self.source.write_bytes(b"synthetic\x00\x1a\r\n")


class InputChecks(Files):
    # Deliberately shaped like a hybrid recipient, not a generated key.
    candidate = b"age1pq1" + b"q" * 1952

    def setUp(self):
        super().setUp()
        self.public.write_bytes(b"\t " + self.candidate + b" \r\n")
        self.pin = hashlib.sha256(self.candidate).hexdigest()

    def test_candidate_hash_excludes_whitespace_and_reports_no_key(self):
        self.assertEqual(sw_age.recipient(self.public), {
            "recipient_type": "age1pq", "recipient_sha256": self.pin, "validation": "shape_only",
        })

    def test_reject_other_formats_and_extra_lines(self):
        for i, value in enumerate((
            b"", b"AGE-SECRET-KEY-TEST", b"age1" + b"q" * 58, b"age1example1" + b"q" * 1952,
            self.candidate[:-1], self.candidate + b"\xff", self.candidate.upper(),
            self.candidate[:-1] + b"1", b"# note\n" + self.candidate,
            self.candidate + b"\n" + self.candidate,
        )):
            with self.subTest(case=i), self.assertRaises(Problem) as caught:
                self.public.write_bytes(value)
                sw_age.recipient(self.public)
            self.assertEqual(caught.exception.code, "invalid_recipient")

    def test_wrong_or_short_pin_stops_before_tool_lookup(self):
        for pin, code, status in (
            ("", "invalid_pin", 2), (self.pin[:-1], "invalid_pin", 2),
            ("x" * 64, "invalid_pin", 2), ("0" * 64, "pin_mismatch", 1),
        ):
            with self.subTest(code=code), patch("sw_age.resolve_tool") as lookup:
                with self.assertRaises(Problem) as caught:
                    sw_age.encrypt(self.source, self.public, pin, self.out)
                self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
                lookup.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_wrong_version_stops_before_encryption(self):
        with patch("sw_age.subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"v1.2.0")) as run:
            with self.assertRaises(Problem) as caught:
                sw_age.encrypt(self.source, self.public, self.pin, self.out, sys.executable)
            self.assertEqual(caught.exception.code, "age_version")
            self.assertEqual(run.call_count, 1)
            self.assertFalse(self.out.exists())

    def test_partial_ciphertext_never_published(self):
        def partial(args, **kwargs):
            if "--version" in args:
                return subprocess.CompletedProcess(args, 0, b"v1.4.0\n")
            self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
            self.assertNotIn(self.candidate.decode(), " ".join(args))
            kwargs["stdout"].write(b"age-encryption.org/v1\n-> mlkem768x25519 incomplete")
            return subprocess.CompletedProcess(args, rc)

        before = set(self.root.iterdir())
        for rc, code in ((1, "age_failed"), (0, "age_output")):
            with self.subTest(exit_code=rc), patch("sw_age.subprocess.run", side_effect=partial):
                with self.assertRaises(Problem) as caught:
                    sw_age.encrypt(self.source, self.public, self.pin, self.out, sys.executable)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(set(self.root.iterdir()), before)


class AgeChecks(Files):
    @classmethod
    def setUpClass(cls):
        try:
            cls.age = resolve_tool("age", None)
            cls.keygen = resolve_tool("age-keygen", None)
        except Problem as exc:
            raise unittest.SkipTest("Install age and age-keygen v1.4.0 for integration tests") from exc
        for tool in (cls.age, cls.keygen):
            if cls.invoke(tool, "--version").stdout.strip() != b"v1.4.0":
                raise unittest.SkipTest("Integration tests require age and age-keygen v1.4.0")

    @staticmethod
    def invoke(*args, check=True):
        return subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=20, check=check,
        )

    def setUp(self):
        super().setUp()
        self.identity = self.root / "synthetic.key"
        self.invoke(self.keygen, "-o", self.identity)
        public = self.invoke(self.keygen, "-y", self.identity).stdout.strip()
        self.public.write_bytes(public + b"\r\n")
        self.pin = hashlib.sha256(public).hexdigest()

    def test_binary_round_trip_across_chunk_boundary_and_empty(self):
        for count in (0, 65536, 65537):
            with self.subTest(size=count):
                original = (bytes(range(256)) * 257)[:count]
                self.source.write_bytes(original)
                out = self.root / f"{count}.age"
                info = sw_age.encrypt(self.source, self.public, self.pin.upper(), out)
                self.assertEqual(info["recipient_sha256"], self.pin)
                self.assertEqual(info["ciphertext_sha256"], hashlib.sha256(out.read_bytes()).hexdigest())
                self.assertEqual(info["ciphertext_bytes"], out.stat().st_size)
                self.assertFalse(info["restore_tested"])
                restored = self.invoke(self.age, "-d", "-i", self.identity, out).stdout
                self.assertEqual(restored, original)
                self.assertEqual(self.source.read_bytes(), original)

    def test_only_the_pinned_recipient_can_restore_after_recipient_file_change(self):
        other = self.root / "other.key"
        self.invoke(self.keygen, "-o", other)
        replacement = self.invoke(self.keygen, "-y", other).stdout

        def replace_after_pin(name, tool):
            self.public.write_bytes(replacement)
            return resolve_tool(name, tool)

        with patch("sw_age.resolve_tool", side_effect=replace_after_pin):
            sw_age.encrypt(self.source, self.public, self.pin, self.out, self.age)
        rejected = self.invoke(self.age, "-d", "-i", other, self.out, check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertEqual(rejected.stdout, b"")
        restored = self.invoke(self.age, "-d", "-i", self.identity, self.out)
        self.assertEqual(restored.stdout, self.source.read_bytes())

    def test_age_rejects_bad_checksum_even_with_matching_pin(self):
        key = self.public.read_bytes().strip()
        bad = key[:-1] + (b"q" if key[-1:] != b"q" else b"p")
        self.public.write_bytes(bad)
        with self.assertRaises(Problem) as caught:
            sw_age.encrypt(self.source, self.public, hashlib.sha256(bad).hexdigest(), self.out)
        self.assertEqual(caught.exception.code, "age_failed")
        self.assertFalse(self.out.exists())

    def test_changed_input_cancels_publication(self):
        run = subprocess.run

        def change_after_read(args, **kwargs):
            result = run(args, **kwargs)
            if "--encrypt" in args:
                self.source.write_bytes(b"changed while the file was open")
            return result

        before = set(self.root.iterdir())
        with patch("sw_age.subprocess.run", side_effect=change_after_read):
            with self.assertRaises(Problem) as caught:
                sw_age.encrypt(self.source, self.public, self.pin, self.out)
        self.assertEqual(caught.exception.code, "input_changed")
        self.assertEqual(set(self.root.iterdir()), before)

    def test_cli_reports_no_filenames_recipient_or_plaintext(self):
        cli = Path(sw_age.__file__).with_name("sealweft.py")
        args = [sys.executable, "-I", "-B", cli, "--json", "encrypt", self.source,
                "--recipient-file", self.public, "--out", self.out, "--pin"]
        for pin, expected in (("0" * 64, 1), (self.pin, 0)):
            result = subprocess.run(
                [*args, pin], stdin=subprocess.DEVNULL, capture_output=True, check=False, timeout=20,
            )
            self.assertEqual(result.returncode, expected)
            self.assertFalse(result.stderr)
            for value in (b"source.bin", b"recipient.txt", b"copy.age", self.public.read_bytes().strip(),
                          b"synthetic"):
                self.assertFalse(value in result.stdout)
            self.assertEqual(json.loads(result.stdout)["exit"], expected)
            self.assertEqual(self.out.exists(), expected == 0)

    def test_no_overwrite(self):
        self.out.write_bytes(b"already here")
        for path in (self.out, self.source, self.public):
            before = path.read_bytes()
            with self.assertRaises(Problem) as caught:
                sw_age.encrypt(self.source, self.public, self.pin, path)
            self.assertEqual(caught.exception.code, "exists")
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
