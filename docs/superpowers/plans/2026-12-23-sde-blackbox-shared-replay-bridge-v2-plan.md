# SDE → Blackbox Shared Replay Bridge v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Route both Wave02 and Range SDE shared-replay outputs into existing Blackbox experience memory as non-eligible, provenance-bound research references.

**Architecture:** Add dataset identity to the canonical replay run material/report, then extend the existing shared-replay bridge to consume only the two verified SDE adapters. Keep the existing explicit, idempotent Blackbox writer; do not add a parallel Journal or automatic append.

**Tech Stack:** Python 3, pytest, existing HashChainQueue/shared historical replay, existing Blackbox experience-memory append API.

**Spec:** `docs/superpowers/specs/2026-12-23-sde-blackbox-shared-replay-bridge-v2-design.md`

## Global Constraints

- PR #750 stays Draft/Open/Unmerged.
- No merge, VPS deployment, runtime scheduler/worker activation or production Journal append.
- No 2025 read; only DEVELOPMENT/EXPLORATORY splits within 2021–2024.
- No Mother, Confirmation, Risk Gate or trading authority changes.
- No training/performance eligibility, Paper/Live activation or orders.
- Reuse the existing Blackbox append-only memory and lock; no parallel Journal.
- Only `sde_wave02_v2` and `blackbox_range_v2`; Indicator remains excluded.

## Review Focus

- A replay report whose timeframe disagrees with `timeframe_seconds` must be rejected.
- A report with a split that reaches 2025 must be rejected even if the emitted events happen to be earlier.
- A tampered report or event ledger must be rejected before any append.
- An unknown adapter or unsupported venue/market/symbol must be rejected.
- Any authority flag that is true or missing must fail closed.
- A repeated append must not duplicate records or accept conflicting event identity.

---

### Task 1: Bind dataset identity to immutable replay reports

**Files:**
- Modify: `research/historical_hypothesis_replay_v1.py`
- Test: `tests/research/test_historical_hypothesis_replay_v1.py`

**Interfaces:**
- Consumes: `DatasetManifest` fields `venue`, `market`, `symbol`, `timeframe`, `timeframe_seconds`.
- Produces: a report/run-material field `dataset_identity` with exactly those five fields; because it is in run material, it contributes to deterministic `run_id` and `report_sha256`.

- [x] **Step 1: Write a failing test** asserting the replay report exposes the exact manifest dataset identity and that two otherwise identical runs with different timeframe identity do not share the same run ID.
- [x] **Step 2: Run the focused test** with `pytest tests/research/test_historical_hypothesis_replay_v1.py -q`. Expected: fail because `dataset_identity` is absent from the report/run material.
- [x] **Step 3: Implement the minimal report/run-material field** in `research/historical_hypothesis_replay_v1.py`.
- [x] **Step 4: Re-run the focused historical replay tests.** Expected: pass with immutable run identity bound to dataset identity.
- [x] **Step 5: Commit** as `feat(sde): bind dataset identity to replay reports`.

### Task 2: Extend the existing Blackbox bridge to Range replay

**Files:**
- Modify: `forward/sde_blackbox_experience_bridge_v1.py`
- Test: `tests/strategy/test_sde_blackbox_replay_writer_v1.py`

**Interfaces:**
- Consumes: verified shared replay report `dataset_identity`, canonical event ledger and existing `build_experience_event`.
- Produces: `FAMILY_RESEARCH` memory references carrying `research_adapter_id`, run/hypothesis/split identity, event/report/manifest hashes and the exact venue/market/symbol/timeframe from the report.

- [x] **Step 1: Write failing tests** for `blackbox_range_v2` on 15m/1h/4h, Wave02 on 4h, original event-type preservation, correct `NO_TRADE` mapping, and research-only authority flags.
- [x] **Step 2: Run the focused writer tests.** Expected: Range preview fails with the current Wave02-only adapter guard.
- [x] **Step 3: Implement the minimal shared bridge extension.** Validate adapter allowlist, dataset identity/timeframe consistency, report and ledger hashes, DEVELOPMENT/EXPLORATORY split bounds, 2021–2024 event timestamps and every authority flag. Keep the existing append API and idempotency.
- [x] **Step 4: Add failing-closed cases** for unsupported adapters, bad dataset metadata, 2025 split/event, report/ledger tampering, authority escalation and duplicate/conflicting append.
- [x] **Step 5: Run the focused writer tests.** Expected: all Range/Wave02 bridge tests pass; no non-eligible evidence gains eligibility.
- [x] **Step 6: Commit** as `feat(blackbox): route Range SDE replay as research references`.

### Task 3: Audit persisted research references and close documentation

**Files:**
- Modify: `forward/sde_blackbox_experience_bridge_v1.py`
- Modify: `tests/strategy/test_sde_blackbox_replay_writer_v1.py`
- Modify: `docs/research/SDE_STRATEGY_RESEARCH_EVOLUTION_ENGINE_V1_2026-12-23.md`
- Modify: `docs/checkpoints/MASTER_CHECKPOINT_ADDENDUM_2026-12-23_SDE_STRATEGY_RESEARCH_EVOLUTION.md`

- [x] **Step 1: Write a failing audit test** requiring persisted shared-replay memory rows to include an allowlisted adapter ID, dataset identity and false authority/eligibility flags.
- [x] **Step 2: Run the focused audit test** to prove missing/raised persisted authority and eligibility fields fail closed.
- [x] **Step 3: Implement the minimal persisted-memory audit checks.**
- [x] **Step 4: Run focused replay + bridge tests.** Expected: pass.
- [x] **Step 5: Run full repository regression** with `pytest -q`. Expected: zero failures; preserve the existing single allowed skip and all subtests.
- [x] **Step 6: Commit** documentation and audit evidence.

## Final verification

- Focused: `pytest tests/research/test_historical_hypothesis_replay_v1.py tests/strategy/test_sde_blackbox_replay_writer_v1.py -q`
- Full: `pytest -q`
- Confirm PR #750 remains Draft/Open/Unmerged and no production services, persistent journals, schedulers or trading authority changed.


## Completion record — 2026-12-23

- Latest code/test HEAD: `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.
- Focused replay + Blackbox tests on VPS: 30 passed.
- GitHub Actions Full Repository Regression #3411: 2,390 passed, 1 skipped, 113 subtests passed. Dashboard Single Path #3664, Browser Render Smoke #3796 and Universal Indicator Engine #444 succeeded.
- Independent VPS full regression on immediately prior code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`: 2,389 passed, 1 skipped, 113 subtests passed.
- A repeat full-suite VPS snapshot attempt on the latest HEAD was cancelled after the temporary GitHub archive download stalled before pytest began; the exact-head GitHub full suite and exact-head VPS focused tests are green.
- PR #750 remains Draft/Open/Unmerged. No production Blackbox append, scheduler/worker activation, deployment, authority mutation or 2025 access.
