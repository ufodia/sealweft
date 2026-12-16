# One-recipient encryption

Use for an explicit request to create one encrypted file. The original remains in place. Keep signing, key generation, decryption and recovery under the user's control.

1. Check the input, a *new* destination ending in `.age` and a trusted installation of [age v1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0). The wrapper tests the version string and expected format. Install provenance is the operator's responsibility. If needed, pass `--age-bin` with an absolute trusted program path. Never select a binary provided with an untrusted delivery.
2. Obtain one public hybrid recipient in a local text file. The entire trimmed text must be a single native `age1pq1…` recipient, with no comments. No plugins, passwords, legacy recipients, additional recipients or private identities. Do not ask the user to paste a key into chat.
3. Obtain the expected 64-digit SHA-256 from the recipient via an authenticated separate channel. The recipient computes it over the ASCII public string with surrounding spaces, tabs, CR and LF removed. The `recipient` command displays a candidate and checks only the shape. Its value on an untrusted delivery cannot authenticate itself. Stop if the independent value is missing or differs.
4. Run with the agreed paths and independent pin. Replacing the output or removing the original requires a separate decision outside this workflow.

```text
python -I -B "<skill>/scripts/sealweft.py" --json recipient recipient.txt
python -I -B "<skill>/scripts/sealweft.py" --json encrypt report.pdf --recipient-file recipient.txt --pin EXPECTED_HEX --out report.pdf.age
```

The pinned public text is snapshotted before passing it to age. The wrapper uses the tool's standard input and output, checks the resulting header and length, computes a ciphertext digest and publishes only a complete new output. The actual recipient decoding and cryptography belong to age. Independent encryption runs normally yield different ciphertext.

## Recovery

Report `ciphertext_bytes` and `ciphertext_sha256` when appropriate. State that recovery has not been tested. The output alone gives no sender authentication, backup guarantee or assurance that the intended person still holds a working key. The filename and approximate size can also reveal information.

Before depending on the encrypted copy, the recipient should restore to a fresh private location with their own trusted [age tool](https://github.com/FiloSottile/age/blob/main/doc/age.1.ronn) outside the assistant, then compare the restored bytes against a separately retained original digest. Keep the source and the prior backup throughout. If a run fails, check storage, the version and the independently supplied recipient. Never fall back to sending plaintext.
