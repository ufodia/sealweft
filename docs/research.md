# Why a local handoff verifier?

**Research and build plan · 16 December 2026** · [Türkçe kullanım](../README.tr.md) · [Runnable example](../examples)

Bir alıcıya dosya teslim ederken üç farklı karar veriyoruz. Elimdeki kopya aslıyla aynı mı? Karşılaştırdığım listeye güvenebilir miyim? Şifrelenen kopyayı doğru kişi geri açabilir mi? SealWeft her sorunun kanıtını ayrı tutar. Özellikle ilk iki sorunun yanıtı birbirinden farklı çıkabilir.

## Demand signals

The [age release discussion](https://news.ycombinator.com/item?id=28435613) had 494 points and 88 comments. A separate [Git archive checksum discussion](https://news.ycombinator.com/item?id=34586917) had 245 points and 240 comments. These are historical observations from 2021 and 2023. [GitHub's archive guidance](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives) explains why identical source content can yield different compressed bytes. That makes “what changed?” a useful follow-up to a failed digest.

We also looked at [trending agent skills](https://www.skills.sh/trending) and concrete signing workflows. We found no comparable evidence of viral adoption for an individual cryptography skill. Repository stars below are a point-in-time GitHub API snapshot for the **entire repository**. They indicate attention and were used for discovery only. They establish neither safety nor individual skill usage.

| Project or skill | Stars | Useful precedent | Design decision |
|---|---:|---|---|
| [rclone check](https://rclone.org/commands/rclone_check/) · [repository](https://github.com/rclone/rclone) | 61,717 | Two-way comparison and distinct reports | Catch extras, same-length changes and empty directory drift after a restore. |
| [Signed audit trails recipe](https://github.com/wshobson/agents/blob/main/plugins/signed-audit-trails/skills/signed-audit-trails-recipe/SKILL.md) | 43,752 | Offline evidence and verification | Give every operation a machine-readable verdict without adding persistent hooks. |
| [age](https://github.com/FiloSottile/age/releases/tag/v1.4.0) | 24,918 | Native hybrid file encryption | Require one independent recipient pin and a fresh destination. Test recovery with disposable keys. |
| [Cosign](https://github.com/sigstore/cosign) | 6,529 | Artifact verification tied to signing identity | Keep identity evidence separate from the byte comparison. Leave Sigstore bundles to Cosign. |
| [NVIDIA skill signing](https://github.com/NVIDIA/skills/blob/main/docs/signing-agent-skills.mdx) | 4,468 | Detached OMS proofs across a whole skill directory | Include supporting scripts and references in the tree. SealWeft uses a separate manifest and OpenSSH, with no OMS interoperability claim. |
| [Minisign](https://github.com/jedisct1/minisign) | 2,991 | Focused public-key verification | Require one pinned key and explicit format. Leave Minisign files to Minisign. |
| [Harness verify-sign](https://github.com/harness/harness-skills/blob/main/skills/security/verify-sign/SKILL.md) | 144 | Cosign checks in an existing pipeline | Make a local decision usable from CI with no account, registry or service required at runtime. |

## Plan and acceptance criteria

1. **Separate the reference from the file.** [Debian's verification guide](https://www.debian.org/CD/verify) illustrates the signed-list pattern using OpenPGP. For our own transfers use [OpenSSH file signatures](https://man.openbsd.org/ssh-keygen.1) over exact metadata bytes. A matching unsigned companion list without a pin must exit 3. A trusted signature and a changed payload must still exit 1. See [signature tests](../tests/test_sign.py).
2. **Make discrepancies actionable.** Generate a portable receipt from the trusted source. Compare exact paths and bytes, including same-size edits. Keep file names out of default reports. Test the [sample handoff](../tests/test_boundaries.py) and [invalid receipts](../tests/test_cli.py).
3. **Explain repacks conservatively.** Add a bounded, non-extracting ZIP diagnostic. Recompression with identical files must preserve a failed raw checksum verdict. See [ZIP cases](../tests/test_zip.py).
4. **Make wrong-recipient and overwrite mistakes harder.** The [age manual](https://github.com/FiloSottile/age/blob/main/doc/age.1.ronn) describes output handling and recipient behavior. Pass one pinned public recipient, stage output privately and publish only after completion. Check real restores and a different recipient in [encryption tests](../tests/test_age.py).
5. **Deliver a portable skill.** Test dry runs, duplicate installation and preservation of a local edit for [both supported hosts](../tests/test_install.py). Use [CI](../.github/workflows/checks.yml) to test the published examples with all optional integrations enabled.

## Complete deliveries from standard lists

The [AIWG integrity-verification skill](https://github.com/jmagly/aiwg/blob/12e72c9c1b09203ad6143980ab8f5b0cc6c1c130/agentic/code/frameworks/media-curator/skills/integrity-verification/SKILL.md) ([MIT](https://github.com/jmagly/aiwg/blob/12e72c9c1b09203ad6143980ab8f5b0cc6c1c130/LICENSE)) illustrates checking every file against a list. [Debian's installation guide](https://www.debian.org/releases/stable/amd64/ch04s07.en.html) documents both SHA256SUMS and SHA512SUMS. SealWeft independently implements two-way file comparison using plain lists. The reference is checked before the directory is read. No external scripts, embedded header conventions or additional signature formats are required. The [example](../examples/SHA512SUMS) keeps one matching row while three discrepancies remain in the delivery.

## One archive, two checks

The [F´ handoff workflow](https://github.com/nasa/fprime/blob/85508948fe9a7763b9dabfde9aa472d6f7ad2ac1/.claude/skills/fprime-run-for-record/SKILL.md#L65-L68) ([Apache-2.0](https://github.com/nasa/fprime/blob/85508948fe9a7763b9dabfde9aa472d6f7ad2ac1/LICENSE.txt)) checks the archive and the files inside it separately. SealWeft implements this distinction independently with its existing bounded ZIP reader and external GNU checksum lists. Repacking the same files can change the archive hash while every member still matches. The tests exercise both storage methods, a signed list and a same-length edit.

## Limits of the evidence

The automated suite uses synthetic data. It does not test user backups, key custody, real signer authorization, business retention rules or host integrity. The code has no independent cryptographic audit. No new cipher, signature algorithm or key-management service is introduced.
