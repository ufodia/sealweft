"""Exercise the installed-style CLI on isolated, synthetic handoffs."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "skills" / "sealweft" / "scripts" / "sealweft.py"


def digest(data):
    return sha256(data).hexdigest()


class HandoffCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sealweft-test-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "outgoing files"
        self.root.mkdir()
        self.item = self.root / "estimate draft.txt"
        self.item.write_bytes(b"sample-cost-100")
        self.ref = self.base / "inventory.json"
        self.sums = self.base / "SHA256SUMS"

    def command(self, expected, *args):
        run = subprocess.run(
            [sys.executable, "-I", "-B", CLI, "--json", *args],
            cwd=self.base, capture_output=True, timeout=20, check=False,
        )
        self.assertEqual(run.returncode, expected, (run.stdout, run.stderr))
        result = json.loads(run.stdout)
        self.assertIsInstance(result, dict)
        self.assertTrue(result["outcome"])
        self.assertNotIn(b"sample-cost", run.stdout + run.stderr)
        self.assertNotIn(self.base.name.encode(), run.stdout + run.stderr)
        return result

    def manifest(self):
        result = self.command(0, "manifest", self.root, "--out", self.ref)
        pin = digest(self.ref.read_bytes())
        self.assertEqual(result["manifest_sha256"], pin)
        return pin

    def test_portable_manifest_across_locations_and_creation_order(self):
        origin = self.root / "nested"
        origin.mkdir()
        (origin / "empty.txt").write_bytes(b"")
        pin = self.manifest()
        copied = self.base / "received"
        (copied / "nested").mkdir(parents=True)
        (copied / "nested" / "empty.txt").write_bytes(b"")
        (copied / self.item.name).write_bytes(self.item.read_bytes())
        other = self.base / "other.json"
        self.command(0, "manifest", copied, "--out", other)
        self.assertEqual(other.read_bytes(), self.ref.read_bytes())
        result = self.command(0, "verify", copied, "--manifest", self.ref, "--pin", pin)
        self.assertEqual(result["integrity"], "match")
        self.assertEqual(result["authenticity"], "unverified")

    def test_unchanged_without_independent_pin_is_inconclusive(self):
        self.manifest()
        result = self.command(3, "verify", self.root, "--manifest", self.ref)
        self.assertEqual(result["integrity"], "match")
        self.assertEqual(result["authenticity"], "unverified")

    def test_one_renamed_restore_uses_exact_nested_row_and_never_claims_whole_tree(self):
        entry = "reports/Özet 1.bin"
        original = self.root / entry
        original.parent.mkdir()
        original.write_bytes(b"restored")
        (self.root / original.name).write_bytes(b"unrelated")
        pin = self.manifest()
        restored = self.base / "renamed.bin"
        original.rename(restored)
        self.item.unlink()
        args = ("check", restored, "--manifest", self.ref, "--entry", entry)
        provisional = self.command(3, *args)
        matched = self.command(0, *args, "--pin", pin)
        self.assertEqual((provisional["outcome"], matched["outcome"]), ("unanchored", "verified"))
        self.assertEqual((matched["anchor"], matched["reference_sha256"]), ("metadata_digest", pin))
        self.assertEqual((matched["algorithm"], matched["observed"]), ("sha256", digest(b"restored")))
        self.command(1, "verify", self.root, "--manifest", self.ref, "--pin", pin)
        restored.write_bytes(b"RESTORED")
        mismatch = self.command(1, *args, "--pin", pin)
        for result in (provisional, matched, mismatch):
            self.assertEqual(result["verification_target"], "manifest_entry")
            self.assertIn("scope", result)
            for name in (original.name, restored.name, self.item.name):
                self.assertNotIn(name, json.dumps(result, ensure_ascii=False))

    def test_receipt_entry_needs_both_digest_and_byte_count(self):
        self.manifest()
        body = json.loads(self.ref.read_bytes())
        body["files"][0]["bytes"] += 1
        self.ref.write_bytes(json.dumps(body).encode())
        result = self.command(1, "check", self.item, "--manifest", self.ref, "--entry", self.item.name,
                              "--pin", digest(self.ref.read_bytes()))
        self.assertEqual(result["observed"], digest(self.item.read_bytes()))
        self.assertEqual(result["integrity"], "mismatch")

    def test_receipt_entry_selection_is_exact_and_precedes_local_file_access(self):
        (self.root / "folder").mkdir()
        (self.root / "Özet").write_bytes(b"")
        pin = self.manifest()
        self.command(0, "check", self.root / "Özet", "--manifest", self.ref, "--entry", "Özet", "--pin", pin)
        args = ("check", self.base / "unavailable", "--manifest", self.ref)
        self.assertEqual(self.command(2, *args)["code"], "missing_entry")
        for name in ("folder", "ÖZET", "O\u0308zet", "./Özet", "../Özet", "/Özet", "folder\\Özet"):
            with self.subTest(name=name):
                result = self.command(2, *args, "--entry", name)
                self.assertEqual(result["code"], "entry_missing")
                self.assertNotIn(name, json.dumps(result, ensure_ascii=False))
        for source in ("--sums", "--sums512", "--sha256", "--sha512"):
            self.assertEqual(self.command(2, *args, "--entry", "Özet", source, "value")["code"], "arguments")

    def test_receipt_entry_rejects_invalid_other_rows_after_authentication(self):
        pin = self.manifest()
        body = json.loads(self.ref.read_bytes())
        body["files"].append(dict(body["files"][0], path="missing-parent/unrelated.txt"))
        self.ref.write_bytes(json.dumps(body).encode())
        args = ("check", self.item, "--manifest", self.ref, "--entry", self.item.name)
        self.assertEqual(self.command(1, *args, "--pin", pin)["code"], "reference_mismatch")
        self.assertEqual(self.command(2, *args, "--pin", digest(self.ref.read_bytes()))["code"], "invalid_manifest")

    def test_changed_same_size_missing_and_extra_are_separate_and_private(self):
        gone = self.root / "missing-note.txt"
        gone.write_bytes(b"old")
        pin = self.manifest()
        gone.unlink()
        added = self.root / "Ödeme özeti.txt"
        added.write_bytes(b"new")
        self.item.write_bytes(b"sample-cost-101")
        args = ("verify", self.root, "--manifest", self.ref, "--pin", pin)
        result = self.command(1, *args)
        self.assertEqual(result["integrity"], "mismatch")
        detailed = self.command(1, *args, "--details")
        for category, item in (("added", added), ("missing", gone), ("changed", self.item)):
            self.assertEqual(result["counts"][category], 1)
            self.assertNotIn(item.name, json.dumps(result, ensure_ascii=False))
            self.assertEqual(detailed["details"][category], [item.name])

    def test_wrong_pin_and_incomplete_pin_have_different_status(self):
        pin = self.manifest()
        args = ("verify", self.root, "--manifest", self.ref, "--pin")
        self.command(1, *args, digest(b"other manifest"))
        self.command(2, *args, pin[:-1])

    def test_pinned_duplicate_json_fields_are_rejected(self):
        self.manifest()
        body = self.ref.read_bytes()
        # A last-value-wins parser would silently accept the original inventory.
        self.ref.write_bytes(body.replace(b"{", b'{"files":[],', 1))
        self.command(2, "verify", self.root, "--manifest", self.ref, "--pin", digest(self.ref.read_bytes()))

    def test_duplicate_file_record_is_rejected(self):
        self.manifest()
        body = json.loads(self.ref.read_bytes())
        body["files"].append(body["files"][0])
        self.ref.write_bytes(json.dumps(body).encode())
        self.command(2, "verify", self.root, "--manifest", self.ref, "--pin", digest(self.ref.read_bytes()))

    def test_manifest_preserves_existing_output(self):
        self.ref.write_bytes(b"prior receipt")
        self.command(2, "manifest", self.root, "--out", self.ref)
        self.assertEqual(self.ref.read_bytes(), b"prior receipt")

    def test_manifest_cannot_include_its_own_output(self):
        self.command(2, "manifest", self.root, "--out", self.root / "receipt.json")
        self.assertEqual(list(self.root.iterdir()), [self.item])

    def test_file_digest_compares_every_character(self):
        pin = digest(self.item.read_bytes())
        args = ("check", self.item, "--sha256")
        self.command(0, *args, pin)
        changed = pin[:31] + ("1" if pin[31] == "0" else "0") + pin[32:]
        self.command(1, *args, changed)
        self.command(2, *args, pin[:16])

    def test_unavailable_file_is_not_a_digest_mismatch(self):
        result = self.command(2, "check", self.root / "absent.txt", "--sha256", digest(b""))
        self.assertNotIn("absent.txt", json.dumps(result))

    def test_exact_gnu_filename_with_turkish_characters_and_spaces(self):
        item = self.root / "İş çıktısı 1.bin"
        item.write_bytes(bytes(range(256)))
        sums = (f"{digest(b'other')}  {item.name}.bak\n"
                f"{digest(item.read_bytes())} *{item.name}\n").encode()
        self.sums.write_bytes(sums)
        self.command(0, "check", item, "--sums", self.sums, "--entry", item.name, "--pin", digest(sums))

    def test_unpinned_list_and_wrong_pin_are_distinct(self):
        self.sums.write_bytes(f"{digest(self.item.read_bytes())}  {self.item.name}\n".encode())
        args = ("check", self.item, "--sums", self.sums, "--entry", self.item.name)
        self.command(3, *args)
        self.command(1, *args, "--pin", digest(b"unrelated list"))

    def test_conflicting_checksum_rows_rejected_in_both_orders(self):
        rows = [f"{digest(data)}  {self.item.name}\n" for data in (self.item.read_bytes(), b"different")]
        for order in (rows, rows[::-1]):
            sums = "".join(order).encode()
            self.sums.write_bytes(sums)
            self.command(2, "check", self.item, "--sums", self.sums, "--entry", self.item.name,
                         "--pin", digest(sums))

    def test_single_space_is_not_a_gnu_separator(self):
        sums = f"{digest(self.item.read_bytes())} {self.item.name}\n".encode()
        self.sums.write_bytes(sums)
        self.command(2, "check", self.item, "--sums", self.sums, "--entry", self.item.name,
                     "--pin", digest(sums))
