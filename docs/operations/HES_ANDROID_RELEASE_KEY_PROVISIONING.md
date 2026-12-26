# HES Android Release Key Provisioning

Status: owner-controlled setup guide. No production key is generated, stored, or published by this document.

## Trust model

HES Android updates require three independent values:

1. `releaseHost`: currently pinned to `github.com` in the app configuration.
2. `manifestPublicKeyHex`: the 32-byte Ed25519 public key pinned in the reviewed app configuration.
3. `trustedSignerSha256`: the SHA-256 certificate fingerprint of the already-installed Android APK signer.

The matching Ed25519 private seed belongs only in the protected GitHub Actions environment secret `HES_UPDATE_MANIFEST_SIGNING_KEY_HEX`. It must never be committed, added to an artifact, pasted into an issue/PR, or printed in CI logs.

The Android APK signing key is a separate existing key. Do not regenerate or rotate it for updater setup.

## Step 1 — Generate the Ed25519 key pair on the owner's trusted computer

Use a trusted, malware-free computer with Python and the `cryptography` package. Run this in a private directory, not inside the repository:

```bash
umask 077
python3 -m pip install --user cryptography
python3 - <<'PY'
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

key = Ed25519PrivateKey.generate()
seed = key.private_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PrivateFormat.Raw,
    encryption_algorithm=serialization.NoEncryption(),
)
public = key.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)
Path("HES_UPDATE_MANIFEST_SIGNING_KEY_HEX.txt").write_text(seed.hex() + "\\n")
Path("HES_UPDATE_MANIFEST_PUBLIC_KEY_HEX.txt").write_text(public.hex() + "\\n")
Path("HES_UPDATE_MANIFEST_SIGNING_KEY_HEX.txt").chmod(0o600)
Path("HES_UPDATE_MANIFEST_PUBLIC_KEY_HEX.txt").chmod(0o600)
print("Public key (safe to pin in reviewed app config):")
print(public.hex())
print("Private seed saved to HES_UPDATE_MANIFEST_SIGNING_KEY_HEX.txt; do not share or commit it.")
PY
```

Only the public key may be shared for review. Keep the private seed file private until it has been added to the GitHub environment secret. Prefer a password manager or encrypted offline storage for a backup; do not put it in cloud-synced plain text.

## Step 2 — Pin the public key in app configuration

A reviewed code change must set:

- `plugins.hes-updater.releaseHost = "github.com"`
- `plugins.hes-updater.manifestPublicKeyHex = <the generated 64-character public hex>`
- `plugins.hes-updater.trustedSignerSha256 = <verified installed APK signer fingerprint, 64 hex characters>`

Do not infer the installed signer fingerprint from a different APK or from a remembered value. Capture it from the exact installed package or its exact verified release artifact first. The updater intentionally fails closed while either trust anchor is empty.

## Step 3 — Add the private seed to GitHub Actions environment

In the repository settings, create/protect the environment named `hes-android-release`. Restrict who can deploy to it and enable required reviewers if available.

Add an environment secret with the exact name:

`HES_UPDATE_MANIFEST_SIGNING_KEY_HEX`

Its value is the 64-character private seed from the private file. Do not add it as a repository variable, workflow input, commit, issue comment, or ordinary Actions variable. Never paste the private seed into ChatGPT or a pull request.

After confirming the environment secret exists, securely remove the temporary plaintext file from the working directory and retain only an encrypted backup under owner control.

## Step 4 — Capture the installed app version before publishing

On the physical Android device, record the installed package versionName, versionCode, and signer certificate SHA-256 for package `com.hes.tradeagent`. The first release must have a strictly greater versionCode than the installed package and a stable semantic version greater than the installed versionName.

Do not infer either installed version value. The manual publisher requires both the exact captured `versionCode` and stable `versionName` as inputs, and rejects a release unless both the numeric versionCode and semantic versionName are strictly newer.

## Step 5 — Release gate

The manual publisher workflow is intentionally restricted to the default `main` branch. It cannot be run from this Draft PR branch. Do not merge this PR just to test publishing.

Before any production release:
- review and merge the updater implementation only after owner approval;
- verify the pinned public key and installed signer fingerprint;
- verify the protected environment and secret;
- select a version/versionCode newer than the actual installed app;
- inspect the exact signed APK and generated manifest;
- publish only after the release build and signing checks pass.

After publishing, test on the existing physical device: check, download, digest/signature/package/ABI verification, Android install prompt, cancel, retry, and successful in-place update with app data preserved. Do not uninstall the existing app as part of this test.

## Current known state (2026-12-26)

- The GitHub Releases updater implementation is on PR #771, still Draft and unmerged.
- CI for commit `e7529ab9bee029155dcd5f6a1ea2fe0478107098` passed the Android, Rust, Windows, macOS, full-repository regression, and dashboard smoke workflows.
- `releaseHost` is pinned to `github.com`; the public Ed25519 key and trusted APK signer fingerprint remain intentionally empty.
- No production release has been published, no private manifest key has been provisioned, and no physical-device update has been performed.
- GitHub Actions environment secrets cannot be created through the currently connected GitHub actions; this remains an explicit owner action.
