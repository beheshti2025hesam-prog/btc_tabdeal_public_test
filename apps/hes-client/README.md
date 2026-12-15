# HES Trade Agent — Native Client Prototype

This is the first shared Tauri 2 client shell for Windows, macOS and Android. It is intentionally a small connection bootstrap, not a second trading engine and not a local copy of Mother Agent.

## Current scope

- A local bootstrap screen defaults to Persian (RTL) and supports English, German and French.
- It accepts only the pinned HES hostname `hes-app.tail27d155.ts.net` on HTTPS port 443 or the dedicated Funnel port 8443.
- The native command repeats URL validation and can be called only while the local bootstrap page is loaded.
- The client stores only the non-secret server origin in local browser storage.
- No password, API token, Tailscale key, SSH key or exchange key is collected or embedded.
- The remote HES dashboard is not granted filesystem, shell, credential-store or trading permissions.
- The secure public gateway is not deployed yet, so the prototype cannot connect to the live HES dashboard until the gateway and free Funnel route pass the separate security gate.

## Local development

Install the Tauri 2 prerequisites for the platform you are building. The Android target requires Android Studio, a JDK, Android SDK Platform/Build Tools and the NDK. Windows requires the Microsoft C++ Build Tools and WebView2; macOS requires Xcode tooling.

From this directory:

~~~bash
npm install --global @tauri-apps/cli@^2.0.0
tauri icon assets/hes-app-icon.svg
tauri dev
~~~

Build a desktop installer:

~~~bash
tauri build
~~~

Initialize and build an Android APK:

~~~bash
tauri android init
tauri android build --apk --debug
~~~

The repository CI builds Windows and macOS bundles and an unsigned/debug Android APK. Production signing, notarization, store distribution and update channels are separate release gates.

## Free public access path

The intended no-domain-cost public HTTPS option is Tailscale Funnel, which provides a stable `ts.net` hostname and is available on all Tailscale plans. Funnel is not enabled by this repository change. It must be staged on a separate local gateway port, with the current tailnet-only dashboard access preserved, and only after the gateway independently authenticates every dashboard/API route. Funnel has bandwidth limits and is currently beta. See the [official Funnel documentation](https://tailscale.com/docs/features/tailscale-funnel).

## Security notes

- The server address is configuration, not a credential.
- The bootstrap language preference and non-secret server origin are stored locally; no authentication token is stored.
- The URL validator pins the exact current HES Tailscale hostname. Any future hostname change requires a reviewed native-client update; arbitrary domains and DNS aliases are rejected.
- Only the pinned HTTPS origin on port 443 or 8443 is accepted; IPs, local/private hosts, credentials, paths, query strings, fragments and every other port are rejected.
- The native navigation command rejects calls from remote dashboard origins.
- The server must authenticate the complete dashboard/API surface before it is exposed publicly. This client must never be used as a substitute for gateway authentication.

## Native IPC boundary

The only custom native command is connect_to_server. Its permission is granted only to the local bootstrap capability. No remote dashboard origin is granted Tauri IPC permissions. The remote dashboard is intended to remain a presentation-only web surface. This must be confirmed by adversarial tests on Windows, macOS and Android before release.

## Navigation policy

After the user selects the HES server origin, the native webview accepts navigation only to that exact HTTPS origin. The local bootstrap is accepted only before an origin has been selected. Cross-origin redirects, popups and local-network navigation must remain blocked unless a separately reviewed, exact login-origin exception is added after real Access-flow testing.

