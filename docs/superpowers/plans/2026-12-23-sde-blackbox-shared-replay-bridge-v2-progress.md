# SDD ledger — plan: docs/superpowers/plans/2026-12-23-sde-blackbox-shared-replay-bridge-v2-plan.md

## Setup
- Execution branch: `research/sde-strategy-research-evolution-v1-20261223` (existing isolated Draft PR #750 branch).
- Base for this continuation: `eee1507b2a2a29b20883702eec8fac95f589955d`.
- Production HES worktree is dirty and has many untracked files; it is not being edited or used as the implementation workspace.
- Verification runs use a fresh temporary clone of the exact PR branch on the HES VPS and are removed after completion.
- No shared interfaces conflict: canonical replay report is the producer; `preview_sde_replay_experiences` is the consumer; the existing Blackbox append API remains unchanged.

## Task 1 — Bind dataset identity to immutable replay reports
- Status: RED test committed; exact-head execution pending.
- Test commit: `4f47b149069aa60808d8cacf3448cfe3d61ec28e`.
- Expected behavior: report exposes the manifest's venue/market/symbol/timeframe/timeframe_seconds and the descriptor participates in the deterministic run ID.

## Task 2 — Extend existing bridge to Range
- Status: not started.
- Preserve explicit opt-in and idempotent append; no parallel Journal.

## Task 3 — Persisted-memory audit and documentation
- Status: not started.

## Rulings
- None.


## Execution update — 2026-12-23

### Task 1 — Dataset identity
- Status: implementation complete; RED → GREEN verified.
- RED confirmed on exact test commit `4f47b149069aa60808d8cacf3448cfe3d61ec28e`: `KeyError: dataset_identity`.
- Implementation commit: `1e88d34fbee075d467e12d0ff2fa9b7fbe99145c`.
- `dataset_identity` now carries venue/market/symbol/timeframe/timeframe_seconds inside immutable run material and therefore the deterministic run ID and report hash.
- Focused verification on final bridge test head: 29 passed (includes the historical replay dataset-identity tests).

### Task 2 — Shared Blackbox bridge for Range
- Status: implementation complete; focused tests green.
- Bridge commits: `f5650811d8f85f48a64ed1947d92fffc34674197`, `6dbb72b5e4a94c0a09e4859b8c6a4c43afaa476d`, `c8c54bee18c6dec9192ff65b2c1981be6458be28`, `7dece1848b242915e0db2d34fe9f363ccdd4beb1`, `82ea4dccde9f5eb4723d49bc5c75b982c3823606`.
- Range adapter accepts 15m/1h/4h with exact timeframe_seconds; Wave02 remains 4h only. Only `sde_wave02_v2` and `blackbox_range_v2` are allowlisted.
- The bridge verifies canonical run ID ↔ dataset identity binding, report hash, event hash chain, adapter, venue/market/symbol/timeframe, split roles/bounds, event-to-split membership, and 2021–2024 event timestamps.
- Every imported row remains `FAMILY_RESEARCH`, with original event type, explicit split role + split ID, source/report/manifest/hypothesis/event hashes and research dataset identity. NO_TRADE/REJECTED/DATA_EXCLUDED map to NO_TRADE.
- Persisted-memory audit now requires adapter, dataset identity, split identity, provenance and all false authority/eligibility fields.
- Test fixture commit: `9034259aecb8bb896ccab8b538776e6df52e92fc`; additional fail-closed tests commit: `c8d68ad9242249c926075d7f963c9e8e418b42c3`; persisted audit escalation test commit: `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.
- Focused verification on exact HEAD `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`: 30 passed in 0.48s.

### Task 3 — Persisted audit and docs
- Status: complete for this isolated research-only bridge implementation; no production append or activation.
- No production Blackbox memory append was performed. Tests used temporary directories only.
- No production services, scheduler, worker, trading authority, Mother, Confirmation or Risk Gate were changed.
- No 2025 data was read; tests use synthetic timestamps and stop at the 2025 boundary.

### Full regression
- Passed on a temporary source snapshot of exact code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`: **2,389 passed, 1 skipped, 113 subtests passed** in 49.02s.
- Focused replay + Blackbox suite on the same exact HEAD: **29 passed** in 0.42s.
- A subsequent documentation/progress-only commit records these results; no code/test changed after the verified code/test HEAD.
