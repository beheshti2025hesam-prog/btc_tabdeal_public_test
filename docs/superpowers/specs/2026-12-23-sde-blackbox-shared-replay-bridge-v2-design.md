# SDE → Blackbox Shared Replay Bridge v2

**Date:** 2026-12-23  
**PR:** #750 — Draft/Open/Unmerged  
**Branch:** `research/sde-strategy-research-evolution-v1-20261223`

## Intent

Route immutable SDE shared-replay events from the already-supported Wave02 adapter and the Range adapter into the existing Blackbox experience memory as compact, provenance-bound `FAMILY_RESEARCH` references. This closes the missing Range path without creating a second journal or allowing research evidence to become training/performance evidence.

## Initial audit findings (before implementation)

- `forward/sde_blackbox_experience_bridge_v1.py` already verifies a replay report hash, canonical event hash chain, report/ledger identity and event timestamps before producing Blackbox memory references.
- `preview_sde_replay_experiences` currently accepts only `sde_wave02_v2` and hardcodes `timeframe="4h"`.
- `research/blackbox_range_replay_adapter_v1.py` is a real shared-replay adapter for Gate.io Spot BTC_USDT on 15m, 1h and 4h candles.
- The canonical replay report records a manifest hash but does not currently expose the dataset's venue, market, symbol and timeframe to the downstream writer. The writer therefore cannot safely route Range results using the actual replay dataset identity.

## Chosen approach

Extend the existing shared replay report and the existing Blackbox bridge:

1. Bind a compact dataset identity (`venue`, `market`, `symbol`, `timeframe`, `timeframe_seconds`) into the canonical replay run material and report. This makes dataset identity part of the immutable run ID and report hash.
2. Allow only `sde_wave02_v2` and `blackbox_range_v2` in the shared-replay-to-Blackbox bridge. Keep Indicator excluded until its own independent SDE replay adapter is verified.
3. Derive the Blackbox experience identity from the verified report dataset descriptor; do not infer timeframe from event contents.
4. Require the report, ledger, event timestamps, dataset descriptor, split roles and all research-only authority flags to validate before producing any memory event.
5. Map every accepted event to `FAMILY_RESEARCH`, retain the original replay event type and provenance hashes, and keep `matured=false`, `provenance_complete=false`, `costs_verified=false`, `net_r=null`, `research_eligible=false`, and `training_eligible=false`.
6. Reuse the existing explicit, idempotent `append_sde_replay_experiences` writer and the existing Blackbox append-only journal lock. Do not auto-append from the replay dispatcher.

## Approaches considered

- **Separate Range-specific writer:** rejected because it duplicates report verification, hash-chain validation, path safety and append semantics.
- **Extend the existing shared replay bridge with report-bound dataset identity:** selected because it reuses the already-tested writer and makes the dataset context cryptographically part of each immutable replay run.
- **Write directly into Blackbox's canonical training/tournament stream:** rejected because historical research is not Paper/OOS performance evidence and must not gain training or decision authority.

## Boundaries

- Only `sde_wave02_v2` and `blackbox_range_v2` are eligible for this bridge.
- Supported dataset identity is Gate.io Spot BTC_USDT on 15m/1h/4h; Wave02 remains 4h.
- Only DEVELOPMENT and EXPLORATORY splits fully contained in 2021–2024 may be routed.
- 2025 remains sealed, unread and unauthorized.
- No Mother, Confirmation or Risk Gate policy changes.
- No new queue, Journal, scheduler, worker, production append, deployment, merge, Paper/Live activation, training eligibility, performance eligibility or orders.
- Blackbox append remains explicit opt-in and idempotent.

## Acceptance

- Replay reports bind dataset identity and include it in immutable run identity.
- Range 15m/1h/4h and Wave02 4h previews map to correct Blackbox market/timeframe identity.
- Hash tampering, unsupported adapter, invalid dataset descriptor, non-development/exploratory split, 2025 data and authority escalation fail closed.
- Repeated append produces exact replays and no duplicate memory rows.
- Persisted-memory audit validates the new adapter and provenance fields.
- Focused tests and full repository regression pass.


## Implementation status — complete, 2026-12-23

- The canonical replay report now binds `dataset_identity` (venue, market, symbol, timeframe, timeframe_seconds) into immutable run material and run ID.
- The shared bridge accepts only `sde_wave02_v2` and `blackbox_range_v2`; Range supports 15m/1h/4h and Wave02 remains 4h.
- The bridge validates the report/run identity, report hash, event ledger chain, dataset identity, split roles/bounds, event-to-split membership, provenance and research-only authority flags before producing memory references.
- Persisted-memory audit requires adapter ID, dataset identity, split identity, provenance and false authority/eligibility flags.
- Focused replay + Blackbox writer tests on PR #750 HEAD `53e6fdfb76bfa3078db569a88a2b6a8ef387bb3b`: 30 passed.
- Full repository regression on that exact HEAD is running separately; see the progress ledger for its job/result.
- No production Blackbox append, parallel Journal, scheduler/worker activation, deployment, merge, Paper/Live activation, training/performance eligibility, or orders.
