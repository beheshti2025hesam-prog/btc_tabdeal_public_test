# HES Android Release Signing and One-Time Migration v1

Date: 2026-12-23  
Status: permanent signing identity generated and locally verified on 2026-12-23; encrypted private bundle prepared; owner-side GitHub secret provisioning and final device acceptance remain open.

## Why a one-time migration is required

The currently installed HES Android APK is a Debug build produced on a hosted CI runner. Its ephemeral Debug signing key is not available for recovery. Android will not install an APK signed by a different certificate as an in-place update over that installation.

The owner explicitly approved one controlled uninstall/reinstall migration on 2026-12-23, only if the original signing key cannot be recovered. The old installation must remain untouched until the new Release APK is built, independently verified, and delivered.

## Permanent Release signing identity

A new permanent Android Release keystore has been generated outside the repository.

- Keystore alias: \`hes-release\`
- Key algorithm: RSA 3072
- Validity: 10,000 days
- Certificate SHA-256: \`4b48a1ec9cd116292a62c381ea8b868adc4caf6d371e9e793bcac64de378ae5d\`
- Keystore and passwords are supplied separately in the private signing bundle; never commit them or paste them into issues, pull requests, chat, logs, or repository files.
- Keep at least two secure backups of the private keystore. Loss of this key prevents future in-place updates signed with this identity.

The app config pins the public certificate fingerprint. The release workflow rejects any APK whose signer differs from this fingerprint.

## GitHub Actions secrets required

In repository Settings → Secrets and variables → Actions, create these repository secrets from the private signing bundle:

- \`ANDROID_KEYSTORE_BASE64\`
- \`ANDROID_KEY_ALIAS\`
- \`ANDROID_KEY_PASSWORD\`

Do not create a plain repository variable for the private keystore or password. Do not upload the keystore as an Actions artifact.

After the secrets are saved, manually run the workflow:

- Workflow: \`HES Android signed Release candidate\`
- Branch: \`feat/hes-android-biometric-lock-v1-20261223\`

The workflow is not run for pull-request events, and the signing job runs only for an owner-authored trigger on the isolated feature branch. It creates a Release-mode ARM64 APK, verifies package ID, ABI, non-debuggable state, APK signature and exact certificate fingerprint, and uploads a 30-day candidate artifact with SHA-256 and metadata. It does not publish a GitHub Release, deploy to the VPS, or install anything on a device.

## One-time device migration checklist

Do not uninstall the current app until the Release candidate passes all CI checks and its artifact checksum and signer are independently verified.

Before uninstalling the old Debug app:

1. Open HES and record/copy the saved approved server URL shown in the connection field.
2. Record the selected language.
3. Be prepared to sign in to the HES dashboard again after installation; Android app uninstall removes the old app's local WebView session/cookies.
4. The optional biometric-lock preference is local to the old installation and will reset. Re-enable it in the new app after installation if desired.

The client bootstrap stores the server origin and language in local storage; the biometric opt-in flag is stored in app-private Android preferences. No exchange API key or trading credential is requested by this client bootstrap. HES server-side journals, trading state, and VPS data are not part of this Android uninstall and must not be modified.

After the owner confirms the local settings are recorded:

1. Uninstall the existing Debug app once.
2. Install only the verified Release APK.
3. Re-enter the approved server URL and restore the language.
4. Confirm the HES dashboard opens and sign-in works.
5. Confirm the biometric lock can be enabled/disabled.
6. Record the installed APK SHA-256, signer fingerprint, version/versionCode, Android device/API level, and test results.

## Future update policy

- Keep \`com.hes.tradeagent\` unchanged.
- Keep the new Release keystore and certificate unchanged.
- Increase Android \`versionCode\` for every subsequent release.
- Future updates must use the existing signed updater and Android's explicit PackageInstaller confirmation; no silent install.
- Never ask for another uninstall/reinstall for routine updates.
- The updater remains fail-closed until a permanent HTTPS release host and Ed25519 manifest signing key are provisioned. The current \`releaseHost\` and \`manifestPublicKeyHex\` values remain empty intentionally. The release candidate workflow does not enable or publish the background update channel.

## Safety boundary

This work is isolated to the Android client and CI. It does not merge PRs, change the default branch, deploy to the VPS, alter the dashboard or server-side HES data, activate orders, or change Risk Gate behavior.
