# HES Android Forward Baseline Checkpoint — 2026-12-23

## Frozen source baseline

- Status: PINNED REFERENCE — do not commit follow-up work to this branch.
- Repository: `beheshti2025hesam-prog/btc_tabdeal_public_test`
- Reference branch: `baseline/hes-android-v1-20261223`
- Exact source commit: `9a7cc4742a63082277903da1e0c8bb4a701c0d06`
- Origin PR: #742 (keep Draft and unmerged until release gates are explicitly accepted).
- CI run: https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/actions/runs/51295506610
- CI result: all four workflows passed: Android client, Rust tests, macOS build, Windows build.

The reference branch was verified to resolve to the exact source commit above. Future work must start from this commit on a new development branch. Do not force-update or reuse the reference branch for development.

## Associated Android debug artifact

- Workflow artifact: `hes-client-android-arm64-debug-apk`
- Artifact ID: `17646628620`
- Artifact URL: https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/actions/runs/51295506610/artifacts/17646628620
- ZIP SHA-256: `424d31c5a77cb9ba188f7c827241680c0cafe4ddcc1a7be2cebc2d004e9ed702`
- APK: `universal/debug/app-universal-debug.apk`
- APK size: 31,285,819 bytes
- Build type: ARM64 Debug; debug signing certificate SHA-256: `aa6d16b58f88259643335e7b107036d349f7b6a25f3420102fe90ea4ae92d8fc`

This is a reproducible CI debug artifact, not a production Release APK. Keep the older 2026-12-18 golden APK hash in `HES_ANDROID_GOLDEN_BASELINE_V1.md` as a separate historical binary identity; do not overwrite or conflate the two artifacts.

## Forward development branch

- Branch: `dev/hes-android-next-v1-20261223`
- Created from the exact frozen source commit above.
- All next changes and experiments belong on this branch or short-lived branches created from it; never on the baseline reference branch.

## Owner-reported physical-device test — 2026-12-23

- The owner reports that the Android app/APK was tested on a personal physical Android phone.
- This confirms a real-phone test was performed, but the exact APK SHA-256, phone model/Android version, and individual scenarios/results were not supplied in the report.
- Treat this as preliminary manual device-test evidence only. Do not mark the full device acceptance matrix complete until the tested binary and outcomes are recorded.

## Release and acceptance gates — still required

1. Complete and record physical ARM64 Android device verification against the exact APK: install/upgrade, launcher and round icon masks, local bootstrap logo, dashboard load, BTC/ETH/SOL charts, updater failure handling, cancellation, interrupted download, signer/digest mismatch, and preservation of app data/settings. The owner has reported a phone test, but its binary identity and scenario results are not yet documented.
2. Resolve and verify the live chart-loading issue recorded in the golden-baseline document against the exact APK; source-level checks alone are insufficient.
3. Provision owner-controlled release infrastructure and trust anchors: HTTPS release host, Ed25519 public key, and permanent Android release signer fingerprint. Private keys must remain outside Git and CI logs. Until configured, updater must remain fail-closed.
4. Implement and test periodic update checks independent of app launch.
5. Implement independent periodic update checks (not merely in-screen download-status polling), then produce and verify a production-signed Release APK only after protected signing credentials and the device acceptance gates are available.

## Safety boundary

- Keep PR #742 Draft and unmerged.
- Do not merge to main, deploy to VPS, publish a production release, or activate trading/orders as part of this checkpoint.
- Do not claim physical-device or production-updater acceptance from CI-only evidence.

## Documentation reconciliation — 2026-12-23

The architecture contract was reconciled against the current Kotlin/Rust implementation. The implemented path fetches the signed manifest on Android startup, verifies it in Rust, downloads through Android DownloadManager, verifies the APK digest/package/version/ABI/signer, and hands installation to Android PackageInstaller after explicit user action. The release channel remains disabled because production trust anchors are intentionally empty. The five-second foreground timer polls download status only; it is not an independent periodic update scheduler. The CI workflow currently builds a Debug APK and runs source/unit checks, not Android emulator integration tests.

## Periodic background update implementation — 2026-12-23

- Added native WorkManager periodic scheduling on Android plugin load.
- Cadence: every 12 hours, best-effort, with network-connected constraint and exponential retry.
- Uses unique periodic work with configuration refresh; survives app process restarts and is managed by WorkManager across device reboot.
- Worker fetches only the fixed HTTPS manifest endpoint, rejects redirects/oversized payloads, verifies Ed25519 against the configured pinned public key, validates package ID, ARM64 ABI, monotonic versionCode, HTTPS host, digest format and installed signer, then queues the APK with Android DownloadManager.
- The worker is not scheduled unless release host, Ed25519 public key and trusted signer fingerprint are all configured. Current empty trust anchors therefore keep this production path disabled by design.
- APK verification and installation remain fail-closed; Android still requires explicit user confirmation. No silent install.
- CI workflow now runs on pushes to this isolated development branch.
- Remaining evidence: successful CI compile/test, device test of scheduled execution under doze/reboot/force-stop constraints, and end-to-end verification that a background-downloaded APK is integrity-checked and presented for explicit install.


## Background APK verification follow-up — 2026-12-23

- CI run 51324757677 completed successfully: Android build, Rust tests, macOS build and Windows build all passed.
- Android Debug APK artifact from that run: `hes-client-android-arm64-debug-apk`, artifact ID `17660140207`, size 13,688,762 bytes. This artifact predates the background APK-verification follow-up and must not be used as evidence for that new code.
- Added a manifest DownloadManager completion receiver and a one-time WorkManager verification worker.
- The periodic background download now persists its pinned signer fingerprint; after DownloadManager completion, the verifier checks digest, package ID, versionName/versionCode, ARM64-only native libraries, and signing certificate against both the configured trusted signer and installed app signer.
- The verifier only records `verified` or a failure state. It never launches PackageInstaller or installs silently.
- The follow-up changes are on `dev/hes-android-next-v1-20261223`; PR #749 remains Draft and unmerged.
- Next acceptance gates: green CI for the follow-up commit; inspect Android job logs/artifact; physical-device verification of completion and integrity status while UI is closed; test app restart/reboot/doze/force-stop; verify explicit install prompt remains user-controlled.


## Follow-up CI verification — 2026-12-23 12:15 UTC

- Follow-up implementation commit under review: `6565a8d04653d8d890f9102c6d808aedcc78cbf6` on `dev/hes-android-next-v1-20261223`.
- Workflow run `51326267886`, attempt 1: Android ARM64 Debug build passed; Rust/unit checks passed; Windows build passed; macOS job was cancelled. The overall workflow therefore did not pass.
- The macOS job was explicitly re-run (attempt 2), but GitHub again reported the job as cancelled before producing build steps or an artifact. This is not a macOS pass and does not establish a source/build failure; it remains unresolved CI evidence.
- Three independent dashboard/repository workflows associated with this commit completed successfully: Native OHLCV Dashboard Single Path, Native OHLCV Browser Render Smoke, and Gate.io Dashboard Full Repository Regression.
- PR #749 was rechecked: OPEN, Draft, unmerged; head remains `6565a8d04653d8d890f9102c6d808aedcc78cbf6`; base remains the frozen baseline `9a7cc4742a63082277903da1e0c8bb4a701c0d06`.
- The Android job builds only an ARM64 Debug APK and performs signature-scheme self-verification. It does not prove compatibility with the production-installed signing identity. No Release APK or production signing key was created or used.
- No exact physical-device test record was available to this session. Background download, post-download verification with UI closed, doze/reboot/force-stop behavior, WebView rendering, and Android's user-confirmed PackageInstaller handoff remain open acceptance gates.
- No VPS, baseline, dashboard source, trading process, order route, Risk Gate, or live trading state was changed. No merge or release was performed.

### Immediate next actions

1. Resolve why the macOS job is cancelled by the GitHub runner/concurrency environment; obtain one complete macOS build result before treating cross-platform CI as green.
2. Obtain the exact test APK SHA-256 and device/build details from the physical phone test, then record scenario-by-scenario outcomes. Without direct device access, this cannot be truthfully marked complete by CI.
3. Keep production trust anchors empty until the owner-controlled release host, Ed25519 manifest key, and official Android signing identity are provisioned securely.
4. Only after the device matrix and cross-platform CI pass, build the production-signed Release APK and verify its signer against the installed production app before any GitHub release publication.
