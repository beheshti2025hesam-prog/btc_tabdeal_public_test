# Master Checkpoint Addendum — Persisted Mother Runtime → Journal → Replay E2E — 2026-12-08

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Parent:** PR #598, branch `feat/mother-authority-contract-v1-20261208`  
**Isolated follow-on branch:** `feat/mother-runtime-journal-e2e-v1-20261208`  
**Scope:** No-mock integration proof of the existing persisted-data runtime, Mother witness, append-only Journal writer, and deterministic Replay.  
**Final validated head:** `2e6b01a4c88a4111ad45ddd0dadc73c03a7a20fa`  
**State:** Draft/HOLD; no merge or deployment.

## Implemented on the isolated follow-on branch

Added `tests/strategy/test_mother_persisted_runtime_journal_e2e_v1.py`.

The test writes canonical Gate.io-format closed-candle JSONL files (1m, 15m, 1h, 4h) and a self-consistent News Monitor snapshot into a temporary test root. It then invokes the production path without replacing evaluators or specialists:

1. `LiveMarketContextV1` and the real closed-candle reader load the persisted files.
2. The real News snapshot loader validates snapshot and brief digests.
3. All seven live Mother specialists run through the existing registry.
4. Mother consensus and `MotherAuditWitnessV1` execute.
5. The existing `run_once` writer appends one event to a temporary append-only Journal.
6. The deterministic replay verifier validates the persisted event.
7. The test reloads the same persisted rows independently, recomputes canonical MarketData batch provenance and Range input-window hashes, and requires exact equality with the Journal and family matrix. It requires the Trend family to produce one real candidate on this deterministic fixture and verifies that Trend and Range remain attached to the same family snapshot. A tampered evidence envelope is rejected, and re-appending the exact same event is idempotent.

The test uses no mocks for market readers, News validation, family evaluation, Confirmation, Risk, Mother, witness, journal writer, or replay. It only redirects the News snapshot path to the temporary fixture. The direct family lane's input-window hash uses its own normalized-dictionary canonicalization; the legacy Range Observer helper uses a different list-based canonicalization. The test now independently recomputes the direct-family contract rather than incorrectly comparing these two distinct hash formats.

## CI finding and correction

The first strengthened CI run found one test-only assertion error (1 failed, 1,889 passed, 84 subtests passed): the test compared the direct family lane's normalized-dictionary hash with the legacy Observer helper's list-based hash. These are distinct canonicalization contracts. The test was corrected to independently recompute the direct family lane's exact normalization and hash; no production code or policy was changed. The corrected code-head run is green: **1,890 passed, 84 subtests passed**; Native Dashboard **PASS**; Browser Render **PASS**; exact-head CI **3/3 successful**. The subsequent checkpoint-only commit `2e6b01a4` was also revalidated: **1,890 passed, 84 subtests passed**, Native Dashboard **PASS**, Browser Render **PASS**, exact-head CI **3/3 successful**.

## Important scope qualification

This is a no-mock end-to-end test over deterministic persisted fixtures in the canonical Gate.io data format. In addition, the same production pipeline was executed successfully against the exact VPS candle and News snapshot bytes in a temporary isolated checkout at the exact PR head. No production checkout or production Journal was touched. The two forms of evidence are distinguished below.

## Exact VPS-source end-to-end run (completed)

**Time:** 2026-12-08 09:31:19 UTC  
**Code:** exact PR branch commit `56d5f2474366da2a8bf7537dabd102d5a22ea042`  
**Method:** Downloaded the exact commit archive into a temporary directory, copied the production source bytes into a separate temporary data root, copied the News Monitor snapshot into that same isolated root, and ran the real production `run_once` → append-only Journal → deterministic Replay path. Temporary workspace was automatically removed after completion.

No mocks, no production Journal writes, and no edits to the dirty VPS checkout.

| Exact source file | Records | Bytes | SHA-256 |
|---|---:|---:|---|
| Gate.io BTC_USDT 1m | 20,213 | 6,749,062 | `88f24acf03e794a3a9e416054ed56e96d19943289126868aa000f6f501806b68` |
| Gate.io BTC_USDT 15m | 3,566 | 1,200,667 | `cd22b4d545579080ed737caf9364f66cf3a7905919f0bf50290f4e9b8c8a3e59` |
| Gate.io BTC_USDT 1h | 1,577 | 530,454 | `8cfae233ff32a9438b595590ed28957191d4a2884265549031ba57ab1c3e27cf` |
| Gate.io BTC_USDT 4h | 769 | 259,648 | `777593d9658b1fccf93a159c70ddb32c996fab466594e609487e61ae7d62ce6c` |
| News Monitor snapshot | — | 164,617 | `edb6767991ab7f7886f8c41571efb1a11be4d4869407614d349777cd72c40c89` |

All market feeds were read as `gateio_public_spot`, `BTC_USDT`, and the final candle was closed. News snapshot validation returned `READY`.

**Observed result:**
- Runtime status: `PASS`
- Exactly one event written to a temporary Journal.
- Final Mother decision: `NO_TRADE`.
- Replay: `VERIFIED`, decision exactly reconstructed as `NO_TRADE`.
- Independently reloaded MarketData batch provenance exactly matched the Journal provenance.
- Range result snapshot hash matched the shared family snapshot hash.
- Trend candidate count on this actual market snapshot: `0`; therefore there was no live Trend Candidate whose source binding could be asserted in this run. The deterministic integration fixture separately produced one real Trend candidate and verified its shared snapshot binding.
- Mother execution remained disabled; `orders_placed=false`.

Stage results:
- Data Quality: `PASS`
- Market Structure: `UNKNOWN`
- Signal: `PASS`
- Confirmation: `UNCONFIRMED`
- Risk: `REJECTED`
- Decision: `DECIDED`
- Evaluation: `BLOCKED`

The `NO_TRADE` outcome is the correct fail-closed behavior for this observed evidence state; it is not counted as a failed test or a forced trade. This run proves the live source bytes can pass through the production Mother → Journal → Replay path, but it does not yet make Replay independently regenerate indicators and family outputs from raw bytes.

## Isolation and dirty-checkout boundary

The VPS checkout remains untouched and dirty:
- branch: `feat/no-trade-counterfactual-maturity-v2`
- HEAD: `30794d906e2a8ec4ea401c967c32bee1b1c08164`
- numerous pre-existing modified and untracked paths remain.

The isolated GitHub branch is the only code-bearing change. The exact branch commit was executed on the VPS only through a temporary codeload archive under a disposable temporary directory, with copied data/news inputs and a temporary Journal; cleanup completed automatically. The dirty VPS checkout was never switched, copied over, reset, cleaned, or modified. Continue to treat that dirty checkout as off-limits.

## Remaining acceptance gates

- Extend the raw-source digest binding into the persisted Journal envelope so a later independent Replay can retrieve and revalidate the exact source bytes without relying on this run's external report.
- On a live snapshot that actually emits a Trend candidate, assert its exact source-byte binding alongside Range. The current live snapshot emitted zero Trend candidates; the deterministic persisted fixture proves the candidate path separately.
- Expand the replay boundary to recompute raw-candle/indicator/family results from independently addressable immutable market/news bytes; current replay validates the stored decision evidence envelope.
- Independent human review of the exact combined head.
- Exact-head full regression after any further changes. Current exact head `2e6b01a4` has 1,890 passed, 84 subtests passed, Native Dashboard PASS, Browser Render PASS, and CI 3/3.

## Safety

No merge, VPS checkout modification, service/timer/feed mutation, production Journal write, policy/threshold mutation, Paper/Live authority increase, order, leverage, or capital movement. PR remains Draft/HOLD.
