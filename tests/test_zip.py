"""Synthetic ZIP diagnostics. Fixtures are made in memory and never extracted."""
from hashlib import sha256, sha512, shake_256
from io import BytesIO
import json
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "sealweft" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from sw_io import Problem
import sw_zip


class Stream(BytesIO):
    def seek(self, *args):
        raise OSError("non-seekable")


def archive(entries, method=ZIP_STORED, *, stream=False, comment=b""):
    output = Stream() if stream else BytesIO()
    with ZipFile(output, "w") as z:
        z.comment = comment
        for name, content in entries:
            item = ZipInfo(name) if isinstance(name, str) else name
            z.writestr(item, content, compress_type=method)
    return output.getvalue()


class ZipChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="sealweft-zip-")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.left = self.base / "left.zip"
        self.right = self.base / "right.zip"
        self.original = archive([("delivery/item.txt", b"original")])
        self.left.write_bytes(self.original)

    def compare(self, data, details=False):
        self.right.write_bytes(data)
        return sw_zip.compare_archives(self.left, self.right, details)

    def test_identical_bytes_and_digests(self):
        result = self.compare(self.original)
        self.assertEqual((result["integrity"], result["payload"]), ("match", "match"))
        self.assertEqual(result["left_sha256"], sha256(self.original).hexdigest())
        self.assertEqual(result["right_sha256"], result["left_sha256"])

    def test_repacking_does_not_clear_cli_digest_mismatch(self):
        item = ZipInfo("delivery/item.txt", (2024, 6, 2, 0, 0, 0))
        item.external_attr = (stat.S_IFREG | 0o755) << 16
        repack = archive([(item, b"original"), ("empty/", b"")], ZIP_DEFLATED, comment=b"repack")
        self.right.write_bytes(repack)
        run = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPTS / "sealweft.py", "--json",
             "zip-compare", self.left, self.right],
            cwd=self.base, capture_output=True, timeout=20,
        )
        self.assertEqual(run.returncode, 1, (run.stdout, run.stderr))
        result = json.loads(run.stdout)
        self.assertEqual((result["integrity"], result["payload"]), ("mismatch", "match"))
        self.assertEqual(result["right_sha256"], sha256(repack).hexdigest())
        self.assertEqual(result["authenticity"], "unverified")
        self.assertNotIn(b"item.txt", run.stdout + run.stderr)
        self.assertEqual(set(self.base.iterdir()), {self.left, self.right})

    def test_exact_paths_no_prefix_stripping_and_details_opt_in(self):
        data = archive([("other/item.txt", b"original")])
        result = self.compare(data)
        self.assertEqual(result["payload"], "mismatch")
        self.assertNotIn("item.txt", json.dumps(result))
        detailed = self.compare(data, True)["details"]
        self.assertEqual(detailed["missing"], ["delivery/item.txt"])
        self.assertEqual(detailed["added"], ["other/item.txt"])
        changed = self.compare(archive([("delivery/item.txt", b"modified")]), True)
        self.assertEqual(changed["details"]["changed"], ["delivery/item.txt"])

    def test_streaming_descriptors_unicode_and_multiblock_content(self):
        blob = shake_256(b"synthetic").digest(3 * sw_zip.BLOCK)
        self.left.write_bytes(archive([("Özet.bin", blob), ("done", b"")]))
        data = archive([("done", b""), ("O\u0308zet.bin", blob)], ZIP_DEFLATED, stream=True)
        self.assertEqual(self.compare(data)["payload"], "match")

    def test_unsafe_paths_aliases_and_duplicate_members(self):
        for names in [
            ("../file",), ("/file",), ("a//b",), ("CON.txt",), ("a/./b",),
            ("a", "a"), ("a", "a/b"), ("a/b", "a"), ("A/b", "a/c"), ("a/", "A/"),
            ("Ö", "O\u0308"),
        ]:
            with self.subTest(names=names), warnings.catch_warnings(), self.assertRaises(Problem):
                warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                self.compare(archive([(name, b"") for name in names]))
        # ZipInfo normalizes backslashes on Windows. Set the raw name after encoding.
        with self.assertRaises(Problem):
            self.compare(archive([("a/b", b"")]).replace(b"a/b", b"a\\b"))

    def test_special_members_and_path_override_metadata(self):
        for attrs in (stat.S_IFLNK << 16, stat.S_IFIFO << 16, 0x400, stat.S_IFDIR << 16):
            item = ZipInfo("ordinary")
            item.external_attr = attrs
            with self.subTest(attrs=attrs), self.assertRaises(Problem):
                self.compare(archive([(item, b"data")]))
        item = ZipInfo("ordinary")
        item.extra = struct.pack("<HH", 0x7075, 0)
        with self.assertRaises(Problem):
            self.compare(archive([(item, b"data")]))

    def test_invalid_archive_or_inconsistent_records(self):
        data = self.original
        for bad in (b"", data[:-1], data + b"extra", data.replace(b"original", b"badbytes"),
                    data.replace(b"item.txt", b"name.txt", 1)):
            with self.subTest(length=len(bad)), self.assertRaises(Problem):
                self.compare(bad)

    def test_reject_encryption_unsupported_methods_and_multiple_volumes(self):
        central = self.original.index(b"PK\x01\x02")
        for offsets, value in [((6, central + 8), 1), ((8, central + 10), 12),
                               ((len(self.original) - 18,), 1), ((central + 34,), 1)]:
            data = bytearray(self.original)
            for offset in offsets:
                struct.pack_into("<H", data, offset, value)
            with self.subTest(offsets=offsets), self.assertRaises(Problem):
                self.compare(data)

    def test_incorrect_deflate_length_is_rejected_even_if_prefix_crc_matches(self):
        data = bytearray(archive([("item", b"abcdefgh")], ZIP_DEFLATED))
        central = data.index(b"PK\x01\x02")
        for offset in (14, central + 16):
            struct.pack_into("<I", data, offset, 0)  # CRC of empty bytes
            struct.pack_into("<I", data, offset + 8, 0)
        with self.assertRaises(Problem):
            self.compare(data)

    def test_limits_apply_before_inflation(self):
        data = archive([("first", b"abc"), ("second", b"def")])
        self.left.write_bytes(data)
        for name, threshold in (("MAX_ARCHIVE", len(data) - 1), ("MAX_DIRECTORY", 1),
                                ("MAX_ENTRIES", 1), ("MAX_INFLATED", 5), ("MAX_RATIO", 0)):
            with self.subTest(limit=name), patch.object(sw_zip, name, threshold), \
                    patch.object(sw_zip, "payload_digest") as digest, self.assertRaises(Problem) as caught:
                self.compare(data)
            self.assertEqual(caught.exception.code, "zip_limit")
            digest.assert_not_called()


class ZipLists(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="sealweft-zip-list-")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.bundle = self.base / "transfer.zip"
        self.sums = self.base / "checksums"

    def invoke(self, status, *args):
        run = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPTS / "sealweft.py", "--json",
             "verify-zip", self.bundle, *args],
            cwd=self.base, capture_output=True, timeout=20,
        )
        self.assertEqual(run.returncode, status, (run.stdout, run.stderr))
        self.assertEqual(run.stderr, b"")
        result = json.loads(run.stdout)
        self.assertEqual(result["exit"], status)
        return result

    def test_pinned_members_survive_repacking_without_verifying_archive_bytes(self):
        body = shake_256(b"fixture").digest(sw_zip.BLOCK + 89)
        entries = [("docs/Özet 1.bin", body), ("empty/", b""), ("notes.txt", b"")]
        for flag, digest in (("--sums", sha256), ("--sums512", sha512)):
            listing = (f"{digest(b'').hexdigest()}  notes.txt\r\n"
                       f"{digest(body).hexdigest().upper()} *docs/Özet 1.bin\r\n").encode()
            self.sums.write_bytes(listing)
            pin = sha256(listing).hexdigest()
            measured = set()
            for method in (ZIP_STORED, ZIP_DEFLATED):
                with self.subTest(flag=flag, method=method):
                    data = archive(entries, method, stream=True)
                    self.bundle.write_bytes(data)
                    result = self.invoke(0, flag, self.sums, "--pin", pin)
                    self.assertEqual(result["archive_sha256"], sha256(data).hexdigest())
                    measured.add(result["archive_sha256"])
                    self.assertEqual(result["archive_integrity"], "unverified")
                    self.assertEqual(result["verification_target"], "zip_members")
                    self.assertEqual(result["reference_sha256"], pin)
                    self.assertEqual((result["algorithm"], result["coverage"]), (digest().name, "files_only"))
                    self.assertEqual((result["files"], result["listed_files"]), (2, 2))
                    self.assertEqual((result["outcome"], result["integrity"]), ("verified", "match"))
                    self.assertEqual(set(self.base.iterdir()), {self.bundle, self.sums})
            self.assertEqual(len(measured), 2)
            self.assertEqual(self.invoke(3, flag, self.sums)["outcome"], "unanchored")

    def test_exact_paths_extra_member_and_same_length_edit(self):
        self.bundle.write_bytes(archive([("same", b"OK"), ("header", b"NEW"), ("nested/item", b"A")]))
        listing = b"".join(sha256(data).hexdigest().encode() + b"  " + name + b"\n"
                           for name, data in [(b"same", b"OK"), (b"header", b"OLD"), (b"item", b"A")])
        self.sums.write_bytes(listing)
        args = ["--sums", self.sums]
        for opts in ([], ["--pin", sha256(listing).hexdigest()]):
            result = self.invoke(1, *args, *opts)
            self.assertEqual(result["counts"], {"missing": 1, "added": 1, "changed": 1})
            self.assertNotIn("details", result)
            for name in ("header", "item", "nested", "transfer.zip"):
                self.assertNotIn(name, json.dumps(result))
        self.assertEqual(self.invoke(1, *args, "--details")["details"],
                         {"missing": ["item"], "added": ["nested/item"], "changed": ["header"]})

    def test_bad_reference_stops_before_missing_zip(self):
        first = sha256(b"x").hexdigest().encode() + b"  first\n"
        self.sums.write_bytes(first)
        args = ["--sums", self.sums]
        self.assertEqual(self.invoke(1, *args, "--pin", "0" * 64)["code"], "reference_mismatch")
        self.assertEqual(self.invoke(2, *args, "--sums512", self.sums)["code"], "arguments")
        self.assertEqual(self.invoke(2, *args, "--signature", self.sums)["code"], "signature_options")
        self.assertEqual(self.invoke(2, "--sums512", self.sums)["code"], "invalid_sums")
        self.sums.write_bytes(first + first.replace(b"first", b"FIRST/child"))
        self.assertEqual(self.invoke(2, *args)["code"], "ambiguous_name")

    def test_zip_limits_and_invalid_members_still_block_comparison(self):
        self.sums.write_bytes(sha512(b"A").hexdigest().encode() + b"  first\n")
        for data, code in [
            (b"PK\x05\x06", "invalid_zip"),
            (archive([("first", b"A"), ("../other", b"x")]), "unsupported_name"),
            (archive([("first", b"A"), ("large", bytes(100_000))], ZIP_DEFLATED), "zip_limit"),
        ]:
            with self.subTest(code=code):
                self.bundle.write_bytes(data)
                result = self.invoke(2, "--sums512", self.sums)
                self.assertEqual(result["code"], code)
                self.assertNotIn("integrity", result)
