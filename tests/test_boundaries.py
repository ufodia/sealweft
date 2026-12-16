"""Test reference stability, private defaults and exception paths."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "skills" / "sealweft" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sw_io
import sw_manifest as tree


class Boundaries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.item = self.root / "sample.txt"
        self.item.write_bytes(b"abc")

    def cli(self, *args):
        run = subprocess.run([sys.executable, "-I", "-B", SCRIPTS / "sealweft.py", "--json", *args],
                             cwd=self.root, timeout=15, capture_output=True)
        self.assertEqual(run.stderr, b"")
        obj = json.loads(run.stdout)
        self.assertEqual(run.returncode, obj["exit"])
        return obj

    def test_reference_vectors(self):
        expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        self.assertEqual(self.cli("hash", self.item)["sha256"], expected)
        value = ("ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
                 "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f")
        result = self.cli("check", self.item, "--sha512", value.upper())
        self.assertEqual((result["exit"], result["authenticity"]), (0, "unverified"))

    def test_example_stays_reproducible(self):
        base = REPO / "examples"
        receipt = (base / "receipt.json").read_bytes()
        self.assertEqual(receipt, tree.encode(tree.inventory(base / "original")))
        pin = "683034e615ecc165323c656b36f6a63b2db6a7876bf167c696f50e492177cbb1"
        self.assertEqual(sha256(receipt).hexdigest(), pin)
        list_pin = "d1627a947f96feb6f2a033bf072121a3bbd1e0aa44eeb567ece73c4be7cc0443"
        self.assertEqual(sha256((base / "SHA512SUMS").read_bytes()).hexdigest(), list_pin)
        for folder, code in (("original", 0), ("received", 1)):
            result = self.cli("verify", base / folder, "--manifest", base / "receipt.json", "--pin", pin)
            self.assertEqual(result["exit"], code)
            batch = self.cli("verify", base / folder, "--sums512", base / "SHA512SUMS", "--pin", list_pin)
            self.assertEqual(batch["exit"], code)
            for key in ("missing", "added", "changed"):
                self.assertEqual(result["counts"][key], code)
                self.assertEqual(batch["counts"][key], code)

    def test_unexpected_options_do_not_echo_input(self):
        result = self.cli("hash", self.item, "--unknown", "DO-NOT-PRINT")
        self.assertEqual(result["exit"], 2)
        self.assertNotIn("DO-NOT-PRINT", json.dumps(result))

    def test_output_appears_during_write(self):
        out = self.root / "receipt"
        with self.assertRaises(sw_io.Problem) as caught:
            with sw_io.publish(out) as stream:
                stream.write(b"pending")
                out.write_bytes(b"keep")
        self.assertEqual(caught.exception.code, "exists")
        self.assertEqual(out.read_bytes(), b"keep")
        self.assertEqual(list(self.root.glob(".sealweft-*")), [])

    def test_interruption_preserves_source_and_leaves_no_output(self):
        with self.assertRaises(KeyboardInterrupt):
            with sw_io.publish(self.root / "output") as dst:
                dst.write(b"incomplete")
                raise KeyboardInterrupt
        self.assertEqual(list(self.root.iterdir()), [self.item])

    def test_tree_changes_between_passes(self):
        def add_file(path, algorithm):
            self.assertEqual(algorithm, "sha256")
            (self.root / "new.txt").write_bytes(b"new")
            return sha256(path.read_bytes()).hexdigest()
        with patch.object(tree, "digest", add_file), self.assertRaises(sw_io.Problem) as error:
            tree.inventory(self.root)
        self.assertEqual(error.exception.code, "input_changed")

    def test_directory_records_and_truncated_details(self):
        before = tree.inventory(self.root)
        self.assertEqual(before, tree.parse(tree.encode(before)))
        for number in range(22):
            (self.root / str(number)).mkdir()
        result = tree.compare(before, tree.inventory(self.root), True)
        self.assertEqual(result["counts"]["directories_added"], 22)
        self.assertEqual(len(result["details"]["directories_added"]), 20)
        self.assertTrue(result["truncated"])

    def test_parent_must_exist_and_names_must_be_unique(self):
        for names in (["other/path"], ["FOO", "foo"], ["con.txt"], ["a/../b"], ["e\u0301"]):
            data = tree.encode({"format": tree.FORMAT, "directories": names, "files": []})
            with self.subTest(names=names), self.assertRaises(sw_io.Problem):
                tree.parse(data)

    def test_no_read_through_symlink_or_reparse_point(self):
        link = self.root / "alias"
        try:
            link.symlink_to(self.item)
        except OSError:
            # Windows without symlink privileges. Model the attribute at the stat boundary.
            original = Path.lstat

            def reparse(path):
                if path == self.item:
                    return type("Info", (), {"st_mode": 0o100600, "st_file_attributes": 0x400})
                return original(path)
            with patch.object(Path, "lstat", reparse), self.assertRaises(sw_io.Problem) as error:
                tree.digest(self.item)
        else:
            with self.assertRaises(sw_io.Problem) as error:
                tree.inventory(self.root)
        self.assertEqual(error.exception.code, "link")
