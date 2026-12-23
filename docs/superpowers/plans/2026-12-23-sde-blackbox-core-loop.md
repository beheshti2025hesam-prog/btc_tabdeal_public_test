# SDE ↔ Blackbox Core Loop Implementation Plan

> **For agentic workers:** execute task-by-task in an isolated worktree. Every behavior change follows RED → GREEN and the full relevant suite is rerun before completion.

**Goal:** Close the research-only SDE Wave02 ↔ Blackbox feedback loop using the existing immutable queue, canonical Replay Journal Writer/Validator, and append-only Blackbox stores.

**Architecture:** Reuse PR #740's shared replay journal and PR #750's frozen hypothesis queue. Blackbox discovery events enter SDE only after provenance, adapter support, and preregistration checks. SDE replay results return to Blackbox as FAMILY_RESEARCH references only; no historical simulation becomes a Paper/OOS/training outcome.

**Tech Stack:** Existing Python modules, JSONL append-only stores, SHA-256, fcntl locks, fsync, existing pytest suite. No new framework or daemon.

**Spec:** docs/research/SDE_STRATEGY_RESEARCH_EVOLUTION_ENGINE_V1_2026-12-23.md, docs/checkpoints/HES_REPLAY_JOURNAL_SCHEMA_V1_2026-12-22.md, and docs/research/SDE_BLACKBOX_EXPERIENCE_BRIDGE_V1_2026-12-21.md.

## Global Constraints
- Wave02 data scope is 8,766 closed Gate.io BTC_USDT 4h rows from 2021–2024 only; 2021–2023 is development and 2024 exploratory, not untouched OOS.
- 2025 remains sealed, unread and unauthorized.
- Every selected decision, including NO_TRADE and REJECTED, has one independent occurrence and a complete gate trace; gates after a block are NOT_EVALUATED with reasons.
- NO_TRADE terminates as CLOSED_NO_ENTRY; entered positions terminate through EXIT_RESOLVED, CENSORED or ERROR. No NO_TRADE is relabeled as a trade outcome.
- SDE/Blackbox research remains FAMILY_RESEARCH, research-only, training-ineligible, performance-ineligible and without decision/execution authority.
- Preserve the queue limits: 64 MiB, 100,000 events, 256 KiB/event, 512 MiB queue reserve, 2 GiB replay reserve, 1 GiB output cap and 250,000 events/run.
- Never delete, truncate, compact or rewrite immutable source journals or Blackbox memory. No Merge, Deploy, Paper/Live activation or orders.

## Review Focus
- Duplicate Blackbox discovery or retry after partial queue append → one deterministic queue hypothesis and recoverable status transition.
- Unsupported adapter or malformed source hash → visible blocked state, never a guessed adapter.
- Crash after Journal completion but before queue completion → verify and reuse exact immutable Journal; never overwrite it.
- Replayed SDE result → one idempotent Blackbox research reference, with all eligibility flags false.
- Split end / final exit close equality → preserve approved Option A ownership and reject any next-split candle.

---

### Task 1: Blackbox discovery → SDE intake

**Files:**
- Create: research/sde_blackbox_feedback_v1.py
- Test: tests/research/test_sde_blackbox_feedback_v1.py
- Modify: research/sde_strategy_research_cycle_v1.py

**Interfaces:**
- ingest_blackbox_hypotheses(queue, hypothesis_ledger_path, *, confirm_research_only) -> dict
- Read only canonical DISCOVERY events from blackbox_hypothesis_events_v1.jsonl.
- Supported adapter mapping must be explicit; unsupported families remain visible as blocked/unprocessed.
- Successful queueing appends a Blackbox DISCOVERED → PREREGISTERED transition bound to source and preregistration hashes.

- [ ] RED: test idempotent duplicate discovery, source-hash tampering, unsupported adapter, and failure between queue append and status transition.
- [ ] GREEN: implement provenance-bound intake and recoverable transition reconciliation.
- [ ] Verify focused tests and Blackbox memory tests.

### Task 2: SDE queue → canonical Replay Journal

**Files:**
- Modify: research/sde_strategy_research_cycle_v1.py
- Modify: research/sde_journal_replay_run_v1.py
- Test: tests/research/test_sde_strategy_research_cycle_v1.py
- Test: tests/research/test_sde_replay_journal_bridge_v1.py

**Interfaces:**
- Queue dispatcher uses run_sde_wave02_journal_replay_v1 for sde_wave02_v2, once per authorized chronological split.
- Each split gets deterministic run identity, immutable Journal path, independent Validator result and source manifest binding.
- Existing completed Journal is revalidated and reused; incomplete/colliding Journal fails closed.
- Queue completion is appended only after every required split Journal validates.
- No generic event-ledger fallback is allowed to masquerade as canonical Journal completion.

- [ ] RED: test real adapter → occurrence → gate trace → Writer → Validator; test exact resume and partial-output refusal.
- [ ] GREEN: wire split-wise Journal dispatch, deterministic bundle report and storage caps.
- [ ] Verify Writer, Validator, SDE adapter and replay regression suites.

### Task 3: SDE replay → Blackbox research memory

**Files:**
- Create/modify: research/sde_blackbox_feedback_v1.py
- Test: tests/research/test_sde_blackbox_feedback_v1.py

**Interfaces:**
- append_sde_research_reference(memory_path, report, hypothesis, *, confirm_research_only) -> dict
- Persist one compact reference per completed hypothesis/split bundle using the existing append-and-seal memory writer.
- Reference binds report hash, Journal hashes, hypothesis/preregistration hashes and evidence class.
- All research, training, maturity, cost and performance eligibility flags remain false; net_r and outcome_class remain null.

- [ ] RED: test append, exact replay, hash conflict, sealed-segment visibility and eligibility escalation rejection.
- [ ] GREEN: append reference-only events with canonical idempotency and fsync/seal behavior.
- [ ] Verify Blackbox memory and tournament isolation tests.

### Task 4: End-to-end proof and checkpoint

**Files:**
- Create: tests/strategy/test_sde_blackbox_core_loop_v1.py
- Modify: docs/research/SDE_STRATEGY_RESEARCH_EVOLUTION_ENGINE_V1_2026-12-23.md
- Create: docs/checkpoints/MASTER_CHECKPOINT_ADDENDUM_2026-12-23_SDE_BLACKBOX_CORE_LOOP.md

- [ ] RED: test Blackbox discovery → SDE queue → real SDE adapter → Journal Writer/Validator → Blackbox research reference, including NO_TRADE and entered/resolved paths.
- [ ] GREEN: close only the verified core-loop gaps; preserve unsupported adapter blockers explicitly.
- [ ] Run exact-head focused tests and full repository regression; record commit SHA and workflow results.
- [ ] Perform the authorized 2021–2024 research run only after code/CI passes; verify 2025 was not read.
- [ ] Keep all PRs Draft/Open/Unmerged and do not deploy or activate orders.

