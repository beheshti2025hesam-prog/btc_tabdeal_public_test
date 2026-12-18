# Master Checkpoint Addendum — Signed Auto-Update and Forward-Only Release Governance

**Date:** 2026-12-18  
**Status:** Decision accepted and documented; implementation and release gates remain OPEN.

## Permanent decision
HES must support a one-time installation/migration followed by safe, signed, in-place updates. The previous installation must not need routine uninstall/reinstall. Android uses native package updates; Windows/macOS use signed Tauri v2 updater flows; server-side HES AI changes use controlled server deployments where appropriate.

## Immutable identities and security
- Android package ID and Tauri bundle identifier remain `com.hes.tradeagent` unless an explicitly approved migration is required.
- Android signing certificate and desktop updater public key are permanent after stable release.
- Private keys/passwords/tokens never enter Git, chat, logs or ordinary artifacts.
- Android updates require matching package ID and signing certificate; normal Android may require user confirmation. Silent installation is not promised.
- Clients reject invalid signatures, corruption, wrong identity and downgrades. Preserve last known-good release and user data. Rollback is a higher-version hotfix.

## Mandatory release gates
1. Create and securely back up permanent Android and desktop updater keys; record public fingerprints/key IDs.
2. Register secrets through approved secret storage with least privilege.
3. Build signed release artifacts from immutable reviewed commits; verify signatures and monotonically increasing versions.
4. Generate immutable provenance/release ledger: source SHA, version, package ID, signer, CI run, artifact SHA-256 and test evidence.
5. Prove upgrade from previous signed version, settings/session preservation, invalid/corrupt/downgrade rejection, interrupted update recovery and recovery/rollback on real target devices.
6. Lock the stable baseline only after all preceding evidence is green.

## Current verified boundary
The canonical release governance document exists at `docs/release/HES_UPDATE_AND_RELEASE_GOVERNANCE_V1.md`. Earlier inspection found the client workflow was debug-oriented, no Tauri updater integration was verified, and the client Cargo.lock was absent. Permanent signing keys/secrets, production signed update workflows and real-device upgrade evidence are not yet established. Therefore release readiness and baseline lock remain BLOCKED. Do not claim automatic updates are implemented or deploy a stable release yet.

## Anti-rework / anti-regression rule
This addendum, `docs/PROJECT_DNA.md`, `docs/HES_DNA_AND_ROADMAP.md`, and `docs/dashboard/CROSS_PLATFORM_STANDALONE_APPLICATION_V1.md` are the canonical record. Future work updates these contracts and the release ledger in place; do not create competing update designs. Preserve stable identities/keys, make forward-only changes, bind evidence to exact commit and hashes, and keep production deployment/live trading as separate gates.

## Related implementation checkpoint
- Branch: `feat/hes-cross-platform-client-v1-20261215`
- Prior governance commit: `bf472c771b4212330963ee69ee27e111943091de`
- Governance document SHA-256: `95afd9ac6c7e9cb28a824f4b34500208e1280cfb815d760a111622cb2d20eff7`
