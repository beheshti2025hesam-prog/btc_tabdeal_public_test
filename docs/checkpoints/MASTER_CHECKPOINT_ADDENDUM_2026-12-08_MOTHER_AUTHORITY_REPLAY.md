# Master Checkpoint Addendum — Mother Authority & Journal Replay — 2026-12-08

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Parent integration:** PR #595, branch `integration/range-mother-holdout-20261207`  
**Isolated follow-on:** PR #598, branch `feat/mother-authority-contract-v1-20261208`  
**Exact validated head:** `c9565d53ec1fd27d8277855159c979a7d19ac67f`  
**State:** Draft/HOLD; no merge or deployment. Follow-on evidence: [PR #599 — persisted Mother runtime → Journal → Replay E2E](https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/599).

## Work completed on the isolated branch

1. **Mother authority contract v1**
   - Mother remains the sole final arbiter.
   - Candidate and legacy Proposal directions are separately represented.
   - A LONG/SHORT disagreement adds `MOTHER_CANDIDATE_PROPOSAL_CONFLICT` and fails closed to `NO_TRADE / NONE`.
   - Candidate cannot override Proposal or bypass Confirmation/Risk.
   - No thresholds, scoring, family eligibility, or execution policy were relaxed.

2. **Trace and journal preservation**
   - The orchestration trace now carries the versioned Mother authority evidence from the Decision stage.
   - The complete authority object is included in the orchestration audit digest; the independent `MotherAuditWitnessV1` recomputes and verifies the same authority-bound digest. Altering the authority object without a matching digest is rejected.
   - Journal writer now records `candidate_direction`, `proposal_direction`, and `final_direction` separately. The legacy `direction` display field is retained for compatibility.
   - Journal events carry SHA-256 for the complete `gate_evidence` envelope and the complete event.
   - The evidence envelope now retains top-level Mother reason codes so replay can reconstruct the exact canonical reason union, including `reason_codes`, `gate_reasons`, and the `no_trade_reason` projection.
   - Top-level Mother reason codes are also included in the stable idempotency identity, so a reason-only change cannot be silently collapsed into an existing Journal event.

3. **Deterministic replay verifier**
   - New `core/orchestration/mother_decision_replay_v1.py` validates event/evidence hashes, reconstructs Candidate and Proposal directions, recomputes conflict classification, and validates the exact canonical journal reason set.
   - Replay distinguishes the Decision specialist's local result from the final Mother orchestrator result: a downstream Risk/Confirmation veto may turn a local direction into final `NO_TRADE`.
   - A directional final result is accepted only when it matches the legacy Proposal and Decision authority, Mother consensus agrees, and all seven required stage states are passed. Candidate cannot promote or reverse the Proposal.
   - Tampered or missing evidence returns `UNVERIFIABLE`.
   - Scope is deliberately bounded: it replays the stored Mother authority decision and stored gate-evidence envelope. It does not regenerate raw candles or recalculate indicators from hashes alone.

4. **Adversarial coverage**
   - Candidate LONG / Proposal SHORT and Candidate SHORT / Proposal LONG.
   - Candidate-only promotion attempt and aligned directional Proposal.
   - Downstream Mother Risk veto after a local directional Decision result.
   - Persisted append-only Journal round-trip and deterministic replay.
   - Injected/missing reason codes, malformed Candidate, altered/missing evidence, and authority-digest tampering.

## Exact-head validation

GitHub Actions for final code head `a60d22c678ec526dcddfb6cc62ba852d105a84d0`:

- Full repository pytest: **1,889 passed, 84 subtests passed**.
- Native dashboard path: **PASS**.
- Browser render smoke: **PASS**.
- Exact-head checks: **3/3 successful**.
- The current exact head has no failing checks. Earlier intermediate commits exposed an audit/witness digest mismatch after the authority object was added; the witness was updated and the current full suite confirms the correction.

These checks validate PR #598's final code head. They do not constitute an independent review of the integrated PR #595 stack or a live-VPS run of the new branch.

## Remaining acceptance gates — still open

- Persist the exact raw market/news source-file digests inside the Journal evidence envelope and provide immutable, independently addressable source artifacts so Replay can retrieve and validate original bytes rather than relying on an external run report.
- On a live snapshot that actually emits a Trend candidate, assert its exact source-byte binding alongside Range. The current live snapshot emitted zero Trend candidates; the deterministic persisted fixture proves the candidate path and shared-snapshot binding separately.
- Full data-to-decision replay from independently addressable immutable raw market/news source bytes, including recomputation of indicators and family outputs. Current replay verifies the stored authority/evidence envelope and exact journal reason set; it does not regenerate raw candles or indicators from hashes alone.
- Independent human review of the exact combined head. No independent review submission exists yet; automated CI and internal code inspection do not substitute for it.
- Independent human review of the exact combined head remains required; CI and internal review are not a substitute.

## Follow-on integration proof — PR #599

The first end-to-end gap is now closed by the follow-on PR #599:
- A no-mock integration test runs persisted Gate.io-format candles and a digest-verified News snapshot through all seven Mother specialists, witness, append-only Journal writer, and deterministic Replay.
- The deterministic fixture emits one Trend Candidate; the test verifies the Trend Candidate and Range result share the same family snapshot, independently recomputes MarketData batch provenance and direct-family input-window hashes, rejects tampered evidence, and verifies exact-event append idempotency.
- The exact production VPS candle files (1m/15m/1h/4h) and News snapshot were also run through the same pipeline in a disposable temporary checkout and temporary Journal. Replay returned `VERIFIED`; the final Mother decision was `NO_TRADE` because Market Structure was `UNKNOWN`, Confirmation `UNCONFIRMED`, and Risk `REJECTED`. This was the correct fail-closed result; execution and orders remained disabled.
- Exact production source SHA-256 values, run details, and limits are recorded in [the PR #599 Master Checkpoint addendum](https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/blob/feat/mother-runtime-journal-e2e-v1-20261208/docs/checkpoints/MASTER_CHECKPOINT_ADDENDUM_2026-12-08_MOTHER_RUNTIME_JOURNAL_E2E.md).
- PR #599 exact code head `2e6b01a4c88a4111ad45ddd0dadc73c03a7a20fa`: **1,890 passed, 84 subtests passed**, Native Dashboard PASS, Browser Render PASS, CI 3/3. Latest PR head contains checkpoint-only documentation commits after that validated code head.
- PR #599 remains Draft/HOLD and unmerged. The dirty VPS checkout was never switched or modified; the exact branch archive ran in a separate disposable temporary directory.

## Safety / no-regression boundary

- PR #598 remains Draft and stacked on PR #595.
- PR #595 remains Draft/HOLD.
- No merge to main, deployment, release-pointer change, service/timer/feed mutation, production journal write, policy/threshold mutation, Paper/Live authority, order, leverage, or capital movement.
- Do not duplicate the shared-snapshot Range path, existing News/Risk fixtures, or the existing Mother journal writer/projection. Extend the current implementations only.
- No changes were made to the dirty VPS checkout; it remains on its previously observed branch with uncommitted/untracked work. The isolated GitHub branch is the only code-bearing change in this addendum.
