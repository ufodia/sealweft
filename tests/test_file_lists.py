"""Exercise single-file and complete-directory GNU checksum comparisons offline."""
from hashlib import sha256, sha512
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "skills" / "sealweft" / "scripts" / "sealweft.py"


class FileLists(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sealweft-lists-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "delivery"
        self.entry = "reports/Özet 1.bin"
        self.item = self.root / self.entry
        self.item.parent.mkdir(parents=True)
        self.item.write_bytes(b"\x00sample\xff")
        (self.root / "empty folder").mkdir()
        self.other = self.root / "notes.txt"
        self.other.write_bytes(b"")
        self.sums = self.base / "checksums"

    def write_list(self, digest):
        data = (f"{digest(b'').hexdigest()}  notes.txt\r\n"
                f"{digest(self.item.read_bytes()).hexdigest().upper()} *{self.entry}\r\n").encode()
        self.sums.write_bytes(data)
        return sha256(data).hexdigest()

    def command(self, status, *args):
        run = subprocess.run([sys.executable, "-I", "-B", CLI, "--json", *args],
                             cwd=self.base, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, status, (run.stdout, run.stderr))
        self.assertEqual(run.stderr, b"")
        result = json.loads(run.stdout)
        self.assertEqual(result["exit"], status)
        return result

    def test_complete_file_set_excludes_directories_and_pins_raw_list_bytes(self):
        for flag, digest in (("--sums", sha256), ("--sums512", sha512)):
            with self.subTest(flag=flag):
                pin = self.write_list(digest)
                args = ("verify", self.root, flag, self.sums)
                self.command(3, *args)
                result = self.command(0, *args, "--pin", pin)
                self.assertEqual(result["counts"], {"missing": 0, "added": 0, "changed": 0})
                self.assertEqual(result["authenticity"], "unverified")
                self.sums.write_bytes(self.sums.read_bytes().replace(b"\r\n", b"\n"))
                self.command(1, *args, "--pin", pin)

    def test_sha512_exact_entry_preserves_case_and_requires_full_match(self):
        pin = self.write_list(sha512)
        args = ("check", self.item, "--sums512", self.sums)
        self.command(2, *args)
        self.command(2, *args, "--entry", self.entry.lower())
        self.command(3, *args, "--entry", self.entry)
        self.command(0, *args, "--entry", self.entry, "--pin", pin)
        self.item.write_bytes(b"\x00sample\xfe")
        self.command(1, *args, "--entry", self.entry, "--pin", pin)

    def test_changed_missing_added_are_private_even_without_pin(self):
        pin = self.write_list(sha512)
        self.item.write_bytes(b"\x00sample\xfe")
        self.other.unlink()
        (self.root / "extra.txt").write_bytes(b"")
        args = ("verify", self.root, "--sums512", self.sums)
        expected = {"changed": [self.entry], "missing": ["notes.txt"], "added": ["extra.txt"]}
        for options in ((), ("--pin", pin)):
            result = self.command(1, *args, *options)
            self.assertEqual(result["counts"], {key: 1 for key in expected})
            self.assertNotIn("details", result)
            for names in expected.values():
                self.assertNotIn(Path(names[0]).name, json.dumps(result, ensure_ascii=False))
        self.assertEqual(self.command(1, *args, "--pin", pin, "--details")["details"], expected)

    def test_reject_empty_ambiguous_and_nonportable_lists(self):
        for paths in [(), ("a", "a"), ("a", "A"), ("a", "a/b"), ("a/b", "a"),
                      ("A/b", "a/c"), ("./a",), ("../a",), ("/a",), ("O\u0308zet",)]:
            with self.subTest(paths=paths):
                data = "".join(f"{sha256(b'').hexdigest()}  {p}\n" for p in paths).encode()
                self.sums.write_bytes(data)
                self.command(2, "verify", self.root, "--sums", self.sums, "--pin", sha256(data).hexdigest())

    def test_reject_mixed_algorithms_and_conflicting_sources(self):
        self.write_list(sha512)
        self.sums.write_bytes(self.sums.read_bytes() + f"{sha256(b'').hexdigest()}  more\n".encode())
        for flag in ("--sums", "--sums512"):
            self.command(2, "verify", self.root, flag, self.sums)
        self.write_list(sha256)
        for flag in ("--sums512", "--manifest"):
            result = self.command(2, "verify", self.root, "--sums", self.sums, flag, self.sums)
            self.assertEqual(result["code"], "arguments")
