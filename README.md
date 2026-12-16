<img src="docs/cover.svg" width="100%" alt="SealWeft checks matched, changed, missing and added files in a handoff.">

[**Türkçe**](README.tr.md) · [Research and design](docs/research.md) · [Agent instructions](skills/sealweft/SKILL.md) · [Checks](https://github.com/ufodia/sealweft/actions/workflows/checks.yml) · [MIT](LICENSE)

# SealWeft

**A local agent skill and command-line tool for downloads, restores and encrypted handoffs.** Compare an entire folder with a trusted receipt, verify the signing key behind that receipt, diagnose ZIP differences or encrypt a file for one confirmed recipient.

A supplier can send a valid signed inventory and still deliver the wrong files. SealWeft reports both findings together.

```text
Receipt signature   Matches the pinned key
Delivery            1 missing · 1 extra · 1 changed
Decision            Hold the transfer and keep the original
```

## Try it in a minute

Use Python 3.11+ from the repository root. Substitute `python3` if necessary. The core uses the standard library. No account or API key is needed.

```sh
python -I -B skills/sealweft/scripts/sealweft.py demo
python -I -B skills/sealweft/scripts/sealweft.py doctor
```

The demo creates and removes a small synthetic delivery. To inspect individual changes yourself, run the **deliberately mismatched** example below. Expect exit **1**. Replace `examples/received` with `examples/original` for exit **0**. Omit `--pin` on the original for exit **3**. This bundled pin is a teaching fixture. Actual trust depends on a separately obtained reference.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json verify examples/received --manifest examples/receipt.json --pin 683034e615ecc165323c656b36f6a63b2db6a7876bf167c696f50e492177cbb1 --details
```

| Sample item | Finding |
|---|---|
| `brief.txt` | Changed from 120 to 125, with the same byte count |
| `summary.txt` | Missing from the delivery |
| `draft.txt` | Unexpected addition |
| `notes.txt` | Unchanged |

## Install the agent skill

From a reviewed checkout, preview then install the 11 skill files. Choose `codex`, `claude` or `both`. The local installer checks the copy, preserves differing installations and performs no downloads.

```sh
git clone https://github.com/ufodia/sealweft.git
cd sealweft
python -I -B tools/install_skill.py --host codex --scope user --dry-run
python -I -B tools/install_skill.py --host codex --scope user
```

User scope targets `~/.agents/skills/sealweft` and/or `~/.claude/skills/sealweft`. Project scope uses the current directory instead of the home directory. Run the installer by absolute path from the intended project for `--scope project`. Refresh skill discovery or open a new session. A manual installation can copy [the complete skill folder](skills/sealweft) to an empty corresponding destination.

> $sealweft Check the restored folder against the signed inventory. I have the sender’s fingerprint from our original agreement. Keep filenames private and tell me whether to keep the old copy.

## Pick a workflow

Use `python -I -B skills/sealweft/scripts/sealweft.py --json` followed by one of these argument lists. Uppercase values are placeholders.

| Question | Arguments | Important distinction |
|---|---|---|
| What did I download? | `hash FILE` or `check FILE --sha256 HEX` | A local measurement alone gives no publisher identity. Direct SHA-512 is also supported. |
| Does this file match a release list? | `check FILE --sums LIST --entry NAME --pin HEX` | The pin covers the **list**. The selected row covers the file. |
| Can I compare this folder after transfer? | `manifest SOURCE --out before.json` | Store the returned manifest digest separately. Keep the receipt outside both trees. |
| Is my restored copy complete? | `verify RESTORE --manifest before.json --pin HEX` | Includes extra files and empty directories. Relative names require `--details`. |
| Were two ZIPs packaged differently? | `zip-compare OLD.zip NEW.zip` | A payload match cannot clear an archive mismatch. No extraction. |
| Can I encrypt this file for one recipient? | `encrypt FILE --recipient-file PUBLIC.txt --pin HEX --out copy.age` | Preserve the original. The recipient must still test recovery. |

**Signing.** On the list and restore workflows, add `--signature SIG --public-key KEY.pub --fingerprint SHA256:…` for a detached Ed25519 signature in the `sealweft-v1` namespace. Use an independent fingerprint. A metadata pin can also be required. See [the exact verification flow](skills/sealweft/references/verification.md). Other signature formats need their own verifier.

**Encryption.** Use [official age v1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0) and a single independently pinned `age1pq1…` public recipient. [Recovery instructions](skills/sealweft/references/encryption.md) keep private operations with the recipient. The CLI never requests a private key or password.

## Automation and limits

| Exit | Meaning |
|---|---|
| `0` | Requested operation completed. Inspect `outcome` and the scope of the result. |
| `1` | Mismatch or rejected verification. Keep the existing copies. |
| `2` | Blocked by input, tool, format or filesystem conditions. |
| `3` | Content matches an unanchored list or receipt. Obtain independent evidence. |

For an automated signed handoff require exit 0, `outcome=verified`, `integrity=match` and `authenticity=pinned_key`. Independently establish the authorized signer, expected release and freshness. Content agreement cannot prove software safety. Review the [format, privacy and filesystem limits](skills/sealweft/references/limits.md) before use. This project has not received an independent cryptographic audit.

Run `python -I -B tools/test.py` for offline synthetic tests. Add `--require-all` for a complete run with `ssh-keygen -Y`, `age` and `age-keygen` v1.4.0 on a trusted PATH. Missing integrations otherwise produce skips. CI provisions pinned age archives only in a temporary runner directory. The skill never installs tools on invocation.
