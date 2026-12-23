# HES Android Background Update Contract v1

Status: implementation required; this document is an acceptance contract, not evidence that updates are implemented.

## Goal

The Android ARM64 client must discover and download approved HES APK updates in the background. The user must not need to visit a website or manually search for a new build. Android must remain in control of installation: when the package is ready, the app presents a clear notification/prompt and the user confirms installation.

## Platform decision

- Do not use `tauri-plugin-updater` for Android. The official Tauri updater plugin does not support Android installation.
- Use an Android-native background download mechanism (prefer Android DownloadManager or WorkManager, selected after a small device-tested spike).
- Use Android's package installer intent for the final install step. Do not claim or attempt silent self-installation on ordinary unmanaged devices.
- Desktop updater behavior, if added later, must be independently configured and must not be presented as Android support.

## Required update flow

1. Check for an update on app launch and on a bounded periodic schedule when network is available.
2. Fetch update metadata only over HTTPS from an explicitly allowlisted release origin.
3. Compare semantic version and Android versionCode; reject malformed versions, downgrade attempts, wrong package IDs, wrong ABI, and unsupported release channels.
4. Download the APK in the background using the Android OS download facility. The UI must remain usable.
5. Verify the completed file before offering installation:
   - expected package ID is `com.hes.tradeagent`;
   - target ABI is ARM64;
   - versionCode is strictly greater than the installed version;
   - SHA-256 matches the signed release manifest;
   - APK signing certificate matches the currently installed trusted release certificate.
6. Keep the current installed app and its private data intact until the user accepts the Android package-installer flow.
7. Show release version, concise notes, download status, file verification status, and an explicit Install action.
8. If download, verification, or installation handoff fails, retain the current installed app and report a recoverable error. Never delete user settings or credentials as part of an update.
9. Do not auto-install, request broad storage access, collect exchange credentials, or add trading/order permissions.

## Release integrity

- Debug APKs are not update-channel releases.
- Updates must be signed with the same protected Android release signing identity as the installed production APK. A changed signing identity is a hard failure, not a warning.
- The release manifest must be authenticated (for example, signed metadata or a trusted release channel) and must include version, versionCode, package ID, ABI, HTTPS artifact URL, SHA-256, release notes, and publication time.
- The private signing key must never be committed to the repository or included in build artifacts/logs.
- Keep the latest known-good release artifact available. Server-side channel rollback may stop further rollout; Android does not generally permit a normal in-place downgrade to a lower versionCode, so do not claim automatic device rollback.

## Tests and acceptance gates

- Unit tests: semantic-version ordering, versionCode monotonicity, manifest schema, HTTPS-origin allowlist, package/ABI mismatch, digest mismatch, signing-certificate mismatch, interrupted/duplicate downloads, and no-update behavior.
- Android integration tests: background download while app is backgrounded, network loss/retry, notification delivery, completed-download verification, installer handoff, user cancellation, app data/settings preservation, and upgrade over an already installed signed build.
- Device test: at least one real ARM64 Android device; emulator-only evidence is insufficient for final acceptance.
- CI must build a signed Release APK only when protected signing secrets are available; otherwise build/test unsigned or debug artifacts without publishing them as releases.
- Final acceptance requires the exact APK artifact, SHA-256, signing-certificate fingerprint, version/versionCode, CI result, and real-device test record.

## Existing HES boundaries

- PR #663 remains open and Draft; no merge.
- Preserve the current dashboard appearance and all existing client security boundaries.
- Do not change VPS services, Tailscale Serve/Funnel state, gateway deployment, trading processes, order routes, Risk Gate, or live trading.
- A successful CI build is not equivalent to real-device acceptance.


## Implementation checkpoint — 2026-12-23 (in progress)

The first native implementation slice is now on the isolated branch `feat/hes-android-kotlin-updater-v1-20261223`:

- A standalone Tauri plugin crate, `plugins/tauri-plugin-hes-updater`, contains the Kotlin Android module and Rust command bridge; the client registers it as `hes-updater`.
- Android `DownloadManager` performs the APK transfer outside the WebView process and shows the OS download-complete notification. The APK is stored in the app-specific external-files directory; no broad storage permission is requested.
- The Rust command verifies the Ed25519-signed manifest with the app-pinned public key before sending release metadata to Kotlin.
- Kotlin checks the pinned HTTPS release host, package ID, ARM64 ABI, monotonically increasing installed `versionCode`, APK SHA-256, APK package identity, and signing-certificate fingerprint. The candidate signer must match both the configured trusted fingerprint and the installed app signer.
- The install command re-verifies the artifact and uses Android `PackageInstaller`; the app only opens this flow after an explicit local-app Install action, and Android retains the final user confirmation.
- Updater commands are restricted to the bundled local bootstrap capability and reject calls from the remote dashboard origin.

### Fail-closed configuration and remaining gates

The `hes-updater` configuration currently contains empty values for `releaseHost`, `manifestPublicKeyHex`, and `trustedSignerSha256`. This is intentional: the production release origin and permanent signing identities have not yet been provisioned. The updater refuses to download or install while any of these trust anchors is missing.

The local bootstrap now checks the pinned release manifest on Android startup before auto-connecting; it pauses auto-navigation when a verified APK is ready and presents an explicit Install action. The app depends on the standalone plugin crate, so updater logic and its permissions are not embedded into the client shell. Manifest retrieval uses the fixed path `/android/stable/manifest.json`, HTTPS only, no redirects, bounded timeouts, and a 256 KiB response limit. The current native download is resumed/status-checked on later launches.

Still incomplete: periodic scheduled checks independent of app launch, production release publishing, permanent signing-key setup, CI/device test evidence, and a real-device upgrade test. The three trust anchors remain intentionally empty, so the update channel is disabled until owner-controlled release infrastructure and keys are provisioned. Do not describe the updater as production-ready. Next gates: complete CI build/test, provision the owner-controlled public trust anchors, then test upgrade/cancel/failure/data-preservation on a physical ARM64 device. No merge, VPS deployment, or trading/order changes are part of this work.

## Ed25519 manifest-authentication implementation boundary

The Rust client now has a pure verification primitive for a `SignedUpdateManifest` envelope:
- `manifest` contains the typed update metadata.
- `signature_hex` is an Ed25519 signature encoded as 128 hexadecimal characters.
- The signature covers the deterministic `serde_json` serialization of the typed `UpdateManifest` struct (field order is the Rust struct declaration order).
- Verification uses a 32-byte public key supplied by the caller; the key must be pinned in reviewed application configuration and must never be accepted from the downloaded envelope.
- The Rust envelope keeps its manifest and signature fields private. Its `verify(trusted_public_key)` method returns the typed manifest only after strict signature verification succeeds; callers cannot extract the metadata through the public API first.
- The signed metadata must be verified before validating or acting on its version, URL, or SHA-256 fields.

This is a tested cryptographic primitive, not yet a complete update channel. The production public key and release origin are intentionally unset pending owner-controlled key generation and release infrastructure. No private key belongs in Git, CI logs, or APK contents. The Android app does not yet fetch this envelope, schedule downloads, verify the installed APK signing certificate, or hand off installation to Android.

## Optional Android biometric app lock — 2026-12-23

An optional local app-lock capability is implemented in the Android bootstrap. It is separate from HES server authentication and does not change the remote dashboard or trading authorization.

- AndroidX BiometricPrompt is used for strong biometric authentication. On Android 11+, the system device credential is also allowed as a recovery fallback; on older supported Android versions the prompt uses strong biometrics.
- The owner explicitly enables the feature from the local bootstrap. Enabling and disabling both require a successful system authentication prompt.
- When enabled, the next app launch shows a local lock screen. The bootstrap does not auto-connect to the saved HES server until authentication succeeds.
- The native plugin stores only a boolean preference (biometric_lock_enabled) in app-private SharedPreferences. It does not read, store, export, or process fingerprint templates or biometric data.
- The preference is expected to survive an in-place APK update because Android preserves app-private data for same-package, same-signer updates. A one-time signer migration remains subject to the separate migration/data-preservation gates above.
- If the phone has no supported enrolled biometric or secure device credential, the feature cannot be enabled. If the native biometric bridge fails while a lock is enabled, the app fails closed and does not auto-connect.
- The feature is opt-in and disabled by default. It is a local access barrier, not a substitute for server-side authentication, device encryption, or Android's own lock screen.
- The feature has not yet passed CI or physical-device acceptance at the time this checkpoint was written. Required device checks: enable/disable, fingerprint success/failure, device-credential fallback, cold restart lock, no auto-connect before unlock, correct unlock continuation, and preservation of the setting over a signed in-place update.

No biometric permission is requested at Android runtime and no trading, order, VPS, server, or Risk Gate behavior is changed.
