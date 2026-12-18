# HES Cross-Platform Update Channel Architecture — Decision Addendum

**Recorded:** 2026-12-18  
**Scope:** Signed update delivery for the Tauri 2 HES client  
**Status:** Architecture decision; release channel selection remains an owner-controlled prerequisite.

## 1. Platform boundary — do not reuse one updater for all platforms

The official Tauri v2 updater plugin supports desktop targets (Windows, macOS and Linux) but does **not** support Android or iOS. Android updates must use a separate native distribution adapter. Treating the Tauri updater as an Android solution is a release-blocking architecture error.

Official reference: https://v2.tauri.app/plugin/updater/

## 2. Desktop update channel

Use the official `tauri-plugin-updater` for Windows and macOS (and Linux if later shipped):

- Pin the plugin version and its Rust/JavaScript dependencies in committed lockfiles.
- Embed only the updater public key in `tauri.conf.json`; never embed or commit the private signing key.
- Enable updater artifact generation and HTTPS-only endpoints.
- Sign each updater bundle in CI using a protected repository/environment secret or approved signing service.
- Publish the exact signature text with each platform's release metadata; do not substitute a signature URL or checksum.
- Reject missing/invalid signatures, unsupported platform/architecture, downgrade attempts and incomplete release metadata.
- Keep the previous known-good artifact available; rollback is a new, higher semantic version.

The Tauri updater signature and the operating-system installer signature/notarization are separate controls. Passing one does not imply the other.

## 3. Android update channel — select one distribution profile before first stable release

### Profile A: Google Play distribution

- Publish an Android App Bundle (AAB) through Google Play.
- Use Play App Signing; keep the upload key separate from Google's app-signing key.
- Use Google Play Core In-App Updates for flexible or immediate in-app update UX.
- Let Google Play own delivery and installation. Do not route Play-installed packages through a competing self-hosted installer.
- Keep applicationId `com.hes.tradeagent`, preserve the signing identity, and increment versionCode for every release.

Official references:
- https://developer.android.com/guide/playcore/in-app-updates/kotlin-java
- https://developer.android.com/studio/publish/app-signing

### Profile B: Direct / self-hosted APK distribution

- Publish a release APK through the authenticated HTTPS release endpoint.
- Keep one long-lived Android app-signing key under controlled custody; never generate a new key per CI run.
- Verify release metadata, SHA-256, version, package ID and expected signer before starting installation.
- Hand the package to Android's PackageInstaller flow. Ordinary consumer devices may require user approval; do not promise silent installation.
- Preserve the exact package ID and signing certificate so Android can perform an in-place update and retain app data.
- If the user cancels or installation fails, retain the current installed app and offer a safe retry.

Official references:
- https://developer.android.com/reference/android/content/pm/PackageInstaller
- https://developer.android.com/guide/playcore/in-app-updates/kotlin-java

## 4. Shared release invariants

- One package identity and one approved update owner/channel per installation cohort.
- Android `versionCode` and desktop semantic versions move forward monotonically.
- Verify signatures before install; HTTPS alone is not a substitute for artifact signing.
- Never accept an unsigned, mismatched, replayed or downgraded artifact.
- Never overwrite user settings/session data during an update.
- Keep release provenance: source commit, workflow run, toolchain, package identity, signer fingerprint/key ID, artifact SHA-256, signature verification result and acceptance evidence.
- Test upgrade from the previous stable version, interrupted download, failed install, cancellation, recovery and settings/data preservation on real devices.
- Do not lock the stable baseline until the first signed release and real-device recovery acceptance pass.

## 5. Current implementation evidence and blockers

As of 2026-12-18, the client branch has successful exact-commit CI builds for Windows, macOS and an Android ARM64 **debug** APK. These artifacts are not signed stable releases.

Verified blockers:
1. `tauri-plugin-updater` and its frontend package are not yet integrated.
2. The Tauri configuration has no updater public key, endpoint or signed-artifact setting.
3. Android CI explicitly builds a debug APK; release signing and distribution are not configured.
4. No permanent signing key has been generated or entrusted to CI.
5. The source Cargo.lock is not committed; the CI-generated lockfile exists only as a workflow artifact.
6. No real-device install/upgrade/recovery acceptance has been recorded.

The CI-generated Cargo.lock artifact was independently inspected: it is Cargo lock format v4, contains 378 packages, and its root `hes-client 0.1.0` dependencies match the current manifest (`tauri`, `tauri-build`, `url`). It does not contain `tauri-plugin-updater`, as expected before that integration. Artifact SHA-256: `81e3d8d977efdeabe7ab3007dc1661744b830695a41e6ceb711d17edc3b5139b`.

## 6. Decision still required before stable Android release

The Android release channel is intentionally **not guessed**. Before enabling production signing, the owner must select Google Play (Profile A) or direct/self-hosted APK (Profile B). The implementation should keep the channel behind a small adapter boundary so the shared client UI and release evidence do not fork.

Until that decision and all gates above are satisfied, status remains **NOT READY FOR STABLE RELEASE**.
