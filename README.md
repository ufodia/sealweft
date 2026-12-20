<p align="center">
  <img src="docs/studio.svg" width="100%" alt="SealWeft finds a missing file, an unexpected file and a same-size edit in a sample handoff.">
</p>

<p align="center">
  <a href="https://ufodia.github.io/sealweft/">Visual walkthrough</a> ·
  <a href="README.tr.md">Türkçe</a> ·
  <a href="#try-it-in-a-minute">Demo</a> ·
  <a href="#install-the-agent-skill">Install</a> ·
  <a href="docs/research.md">Research</a> ·
  <a href="skills/sealweft/SKILL.md">Agent instructions</a> ·
  <a href="https://github.com/ufodia/sealweft/actions/workflows/checks.yml">Checks</a> ·
  <a href="LICENSE">MIT</a>
</p>

# SealWeft

**The inventory signature checks out. Did the right files arrive?**

SealWeft is a local agent skill and command-line tool. Compare a restored folder with a trusted inventory, check a download, diagnose differences between ZIPs or encrypt a file for one confirmed recipient.

A legitimate signer can send the correct list alongside the wrong files. In the sample delivery, **one file is missing, one is unexpected, and one changed without growing or shrinking**. Keep the original until all three differences are resolved.

```text
$sealweft Check the examples/received folder against examples/receipt.json.
Report only the counts. Explain what the comparison proves and whether
we have independent evidence for the list itself.
```

After cloning, open [site/index.html](site/index.html) in your browser for the local walkthrough.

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

**What if you recovered only the notes?** Check the local copy against one entry in the original receipt. This example exits **0** even though the folder check above exits **1**. If you rename the local copy, keep the original relative path in `--entry`.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json check examples/received/notes.txt --manifest examples/receipt.json --entry notes.txt --pin 683034e615ecc165323c656b36f6a63b2db6a7876bf167c696f50e492177cbb1
```

The pin covers the entire receipt. The [file check](skills/sealweft/references/verification.md#one-file-from-a-receipt) covers only the selected file's size and SHA-256. Keep the rest of the restore open for review.

You can check the same delivery against [a standard SHA512SUMS list](examples/SHA512SUMS). Expect the same three differences. The example pin covers the list bytes with SHA-256. The file rows use SHA-512.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json verify examples/received --sums512 examples/SHA512SUMS --pin d1627a947f96feb6f2a033bf072121a3bbd1e0aa44eeb567ece73c4be7cc0443
```

## Install the agent skill

From a reviewed checkout, preview then install the 11 skill files. Choose `codex`, `claude` or `both`. The local installer checks the copy, preserves differing installations and performs no downloads.

```sh
git clone https://github.com/ufodia/sealweft.git
cd sealweft
python -I -B tools/install_skill.py --host codex --scope user --dry-run
python -I -B tools/install_skill.py --host codex --scope user
```

User scope targets `~/.agents/skills/sealweft` and/or `~/.claude/skills/sealweft`. Project scope uses the current directory instead of the home directory. Run the installer by absolute path from the intended project for `--scope project`. Refresh skill discovery or open a new session. A manual installation can copy [the complete skill folder](skills/sealweft) to an empty corresponding destination.

**Claude Code plugin**

~~~text
/plugin marketplace add ufodia/sealweft
/plugin install sealweft@sealweft
~~~

Invoke `/sealweft:sealweft`. Choose one Claude Code installation method to avoid loading duplicate copies.

To [update the plugin](https://code.claude.com/docs/en/plugins/install), run `claude plugin update sealweft@sealweft` in your terminal, then `/reload-plugins` in the session. This repository uses the Git revision as the plugin version. Claude Code may warn about the omitted version during validation.

> $sealweft Check the restored folder against the signed inventory. I have the sender’s fingerprint from our original agreement. Keep filenames private and tell me whether to keep the old copy.

## Pick a workflow

Use `python -I -B skills/sealweft/scripts/sealweft.py --json` followed by one of these argument lists. Uppercase values are placeholders.

| Question | Arguments | Important distinction |
|---|---|---|
| What did I download? | `hash FILE` or `check FILE --sha256 HEX` | A local measurement alone gives no publisher identity. Direct SHA-512 is also supported. |
| Does this file match a release list? | `check FILE --sums LIST --entry NAME --pin HEX` | The pin covers the **list**. The selected row covers the file. |
| Did the complete file set arrive? | `verify COPY --sums LIST --pin HEX` | Keep the list outside the copy. Use `--sums512` for SHA512SUMS. Empty directories are outside list coverage. |
| Does one ZIP contain the expected files? | `verify-zip delivery.zip --sums512 members.sha512 --pin HEX` | Checks every file against a [separate list](skills/sealweft/references/verification.md#one-zip-and-a-separate-list) without extraction. Verify the ZIP's own digest separately. |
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
