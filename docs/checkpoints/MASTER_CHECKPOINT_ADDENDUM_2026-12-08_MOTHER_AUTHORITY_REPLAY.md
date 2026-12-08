# Master Checkpoint Addendum — Mother Authority & Journal Replay — 2026-12-08

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Parent integration:** PR #595, branch `integration/range-mother-holdout-20261207`  
**Isolated follow-on:** PR #598, branch `feat/mother-authority-contract-v1-20261208`  
**Exact validated head:** `a60d22c678ec526dcddfb6cc62ba852d105a84d0`  
**State:** Draft/HOLD; no merge or deployment.

## Work completed on the isolated branch

1. **Mother authority contract v1**
   - Mother remains the sole final arbiter.
   - Candidate and legacy Proposal directions are separately represented.
   - A LONG/SHORT disagreement adds `MOTHER_CANDIDATE_PROPOSAL_CONFLICT` and fails closed to `NO_TRADE / NONE`.
   - Candidate cannot override Proposal or bypass Confirmation/Risk.
   - No thresholds, scoring, family eligibility, or execution policy were relaxed.

2. **Trace and journal preservation**
   - The orchestration trace now carries the versioned Mother authority evidence from the Decision stage.
   - Journal writer now records `candidate_direction`, `proposal_direction`, and `final_direction` separately. The legacy `direction` display field is retained for compatibility.
   - Journal events carry SHA-256 for the complete `gate_evidence` envelope and the complete event.

3. **Deterministic replay verifier**
   - New `core/orchestration/mother_decision_replay_v1.py` validates event/evidence hashes, reconstructs Candidate and Proposal directions, recomputes conflict classification, checks the conflict reason, and verifies the fail-closed final decision.
   - Tampered or missing evidence returns `UNVERIFIABLE`.
   - Scope is deliberately bounded: it replays the stored Mother authority decision and stored gate-evidence envelope. It does not regenerate raw candles or recalculate indicators from hashes alone.

4. **Adversarial coverage**
   - Candidate LONG / Proposal SHORT.
   - Candidate SHORT / Proposal LONG.
   - Candidate-only and Proposal-only cases.
   - Aligned directions and neither directional.
   - Journal replay, tamper rejection, and orchestration-trace preservation.

## Exact-head validation

GitHub Actions for final code head `a60d22c678ec526dcddfb6cc62ba852d105a84d0`:

- Full repository pytest: **1,882 passed, 84 subtests passed**.
- Native dashboard path: **PASS**.
- Browser render smoke: **PASS**.
- Exact-head checks: **3/3 successful**.

These checks validate PR #598's final code head. They do not constitute an independent review of the integrated PR #595 stack or a live-VPS run of the new branch.

## Remaining acceptance gates — still open

- Real, no-mock end-to-end run on one canonical snapshot through actual News → Confirmation → Risk → Mother → append-only Journal → replay, including altered/missing evidence rejection.
- Strong same-source-byte binding across Trend Candidate, Range result, family matrix, and canonical MarketData batch hashes.
- Full replay of the complete recorded final decision and complete reason set against independently addressable immutable source evidence. Current replay is the narrower stored-authority-envelope verifier described above.
- Independent review of the exact combined head.
- Regression and exact-head CI after any changes needed for the remaining gates.

## Safety / no-regression boundary

- PR #598 remains Draft and stacked on PR #595.
- PR #595 remains Draft/HOLD.
- No merge to main, deployment, release-pointer change, service/timer/feed mutation, production journal write, policy/threshold mutation, Paper/Live authority, order, leverage, or capital movement.
- Do not duplicate the shared-snapshot Range path, existing News/Risk fixtures, or the existing Mother journal writer/projection. Extend the current implementations only.
- No changes were made to the dirty VPS checkout; it remains on its previously observed branch with uncommitted/untracked work. The isolated GitHub branch is the only code-bearing change in this addendum.
