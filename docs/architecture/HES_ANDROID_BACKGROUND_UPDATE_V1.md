# HES Android Background Update Contract v1

Status: implementation in progress; native startup-check, verified-download, and explicit Android installer handoff are implemented. Production update-channel acceptance remains blocked by intentionally empty trust anchors and outstanding release/device gates.

## Goal

The Android ARM64 client must discover and download approved HES APK updates in the background. The user must not need to visit a website or manually search for a new build. Android must remain in control of installation: when the package is ready, the app presents a clear notification/prompt and the user confirms installation.

## Platform decision

- Do not use `tauri-plugin-updater` for Android. The official Tauri updater plugin does not support Android installation.
- Use Android `DownloadManager` for APK transfer, WorkManager for independent periodic checks, and Android `PackageInstaller` for the user-confirmed in-place update handoff.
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

- PR #742 remains open and Draft; no merge.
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

A WorkManager periodic worker is now implemented: it schedules a unique 12-hour network-connected check, persists across app process restarts/reboots through WorkManager, fetches the fixed HTTPS manifest, verifies the Ed25519 signature using the configured pinned public key, validates package/ABI/versionCode/URL/digest metadata and installed signer, then queues the APK with Android DownloadManager. The cadence is best-effort under Android battery and background-execution policies, not an exact timer. The worker is scheduled only when all three trust anchors are configured; empty or invalid configuration remains fail-closed. A verified download is still offered for explicit installation only after the app's native integrity checks; no silent install is attempted.

Still incomplete: production release publishing, permanent signing-key setup, Android device verification of periodic execution while the app is force-stopped/dozing, and automated tests of WorkManager timing/reboot behavior. The three trust anchors remain intentionally empty, so the update channel is disabled until owner-controlled release infrastructure and keys are provisioned. The 2026-12-23 CI run passed the Android, Rust, macOS, and Windows jobs. The owner reports testing the app on a personal physical Android phone; the exact device/build identity and individual test cases/results have not yet been recorded, so this is preliminary device-test evidence and does not close the full acceptance matrix. Next gates: capture the exact tested APK identity and device results, resolve/verify the live chart-loading issue, implement independent periodic scheduling with tests, and provision owner-controlled release trust anchors. No merge, VPS deployment, production release, or trading/order changes are part of this work.

## Ed25519 manifest-authentication implementation boundary

The Rust client has a pure verification primitive for a `SignedUpdateManifest` envelope:
- `manifest` contains the typed update metadata.
- `signature_hex` is an Ed25519 signature encoded as 128 hexadecimal characters.
- The signature covers the deterministic `serde_json` serialization of the typed `UpdateManifest` struct (field order is the Rust struct declaration order).
- Verification uses a 32-byte public key supplied by the caller; the key must be pinned in reviewed application configuration and must never be accepted from the downloaded envelope.
- The Rust envelope keeps its manifest and signature fields private. Its `verify(trusted_public_key)` method returns the typed manifest only after strict signature verification succeeds.
- The current Android check path fetches the manifest envelope through the native Kotlin HTTPS command, then verifies it in Rust before acting on version, URL, or digest fields.

## Implementation status clarification — 2026-12-23

This section supersedes any older wording in this document that says the Android app does not yet fetch the manifest, verify the APK signer, or hand off installation. Those statements are stale relative to the implementation checkpoint above.

Verified from the current source:
- Android startup invokes the Rust `check_for_update` command.
- Kotlin fetches the fixed HTTPS manifest path with redirects disabled and bounded time/size limits.
- Rust verifies the Ed25519 signature and validates package, ABI, version, HTTPS host, and release metadata before passing a download request to Kotlin.
- Kotlin uses Android `DownloadManager`, persists download state, and re-checks completed APK digest, package identity, version, ARM64 contents, and signing-certificate fingerprint.
- The explicit Install action re-verifies the APK and opens Android `PackageInstaller`; Android retains final user confirmation.
- The five-second JavaScript timer only polls the status of an active download while the bootstrap UI is open. Independent scheduled checks are performed by the native WorkManager periodic worker (12-hour best-effort interval), not by the JavaScript timer.
- The release host, Ed25519 public key, and trusted release signer are intentionally unconfigured. Therefore the production update channel correctly fails closed.

The current CI workflow builds an ARM64 Debug APK and runs Rust/unit and source-level checks; it does not run Android emulator integration tests or produce a production-signed Release APK. CI success and the owner's preliminary phone test must not be represented as full release acceptance.


## Background APK verification — 2026-12-23

A follow-up implementation now closes the gap where a WorkManager-triggered DownloadManager transfer could finish while the app UI was closed without the APK being integrity-checked until a later launch:

- The periodic worker persists the configured trusted signer fingerprint with the expected version, versionCode, SHA-256 and app-private APK path.
- A manifest-registered, non-exported receiver listens for DownloadManager completion and queues a unique one-time WorkManager verification task for the matching recorded download ID.
- The verification worker checks DownloadManager success, file existence, SHA-256, APK package ID, versionName, versionCode, ARM64-only native library contents, and APK signing certificate against both the configured pinned fingerprint and the installed app signer.
- The worker writes `verified` only after every check passes; security failures are recorded as `verification_failed`. Transient failures are retried.
- This worker does not invoke PackageInstaller and cannot silently install. The user must still open the app and explicitly request installation; Android retains its confirmation step.
- This background path is intended for the periodic WorkManager download, where the trusted signer is persisted by the background worker. Existing foreground update flow retains its own completion verification path.

CI run 51324757677 completed successfully across Android, Rust, macOS and Windows before this follow-up change. A new CI run is required to validate this implementation. The APK artifact from that earlier successful run is a Debug build and is not evidence that the new verifier compiles. Physical-device testing remains mandatory, especially with the app UI closed and across reboot/doze/force-stop behavior.


## Owner requirement — upgrade in place, never routine reinstall (2026-12-23)

The owner has installed the current Android build and reports that it works correctly. From this point forward, the default delivery method for every HES Android change is an in-place application update over the already-installed app. Do not ask the owner to uninstall the current app, clear its data, or manually reinstall each new APK as a routine development workflow.

Mandatory compatibility rules:
- Keep the application ID `com.hes.tradeagent` stable.
- Keep the Android release signing identity stable across all update releases. A signer mismatch must block the update; never work around it by uninstalling the installed app.
- Increase `versionCode` for every distributable update; never ship a lower/equal versionCode as an update.
- Use Android PackageInstaller to replace the existing package in place after explicit user confirmation. Do not implement an uninstall-then-install sequence.
- Preserve app-private data, user settings, local state, and credentials during successful upgrades. Do not clear app data as part of update preparation or failure recovery.
- If an update cannot be applied in place because package identity, signer, version, or integrity checks fail, keep the current working installation untouched and report the exact blocker. Request a reinstall only if a genuine platform-level recovery is unavoidable, explain the data impact, and obtain the owner's explicit approval first.
- Every release candidate must include an upgrade-over-existing-install test and a post-upgrade data/settings-preservation check. A clean install test alone is insufficient.

This is a product-level acceptance requirement, not permission to weaken signature, integrity, Android confirmation, or release-key protections. The current trust anchors remain intentionally empty, so this policy does not enable the production update channel until the owner-controlled release identity and manifest key are provisioned.


## Installed APK signing identity audit — 2026-12-23

The owner downloaded and installed the ARM64 Debug APK from workflow run `51332588889` and reports that the app works correctly.

The downloaded artifact was independently inspected:
- APK SHA-256: `5eaff24f6d49113907c90ee1890a323553bf897a4b502bbe12dbcf87f9d2d32b`
- APK signing-certificate SHA-256: `2e63dca618a47e6b9136206643c79362dae19383ba09859bafb288988281a043`
- Build type: Debug.

A previously produced CI Debug APK had signing-certificate SHA-256 `aa6d16b58f88259643335e7b107036d349f7b6a25f3420102fe90ea4ae92d8fc`, which is different. The current workflow creates a Debug APK on a hosted CI runner and does not configure a persistent, owner-controlled signing keystore. Therefore Debug APK signing identity is not established as stable across CI runs.

Android requires an update APK to be signed by the installed app's signing identity (or a valid signing-key rotation lineage). A different signer cannot be used for an in-place update. The private key corresponding to the installed Debug certificate is not present in the APK artifact; do not assume it can be recovered from the certificate fingerprint.

**Hard release blocker:** do not give the owner another APK to install or claim that in-place upgrade is ready until a signing-continuity solution is proven against the currently installed package. Do not silently switch to a new Release key, do not advise uninstalling, and do not weaken signer verification. Investigate whether the original signing keystore can be securely recovered from the original build environment or an owner-controlled backup. If it cannot, explain the unavoidable one-time migration options and obtain explicit owner approval before any action that could replace the installed app or affect its data.

Before any future update candidate is offered, CI must:
1. Sign it with the exact installed certificate identity (or a verified Android-supported rotation lineage).
2. Assert the resulting certificate fingerprint equals the recorded installed fingerprint.
3. Assert package ID is unchanged and versionCode is strictly greater.
4. Run an upgrade-over-existing-install test and verify app data/settings survive.
5. Keep the existing installation untouched if any check fails.


### Signing-key recovery investigation — 2026-12-23

A read-only recovery audit was completed after the owner confirmed installation of the Debug APK from run `51332588889`:
- The APK artifact contains only `universal/debug/app-universal-debug.apk`; no keystore or signing-key file is included.
- The repository's current Actions artifact inventory contains four Android APK artifacts (runs `51332588889`, `51326267886`, `51324757677`, and `51324749594`); no artifact is named or sized as a keystore/signing-key backup.
- Repository code search for `debug.keystore`, `keystore`, and `storeFile` returned no matching tracked source/configuration.
- The Android CI job runs on GitHub-hosted `ubuntu-24.04`, initializes a generated Android project, and invokes a Debug build without configuring a persistent signing keystore. The generated default Debug signing key is therefore runner-local and is not preserved by the workflow.
- No GitHub secrets or private-key values were accessed or requested during this audit.

**Conclusion:** the private key for the currently installed Debug APK cannot be recovered from the APK certificate, the published workflow artifacts, or tracked repository contents examined here. Do not generate a different key and represent it as an in-place update. Do not ask the owner to uninstall the working app without first presenting the unavoidable consequences and receiving explicit approval.

Next safe path:
1. Preserve the current app untouched.
2. Establish an owner-controlled permanent Release signing key in a secure local/managed keystore and protected CI secret flow; never transmit the private key through chat or commit it.
3. Build and verify a stable signed Release channel for future installs and updates.
4. Separately prepare a carefully reviewed one-time migration plan for the already-installed Debug-signed app. The plan must first establish whether all user data can be exported/restored safely; if not, do not proceed.
5. Obtain explicit owner approval before any migration that requires uninstalling/replacing the installed Debug-signed package. After migration, all subsequent versions must update in place with the permanent signer.


### Installed client data inventory for any future migration — 2026-12-23

A read-only source audit of `apps/hes-client/src/main.js` found only two client-side WebView localStorage keys:
- `hes.client.server-origin`: the approved HES server origin entered by the owner.
- `hes.client.language`: the selected UI language.

The audited client bootstrap explicitly tells users not to enter passwords, access tokens, Tailscale keys, SSH keys, or exchange keys into the app. No use of `sessionStorage`, IndexedDB, or cookies was found in this bootstrap file. This is a limited source audit, not proof that no other native/plugin component stores data.

For a possible one-time signer migration, preserve these two preferences where practical, and allow the server origin to be re-entered if a safe export/restore path cannot be established. Do not promise full app-data migration until the actual installed device's app data and Android backup behavior are tested. Do not request or copy credentials as part of this migration.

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
