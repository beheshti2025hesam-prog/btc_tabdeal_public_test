# HES Update and Release Governance v1

Status: mandatory release contract; stable release is gated on signing-key custody and device acceptance tests.

## Non-negotiable identity
- Android application ID remains com.hes.tradeagent.
- Tauri bundle identifier remains com.hes.tradeagent.
- Android signing certificate and Tauri updater public key are immutable after the first stable release.
- Never publish a stable release signed with a debug key or an ephemeral CI-generated key.
- Never commit private keys, passwords, signing files, tokens, or generated secrets.

## Key custody
- Generate the Android release keystore once, encrypt it at rest, back it up in two controlled locations, and record its SHA-256 certificate fingerprint in release evidence.
- Store the Tauri updater private key only in the approved secret manager; pin the matching public key in app configuration.
- GitHub Actions receives signing material only through repository/environment secrets. Never echo secrets or upload them as artifacts.
- Key rotation is a documented migration, not an ordinary release task. Loss of the Android signing key can prevent in-place updates; loss of updater private key requires an explicit updater-key rotation plan.

## Release pipeline
1. Build from a reviewed immutable commit SHA; no floating source refs for release inputs.
2. Run unit, integration, localization, URL-policy, logout/back-stack, and platform build tests.
3. Build Android release APK/AAB with the permanent Android key; verify package ID, strictly increasing versionCode, signer fingerprint, ABI, and APK signature.
4. Build desktop bundles with Tauri updater signing; verify update manifest signatures and platform artifacts.
5. Generate SHA-256 checksums, provenance manifest, source commit, toolchain versions, and test evidence.
6. Publish only after all required checks pass; artifacts are immutable and versioned.
7. Clients reject downgrade, wrong package identity, invalid signature, and incomplete downloads.
8. Keep the previous known-good release available; rollback is an explicit higher version, never a lower version number.

## Android update UX
- Android package updates preserve app data only when package ID and signing certificate match.
- Download may happen in background; Android may require user confirmation to install an APK outside a managed store.
- Do not promise silent installation on ordinary Android devices.
- If installation is blocked, retain the current app and provide a clear retry action.
- A one-time migration install may be necessary if earlier APKs used a different signer. Verify the installed certificate before promising an in-place upgrade.

## Tauri desktop update UX
- Use the official Tauri v2 updater on supported desktop targets with signed metadata and platform-specific installers.
- Do not assume the desktop updater supports Android; Android uses native package installation.
- Check at launch and periodically with bounded backoff; download in background, verify signature, prompt/restart only when safe.
- Defer updates during active orders or other critical operations.

## Compatibility and anti-regression
- Version numbers are monotonic; Android versionCode strictly increases.
- CI blocks release if identifiers change, release secrets are absent, signature verification fails, or a downgrade is attempted.
- Maintain a machine-readable release ledger: version, commit SHA, package IDs, signer fingerprints, updater-key ID, artifact SHA-256, CI run, and acceptance evidence.
- Every release must pass upgrade-from-previous-stable and preserve-settings/session tests on a real device.
- Rollback is a forward hotfix based on the last known-good source state; never force-install a lower Android versionCode.
- Do not lock a stable baseline until the first signed release, real-device upgrade test, and recovery test pass.

## Current gate
The repository currently has an Android debug build workflow and no committed Cargo lockfile for the Tauri client. The first stable signed release is NOT ready. Repository/environment secrets and real-device signing/upgrade verification are external prerequisites and must be confirmed, not assumed.
