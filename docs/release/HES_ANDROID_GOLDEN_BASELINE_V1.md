# HES Android Golden APK Baseline v1

Status: LOCKED — regression reference for all Android client work after 2026-12-18.

## Golden binary

- Artifact: `HES-Trade-Agent-Android-ARM64-debug.apk`
- Build line: approved Android branding baseline, 2026-12-18
- Reported APK size: approximately 29.4 MiB
- SHA-256: `431304923c4d0adbf141220df87f0f6ce30ac64ae4f8b15b1a5d3e82a64c09ae`
- Previously recorded verification: 8/8 app tests, 6/6 dashboard tests, Android APK build, Windows build, and SHA-256 comparison of all three packaged launcher icon variants against their generated source assets.
- Historical Dropbox location recorded for this artifact: `/HES Trade Agent Backup Staging/HES-Trade-Agent-Android-ARM64-debug.apk`.

The APK SHA-256 above is the immutable binary identity. The exact source commit that produced this APK has not yet been recovered from the original build metadata; do not guess or represent a nearby branch head as that commit.

## Approved visual/source anchors

These blob identities are preserved as comparison anchors from the approved 2026-12-18 source line:

- Launcher source `apps/hes-client/assets/hes-app-icon.svg`: `63755bad00175dfd83027e107ed978cf104b0cd2`
- Self-hosted Lightweight Charts asset: `36daf643c249fabfdf70cde8e539805406ccadab`

The approved launcher artwork uses a 512×512 canvas, a circular clip path, and a centered 300×300 foreground image at x=106/y=106. Do not enlarge the foreground to the circle edge. The local bootstrap logo must reference `./hes-official-logo.svg`; its embedded PNG must match the dashboard's official HES mark bytes and pinned SHA-256. The connected dashboard uses its separately versioned 512×512 HES mark; it is not embedded in the golden APK binary.

## Non-regression requirements

Every subsequent Android APK must preserve, and demonstrate:

1. Launcher icon and round icon remain visually contained within Android's circular/adaptive masks, with no overflow before or after installation.
2. The local bootstrap HES logo is packaged and renders.
3. The connected HES dashboard brand mark renders.
4. BTC, ETH and SOL chart UI loads its self-hosted chart library; the chart data path reports a clear, truthful state and never silently substitutes stale data.
5. Existing dashboard sections, styling, navigation, localization, and security boundaries remain intact.
6. App connection/navigation still reaches the approved HES dashboard after any updater check; an updater failure or unconfigured trust anchor must not strand the user on the bootstrap screen.
7. Upgrade preserves existing app data and settings; user cancellation and interrupted downloads leave the installed app usable.

CI source-level checks are necessary but not sufficient. Final acceptance also requires inspection of the exact APK and a real ARM64 Android device test covering icon rendering, logo rendering, dashboard load, BTC/ETH/SOL charts, connection, update-check failure, and data preservation.

## Current incident / corrective work

PR #742 was built from `feat/hes-cross-platform-client-v1-20261215`, not directly from the approved 2026-12-18 baseline line. The PR branch contained a launcher foreground placement of 464×464 at x=24/y=24, instead of the approved 300×300 at x=106/y=106. The dashboard mark was separately checked against its existing 512×512 contract; the temporary attempt to replace it with an older 340×340 mark was rejected by the dashboard CI contract and reverted.

The launcher geometry has been restored on the isolated PR branch. The dashboard mark remains at its required 512×512 source contract. A regression test checks the approved icon inset, local bootstrap logo packaging, dashboard mark dimensions, and self-hosted chart asset wiring.

The reported live chart-loading failure is not considered resolved by these source checks. It must be reproduced and verified on the exact APK and a physical device before acceptance.

## Release boundary

This baseline is a regression reference, not permission to publish. Keep PRs isolated and Draft until all gates pass. No merge to main, deployment, or trading/order activation is authorized by this document.


## Android adaptive foreground safety

The approved artwork is positioned at x=106/y=106 with a 300×300 footprint on a 512×512 canvas. Android adaptive foregrounds must be generated from the embedded artwork only (without the full-canvas background circle), preserving the 300×300 placement and transparent outer margin. `apps/hes-client/scripts/android_icon_foreground.py` renders the five Android density assets and rejects any foreground with less than an 18% transparent margin. CI verifies the generated PNG alpha bounds and the exact packaged APK resource hashes. Do not treat timestamp or file-existence checks alone as proof of safe icon geometry.
