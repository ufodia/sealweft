#!/usr/bin/env python3
"""SealWeft CLI. Local, explicit inputs and a single machine-readable result."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

# -I removes the working directory and PYTHONPATH. Load only our sibling modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sw_io import Problem, inspect_path, publish, read_small, resolve_tool
import sw_manifest as tree
import sw_age
import sw_sign


class CLI(argparse.ArgumentParser):
    def error(self, message):
        # argparse can echo entire unknown options, which may contain private data.
        raise Problem("arguments", "Check the command and its options with --help.")


def arguments(argv):
    parser = CLI(description="Verify a transfer, compare a digest or encrypt one file locally.",
                 allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="print a single JSON object")
    commands = parser.add_subparsers(dest="cmd", required=True)

    def command(name, help_text, target):
        sub = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        sub.add_argument(target, type=Path)
        return sub

    def lists(group):
        group.add_argument("--sums", type=Path, help="plain GNU SHA256SUMS in UTF-8")
        group.add_argument("--sums512", type=Path, help="plain GNU SHA512SUMS in UTF-8")

    def reference(sub):
        sub.add_argument("--pin", help="independently obtained SHA-256 of the exact metadata bytes")
        sub.add_argument("--signature", type=Path, help="OpenSSH detached signature over the metadata")
        sub.add_argument("--public-key", type=Path, help="one Ed25519 .pub file")
        sub.add_argument("--fingerprint", help="independent SHA256:… OpenSSH fingerprint")
        sub.add_argument("--ssh-keygen", help="absolute path to a trusted ssh-keygen")

    command("hash", "Compute a SHA-256 digest without making a verification claim.", "file")
    sub = command("check", "Compare one file with a digest, a checksum list entry or a receipt entry.", "file")
    source = sub.add_mutually_exclusive_group(required=True)
    source.add_argument("--sha256")
    source.add_argument("--sha512")
    source.add_argument("--manifest", type=Path, help="SealWeft receipt for a single restored file")
    lists(source)
    sub.add_argument("--entry", help="exact relative file path in the list or receipt, including case and / separators")
    reference(sub)

    sub = command("manifest", "Inventory a folder and write a new receipt outside it.", "root")
    sub.add_argument("--out", type=Path, required=True)
    sub = command("verify", "Compare a folder with a receipt or a complete file checksum list.", "root")
    source = sub.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path, help="SealWeft receipt, including empty directories")
    lists(source)
    sub.add_argument("--details", action="store_true", help="include up to 20 relative names per change type")
    reference(sub)

    sub = command("verify-zip", "Check all regular ZIP members against a separate list without extracting.", "archive")
    lists(sub.add_mutually_exclusive_group(required=True))
    sub.add_argument("--details", action="store_true", help="include up to 20 relative names per change type")
    reference(sub)

    sub = command("zip-compare", "Compare two ZIPs and diagnose payload drift without extracting.", "left")
    sub.add_argument("right", type=Path)
    sub.add_argument("--details", action="store_true", help="include up to 20 relative names per change type")

    command("fingerprint", "Display the SHA256 fingerprint of one Ed25519 public key.", "file")
    command("recipient", "Display the SHA-256 pin of one native hybrid age recipient.", "file")
    sub = command("encrypt", "Create a new age file for one independently pinned hybrid recipient.", "file")
    sub.add_argument("--recipient-file", type=Path, required=True)
    sub.add_argument("--pin", required=True, help="expected SHA-256 of the public recipient text")
    sub.add_argument("--out", type=Path, required=True)
    sub.add_argument("--age-bin", help="absolute path to a trusted age executable")
    commands.add_parser("demo", help="exercise a matched, unanchored and changed synthetic transfer")
    commands.add_parser("doctor", help="check availability of optional executables without running them")
    return parser.parse_args(argv)


def full_hex(value: str, length: int) -> str:
    if not re.fullmatch(r"[a-fA-F0-9]{%d}" % length, value):
        raise Problem("invalid_digest", f"Provide exactly {length} hexadecimal digits.")
    return value.lower()


def references(args, data: bytes) -> dict:
    result = {"reference_sha256": sha256(data).hexdigest(), "authenticity": "unverified",
              "anchor": "none"}
    if args.pin is not None:
        if full_hex(args.pin, 64) != result["reference_sha256"]:
            raise Problem("reference_mismatch", "Metadata differs from the supplied pin. File checks stopped.", status=1)
        result["anchor"] = "metadata_digest"
    signature = (args.signature, args.public_key, args.fingerprint)
    if any(v is not None for v in (*signature, args.ssh_keygen)):
        if not all(signature):
            raise Problem("signature_options", "Supply signature, public key and fingerprint together.")
        signer = sw_sign.verify(data, *signature, args.ssh_keygen)
        result.update(authenticity="pinned_key", signer=signer,
                      anchor="signature_and_digest" if args.pin else "signature")
    return result


def verdict(result: dict) -> tuple[int, dict]:
    if result["integrity"] != "match":
        return 1, dict(result, outcome="mismatch", next_step="Keep both copies and review the differences.")
    if result["anchor"] == "none":
        return 3, dict(result, outcome="unanchored",
                       next_step="Obtain a separate reference digest or a trusted signer fingerprint.")
    return 0, dict(result, outcome="verified", scope="Bytes match the supplied reference.")


def read_list(args):
    algorithm = "sha512" if args.sums512 is not None else "sha256"
    data = read_small(args.sums512 or args.sums, tree.MAX_METADATA)
    return algorithm, data, references(args, data)


def read_manifest(args):
    data = read_small(args.manifest, tree.MAX_METADATA)
    trust = references(args, data)
    return tree.parse(data), trust


def check(args):
    if args.manifest is not None or args.sums is not None or args.sums512 is not None:
        if not args.entry:
            raise Problem("missing_entry", "Specify the exact listed filename with --entry.")
        if args.manifest is not None:
            wanted, trust = read_manifest(args)
            status, result = verdict(dict(trust, **tree.compare_entry(args.file, wanted, args.entry)))
            result.update(verification_target="manifest_entry",
                          scope="One file's size and SHA-256 only. No other files or directories were checked.")
            return status, result
        algorithm, data, result = read_list(args)
        expected = tree.select_sum(data, args.entry, algorithm)
    else:
        if any(v is not None for v in (args.entry, args.signature, args.public_key,
                                       args.fingerprint, args.ssh_keygen, args.pin)):
            raise Problem("unexpected_options", "Metadata options require --manifest, --sums or --sums512.")
        algorithm = "sha256" if args.sha256 is not None else "sha512"
        expected = full_hex(getattr(args, algorithm), 64 if algorithm == "sha256" else 128)
        result = {"anchor": "supplied_digest", "authenticity": "unverified"}
    actual = tree.digest(args.file, algorithm)
    return verdict(dict(result, algorithm=algorithm, observed=actual,
                        integrity="match" if actual == expected else "mismatch"))


def manifest(root: Path, out: Path) -> dict:
    # Reject aliases before resolving anything, including a pre-existing output.
    inspect_path(root)
    inspect_path(out.parent)
    if out.parent.resolve().is_relative_to(root.resolve()):
        raise Problem("inside_tree", "Write the manifest outside the measured directory.")
    obj = tree.inventory(root)
    data = tree.encode(obj)
    with publish(out) as stream:
        stream.write(data)
    return {"outcome": "created", "files": len(obj["files"]), "directories": len(obj["directories"]),
            "manifest_sha256": sha256(data).hexdigest(), "authenticity": "unverified",
            "next_step": "Keep this pin separately. The manifest contains relative names and digests."}


def verify(args):
    if args.manifest is None:
        algorithm, data, trust = read_list(args)
        return verdict(dict(trust, **tree.compare_sums(args.root, data, algorithm, args.details)))
    wanted, trust = read_manifest(args)
    actual = tree.inventory(args.root)
    return verdict(dict(trust, files=len(actual["files"]), directories=len(actual["directories"]),
                        **tree.compare(wanted, actual, args.details)))


def verify_zip(args):
    from sw_zip import inventory
    algorithm, data, trust = read_list(args)
    expected = tree.portable_sums(data, algorithm)
    archive_sha256, payload = inventory(args.archive, algorithm)
    comparison = tree.report_sums(expected, payload["files"], algorithm, args.details)
    status, result = verdict(dict(trust, **comparison))
    result.update(verification_target="zip_members", archive_sha256=archive_sha256, archive_integrity="unverified",
                  scope="Integrity covers regular ZIP member paths and bytes only. Check the archive digest separately.")
    if status == 1:
        result["next_step"] = "Keep the archive and reference. Review the member differences."
    return status, result


def demo():
    with TemporaryDirectory(prefix="sealweft-demo-") as folder:
        temp = Path(folder).resolve()
        root = temp / "delivery"
        root.mkdir()
        (root / "notes.txt").write_bytes(b"version A")
        (root / "photo.txt").write_bytes(b"example")
        receipt = temp / "manifest.json"
        pin = manifest(root, receipt)["manifest_sha256"]
        base = ["verify", str(root), "--manifest", str(receipt)]
        anchored = arguments([*base, "--pin", pin])
        unsigned = verify(arguments(base))[0]
        expected = verify(anchored)[0]
        (root / "notes.txt").write_bytes(b"version B")
        (root / "photo.txt").unlink()
        (root / "added.txt").write_bytes(b"extra")
        changed, diff = verify(anchored)
        if (unsigned, expected, changed) != (3, 0, 1) or any(
                diff["counts"][k] != 1 for k in ("missing", "added", "changed")):
            raise Problem("demo_failed", "The synthetic checks did not produce the expected outcomes.")
        return {"outcome": "passed", "synthetic": True, "unanchored_exit": unsigned,
                "pinned_exit": expected, "modified_exit": changed, "counts": diff["counts"]}


def run(args):
    match args.cmd:
        case "check":
            return check(args)
        case "verify":
            return verify(args)
        case "verify-zip":
            return verify_zip(args)
        case "manifest":
            return 0, manifest(args.root, args.out)
        case "zip-compare":
            from sw_zip import compare_archives
            result = compare_archives(args.left, args.right, args.details)
            mismatch = result["integrity"] != "match"
            return int(mismatch), dict(
                result, outcome="mismatch" if mismatch else "identical", authenticity="unverified",
                scope="Payload covers regular file paths and bytes only. Use the publisher's exact archive digest.",
            )
        case "hash":
            return 0, {"outcome": "measured", "sha256": tree.digest(args.file)}
        case "fingerprint":
            return 0, {"outcome": "measured", "fingerprint": sw_sign.fingerprint(args.file)}
        case "recipient":
            return 0, {"outcome": "measured", **sw_age.recipient(args.file)}
        case "encrypt":
            data = sw_age.encrypt(args.file, args.recipient_file, args.pin, args.out, args.age_bin)
            return 0, {"outcome": "created", "recovery": "untested", **data}
        case "demo":
            return 0, demo()
        case "doctor":
            found = {}
            for tool in ("ssh-keygen", "age"):
                try:
                    resolve_tool(tool, None)
                    found[tool] = "found"
                except Problem:
                    found[tool] = "absent"
            return 0, {"outcome": "inventory", "python": sys.version.split()[0],
                       "core": "available", "optional_executables": found, "versions_checked": False}


def main(argv):
    try:
        status, result = run(arguments(argv))
    except Problem as exc:
        status = exc.status
        result = {"outcome": "mismatch" if status == 1 else "blocked", "code": exc.code,
                  "message": str(exc)}
    except (OSError, RuntimeError, ValueError, OverflowError):
        status = 2
        result = {"outcome": "blocked", "code": "local_io",
                  "message": "Check file access, free space, path and filesystem support."}
    result["exit"] = status
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    else:
        labels = {"zip_members": "ZIP MEMBERS | ", "manifest_entry": "ONE FILE | "}
        label = labels.get(result.get("verification_target"), "")
        print("SealWeft | " + label + result["outcome"].upper())
        for key, value in result.items():
            if key not in {"exit", "outcome"}:
                shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=True)
                print(f"  {key.replace('_', ' '):<20} {shown}")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
