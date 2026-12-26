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


## Free distribution decision — GitHub Releases (2026-12-26)

Owner decision: use free GitHub Releases now; do not purchase a domain or hosting at this stage. Keep the release-origin configuration abstract so a future owner-controlled HTTPS domain can replace GitHub without changing the app's update-verification contract.

### Required GitHub channel shape

- Fixed public repository: `beheshti2025hesam-prog/btc_tabdeal_public_test`.
- Stable release tags use `hes-android-vMAJOR.MINOR.PATCH`; draft and prerelease releases are ignored.
- Each stable release must contain exactly one uploaded `hes-android-manifest.json` and exactly one uploaded `HES-Android-ARM64-Signed-Release.apk`.
- The Android client queries the public GitHub Releases API (`api.github.com`) and selects the newest published stable release with both expected assets. The manifest asset is fetched from its exact GitHub release URL; the manifest's APK URL must identify the exact expected APK asset in the same tag.
- The manifest signature remains Ed25519 and must be verified by the app-pinned public key before any version, artifact URL, or digest is trusted.
- The signed APK URL must identify an asset in the configured repository and expected release/tag. Keep the SHA-256, package ID, ABI, versionName/versionCode, and installed-certificate checks unchanged.

### Redirect and download security

The Kotlin implementation now resolves release metadata through the fixed public Releases API. Redirects are followed manually with a four-request maximum and HTTPS-only validation. The current exact redirect allowlist is `release-assets.githubusercontent.com`; wildcard suffix matching is not used. If GitHub changes its CDN hostname, the updater fails closed until that exact host is reviewed and added with tests.

- The API response is bounded to 1 MiB; the signed manifest asset is bounded to 256 KiB.
- The initial API host and repository path are fixed in the client. The manifest and APK browser URLs must match the exact repository, stable tag, and asset filenames.
- The APK's GitHub redirect is resolved before the URL is handed to Android DownloadManager. The final CDN query string is treated as an opaque temporary token and is not copied into HES preferences or logs.
- The signed manifest is still verified by Rust Ed25519 before the app trusts its version, digest, or APK URL.
- APK SHA-256, package ID, ARM64 ABI, monotonic versionCode, and installed signer checks remain mandatory before Android's user-confirmed installer is opened.

### Release automation

- Build the production ARM64 Release APK using the already-established Android signing identity; never rotate or regenerate that key for this work.
- Generate the Ed25519 manifest signature in a protected GitHub Actions job. The private Ed25519 key must be read only from a protected Actions secret/environment and must never enter Git, artifacts, logs, or the APK.
- Publish the APK and signed manifest as assets on the fixed stable GitHub Release only after all build/signature checks pass.
- Keep publishing disabled until the owner provisions the Ed25519 private key as a protected secret and the app's reviewed config pins its corresponding public key plus the verified installed APK signer fingerprint.

### Acceptance tests specific to GitHub

- Public release lookup finds only the configured stable tag and exact expected assets.
- Missing, draft, prerelease, wrong-tag, duplicate-name, or malformed assets fail closed.
- Redirect tests cover each observed approved GitHub host, maximum-hop handling, loops, HTTP downgrade, unapproved host, malformed URL, and expired/invalid temporary CDN URL.
- APK download interrupted/retried, digest mismatch, signer mismatch, package/ABI mismatch, and downgrade all fail safely without replacing the installed app or deleting app data.
- Real-device upgrade/cancel/data-preservation testing remains mandatory.

Status: this section is the approved implementation contract only. It does not claim that GitHub Releases publishing, redirect handling, or end-to-end update installation has been implemented or tested.


## GitHub Releases implementation slice — 2026-12-26

Implemented on the isolated follow-up branch:
- Public release discovery for the fixed repository and `hes-android-vX.Y.Z` stable tag convention.
- Exact manifest/APK asset-name, release-state, tag, repository path, and HTTPS URL checks.
- Manual redirect resolution with a four-request cap and exact `release-assets.githubusercontent.com` allowlist; unapproved hosts and HTTP downgrade fail closed.
- Bounded API/manifest responses and APK redirect preflight before DownloadManager.
- Kotlin unit tests for stable-release selection, wrong asset/repository paths, duplicate/missing assets, and redirect host policy.
- Added `apps/hes-client/scripts/create_android_update_manifest.py`: it signs the exact Rust-compatible manifest payload with a 32-byte Ed25519 seed supplied only through a protected environment variable, and refuses to sign unless the derived public key matches the app-pinned public key.
- Added Python tests for manifest signature verification, APK SHA-256, invalid versions/versionCodes, empty artifacts, and key mismatch.
- App configuration now pins the non-secret transport origin `github.com`; the Ed25519 public key and APK signer fingerprint remain empty, intentionally keeping production update checks disabled.

Still not complete:
- Run Android Gradle unit tests and full CI on a CI-enabled PR target.
- Confirm the exact GitHub asset redirect chain with a published HES test release before enabling the channel; the allowlist intentionally supports only the reviewed CDN hostname.
- Added a manual-only publisher scaffold at `.github/workflows/hes-android-github-release.yml`. It builds/signs ARM64 Release, checks the existing APK signer fingerprint, enforces a caller-supplied minimum installed versionCode, requires the app-pinned Ed25519 public key and protected `HES_UPDATE_MANIFEST_SIGNING_KEY_HEX` secret, then creates the stable GitHub Release. It is restricted to manual dispatch from `main` and the `hes-android-release` environment; it has not been run.
- Owner must configure/protect the `hes-android-release` environment and provision the Ed25519 private seed as an environment secret. No secret was created or exposed by this work.
- Capture the installed app's signer fingerprint/versionCode on the physical device, then test upgrade, cancel, interrupted download, integrity failures, and data preservation.
- Do not publish a release or populate production trust anchors until these gates pass.

This implementation slice does not publish an APK, alter the installed app, or make the updater production-ready. The publisher workflow cannot be run until this PR is integrated into the default branch and the owner-controlled public/private Ed25519 trust anchors and versionCode are prepared.
