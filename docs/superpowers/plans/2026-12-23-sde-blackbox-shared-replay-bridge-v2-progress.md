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
