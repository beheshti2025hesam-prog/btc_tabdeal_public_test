# HES Trade Agent — Native Client

This is the shared Tauri 2 client shell for Windows, macOS and Android. It is a secure connection bootstrap for the existing HES Mother Agent, not a second trading engine.

## Current scope

- Persian (RTL), English, German and French bootstrap UI.
- Exact approved HES HTTPS hostname and port validation, repeated in native Rust.
- The only native IPC command is available to the bundled local bootstrap.
- Only the non-secret server origin and language preference are stored locally.
- No passwords, API tokens, Tailscale keys, SSH keys or exchange keys are collected or embedded.
- The remote dashboard receives no filesystem, shell, credential-store or trading permissions.
- The configured HTTPS origin is a staging candidate only. Production deployment, public reachability and end-to-end external login have not been accepted. Do not distribute this build as a production client.

## Local development

Install the Tauri 2 prerequisites for the target platform. Android requires a JDK, Android SDK Platform/Build Tools and NDK. Windows requires Microsoft C++ Build Tools and WebView2; macOS requires Xcode tooling.

From this directory:

~~~bash
npm install --global @tauri-apps/cli@2.13.1
tauri icon assets/hes-app-icon.svg
tauri dev
~~~

Desktop build:

~~~bash
tauri build
~~~

Android debug build:

~~~bash
tauri android init
python3 scripts/configure_android_round_icon.py src-tauri/gen/android/app/src/main/AndroidManifest.xml
tauri icon assets/hes-app-icon.svg
tauri android build --apk --debug
~~~

The Android build explicitly maps `android:roundIcon` to the generated circular HES launcher asset. The CI gate checks the round icon at every density, the manifest mapping, and the final APK manifest.

CI currently builds desktop bundles and an Android ARM64 debug APK. These are validation artifacts, not signed stable releases.

## Update architecture

- The desktop updater crate `tauri-plugin-updater` is pinned at `2.14.1` as an optional desktop-only Cargo dependency; CI compile-checks it. It is not registered in the app until the real public key and HTTPS endpoint are configured.
- The updater is intentionally not activated yet: a real updater public key, HTTPS endpoint, protected signing-key custody and signed release workflow must exist first. No placeholder key or endpoint is shipped.
- The Android adapter is separate because `tauri-plugin-updater` does not install Android packages. Before stable Android release, choose either Google Play-managed updates or direct APK delivery through Android's PackageInstaller with user approval where required.
- The source Cargo.lock is committed and must be regenerated only when dependencies change.

## Free public access path

Tailscale Funnel remains a candidate for public HTTPS without purchasing a domain. This repository does not enable or configure Funnel. The current gateway code and systemd unit are reference/staging artifacts only; external reachability, authentication and the complete login/dashboard flow must be independently verified before distribution. Any future Funnel change must expose only the authenticated gateway and preserve tailnet-only access to the private dashboard.

## Security notes

- The server address is configuration, not a credential.
- Only the pinned HES hostname over HTTPS on ports 443 or 8443 is accepted.
- IPs, local/private hosts, credentials, paths, query strings, fragments and other ports are rejected.
- The native navigation guard allows only the configured HTTPS origin after connection.
- The server must authenticate the complete dashboard/API surface before any public exposure.
- Real-device Android upgrade/recovery tests and external-network login validation are required before production release.
