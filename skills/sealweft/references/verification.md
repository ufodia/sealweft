# Reference and signer checks

Use `sw` below as shorthand for `python -I -B "<skill>/scripts/sealweft.py" --json`. Quotes around paths with spaces matter. Pass arguments directly without interpolating untrusted shell text.

## Download

1. Identify the intended release, platform, architecture and exact filename from the user's request and trusted release information. If the file was renamed, establish its original name before selecting a row. Never guess the closest row.
2. For a direct expected value run `sw check package.bin --sha256 EXPECTED_HEX`. Confirm whether the supplied value came from a trusted release channel. For a companion list use `sw check package.bin --sums SHA256SUMS --entry dist/package.bin`. A matching list alone exits 3. An independently stored hash of the entire list can be supplied as `--pin HEX`.
3. If the publisher requires a signature, identify its actual format first. OpenPGP, Minisign, Sigstore, Authenticode and SSH signatures in other namespaces require their native workflows. Do not reinterpret any of those as a SealWeft signature.
4. If a ZIP's checksum differs and a known earlier copy exists, `sw zip-compare old.zip new.zip` can explain whether file paths and bytes also changed. An equal payload is consistent with repacking. It does not identify the cause. Keep the archive mismatch open until a new independently trusted reference is available.

## One file from a receipt

Use this when someone recovered just one file or renamed a copy. Confirm which original file they intended. Supply the local file separately from the exact, case-sensitive relative path in the original SealWeft receipt. Use forward slashes. A directory or absent row cannot verify a file.

```text
sw check recovered.txt --manifest before.json --entry docs/notes.txt --pin RECEIPT_SHA256
sw check recovered.txt --manifest before.json --entry docs/notes.txt --signature before.sig --public-key signer.pub --fingerprint SHA256:TRUSTED_VALUE
```

The pin and signature, when supplied, cover the complete receipt. The selected path is a lookup key only. The comparison covers the local file's byte count and SHA-256. Report `verification_target=manifest_entry` as a single-file result. With no independent reference a match exits 3. To establish completeness, use `verify FOLDER --manifest before.json` with the required trust options.

## Complete file list

Use this check when the sender meant to deliver precisely the files on the list. Keep metadata and signatures beside the delivery directory. A list or signature stored inside that directory is itself an extra file unless explicitly listed. Never exclude an unexpected file silently.

```text
sw verify delivery --sums SHA256SUMS --pin LIST_SHA256
sw verify delivery --sums512 SHA512SUMS --signature SHA512SUMS.sig --public-key signer.pub --fingerprint SHA256:TRUSTED_VALUE
```

The selected algorithm applies to the file rows. The optional metadata pin remains SHA-256 for either list. SealWeft compares the scanned paths in both directions. A matching first entry cannot clear a missing sibling. `coverage=files_only` excludes empty directories. For a single download from a multi-platform release use `sw check package.bin --sums512 SHA512SUMS --entry dist/package.bin` with the required reference options.

## One ZIP and a separate list

Read the scope of the list first. If the sender names the archive itself, check that row. If the sender lists every file **inside** the archive, verify the members directly. These examples use two different lists and independent pins.

```text
sw check delivery.zip --sums downloads.sha256 --entry delivery.zip --pin DOWNLOAD_LIST_SHA256
sw verify-zip delivery.zip --sums512 members.sha512 --pin MEMBER_LIST_SHA256
```

The second command checks the pin and any requested signature before opening the ZIP. It streams the files without extracting them. Keep all directory prefixes in the reference, including a wrapping folder. A list inside the ZIP counts as a file too. A signed list authenticates only that list.

Report the member counts and trust source. Even on exit 0, `verification_target=zip_members` and `archive_integrity=unverified`. If archive verification was requested, report the first result separately and retain any mismatch. A match without a pin or verified signature returns 3. See [ZIP limits](limits.md#zip-checks).

## Folder handoff

- While the source is still trusted and stationary, run `sw manifest original --out before.json`. Keep the receipt private. Record `manifest_sha256` in a trusted separate record tied to this transfer and date. Creating a receipt after losing the source cannot establish its historical contents.
- For a restore run `sw verify restored --manifest before.json --pin EXPECTED_HEX`. Check all five counts. A rename appears as one missing and one added path. For permitted names, rerun with `--details` and check `truncated`.
- If both original and copy are available, an authorized new receipt from the trusted original can answer whether the two present copies agree. Describe the evidence as a present-time comparison. Never generate the baseline from the copy being tested.

## OpenSSH signatures

The signer uses a dedicated Ed25519 key in their own trusted environment. The signed object is the original receipt or GNU list, byte for byte. The [OpenSSH signature namespace](https://man.openbsd.org/ssh-keygen.1) must be `sealweft-v1`. For interoperability, the signer's own manual operation with a dedicated public key backed by their SSH agent is `ssh-keygen -Y sign -f signer.pub -n sealweft-v1 before.json`. Secret material stays with the signer. The assistant verifies only.

Obtain the complete unpadded `SHA256:…` fingerprint from a pre-established trusted channel. `sw fingerprint signer.pub` displays a candidate for inspection. Never feed that derived value back as if it were independent. Confirm that this signer is still authorized and the reference is for the intended release.

```text
sw verify restored --manifest before.json --signature before.json.sig --public-key signer.pub --fingerprint SHA256:TRUSTED_VALUE
sw check package.bin --sums SHA256SUMS --entry dist/package.bin --signature SHA256SUMS.sig --public-key signer.pub --fingerprint SHA256:TRUSTED_VALUE
```

The verifier creates a temporary allowlist with a single local principal, `sealweft`, restricted by the selected key. This label is unrelated to a login account. It checks the pin before invoking `ssh-keygen -Y verify` on exactly the metadata bytes later parsed. Supplying `--pin` as well requires both checks. `--ssh-keygen` can select a trusted absolute executable. A rejected verification is a stop signal. It may reflect a byte change, wrong namespace, signer mismatch or incompatible verifier. It does not diagnose malicious activity.

## Report examples

- “The two files match the receipt. We have no separate reference for that receipt. Ask the sender for the original receipt digest through your established channel.”
- “The pinned signing key verified the receipt. The restore is missing two files and has one changed file. Keep the original and recopy those items before switching over.”
