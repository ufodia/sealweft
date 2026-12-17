# Scope and limits

## Local operation

Use trusted Python 3.11+ and a trusted executable search path on a quiet local filesystem. No Python packages are needed. The skill does not send files or query publishers. It cannot control host logging, chat retention, process listings, clipboard history or synchronized storage. Treat file names, manifests, digests and public identifiers as potentially identifying. Choose private storage for working and output directories.

The file checks compare path and handle metadata before and after reading. Tree checks repeat the inventory. These are best-effort change detectors. They neither freeze a changing volume nor protect against an adversary controlling the host or racing filesystem operations. Use a stationary snapshot for active data. Use paths without `..`, symlinks, reparse points, junctions, streams or network aliases. Resolve macOS system path aliases to their physical location first. Local filesystems must support temporary sibling files and no-replace publication (hard links on POSIX, rename on Windows). Abrupt process or power loss may leave temporary files.

The signature and encryption adapters need permission to create and remove private temporary directories for copies of public material. Verification takes read-only access to the delivery. Public identifiers and digests can appear in JSON even without `--details`.

## Receipt v1

- JSON with exact fields `format` (`sealweft/v1`), `directories` (relative paths, parents first) and `files` (rows with `path`, integer `bytes` and lowercase `sha256`). The writer sorts paths, escapes non-ASCII, emits compact JSON with sorted keys and ends with one LF. Pin the exact bytes before parsing. Changing whitespace changes the pin.
- Paths use slash separators and NFC. Comparison retains case, with case-fold collisions rejected inside a single tree. No empty components, hidden control characters, Windows-reserved names or nonportable punctuation. Up to 50,000 total entries, 64 components per path, 4,096 UTF-8 bytes per path and 16 MiB per metadata file. Split large transfers into explicitly scoped subsets with separate references.
- Files, relative paths and empty directories are covered. Permissions, owner, timestamps, hard-link relationships, alternate data streams, metadata forks, extended attributes and bootability are outside the result. Use a separate application restore check where needed.
- GNU lists accept one digest type per list, SHA-256 (`--sums`) or SHA-512 (`--sums512`). Each digest is followed by a space and either a second space or `*`, then an exact relative UTF-8 filename. LF and CRLF are accepted. Blank lines are ignored. No empty lists, escaped names, aliases such as `./`, repeated filenames, comments or mixed formats. Maximum 50,000 rows. Receipt and list paths are comparison data only.
- Folder checks require portable NFC list paths. The tree limits above also count implicit parent directories. A file cannot double as a parent. An exact single-entry check makes no statement about other files in the folder.
- Public OpenSSH key and detached signature files are each limited to 16 KiB. The public age recipient file is limited to 4 KiB.

## ZIP checks

For each archive use a single-volume ZIP32 of at most 128 MiB with up to 10,000 entries, 4 MiB of central directory data, 512 MiB total inflated data and a maximum 200-fold expansion per file. Stored and deflated regular files are supported. Use portable ASCII or UTF-8 names. No extraction, encrypted members, links or nested unpacking. Unsupported or ambiguous inputs stop the check.

Both commands compare NFC relative paths and regular file bytes, including any top-level directory prefix. Explicit directory records, timestamps, permissions, member order and compression choices are outside payload equality. Payload equality cannot establish equivalence for deployment or execution.

- `zip-compare` compares two raw archive digests in `integrity` and reports the file comparison in `payload`.
- `verify-zip` compares the files to a separate list in `integrity`. Its `archive_sha256` is a measurement only. The list cannot attest to the exact archive bytes.
