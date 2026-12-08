# Master Checkpoint Addendum — Persisted Mother Runtime → Journal → Replay E2E — 2026-12-08

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Parent:** PR #598, branch `feat/mother-authority-contract-v1-20261208`  
**Isolated follow-on branch:** `feat/mother-runtime-journal-e2e-v1-20261208`  
**Scope:** No-mock integration proof of the existing persisted-data runtime, Mother witness, append-only Journal writer, and deterministic Replay.  
**Final validated head:** `c837b11dbfc0fde523e36d3bdbf5a2a7a20559f6`  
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

The first strengthened CI run found one test-only assertion error (1 failed, 1,889 passed, 84 subtests passed): the test compared the direct family lane's normalized-dictionary hash with the legacy Observer helper's list-based hash. These are distinct canonicalization contracts. The test was corrected to independently recompute the direct family lane's exact normalization and hash; no production code or policy was changed. The corrected final exact-head run is green: **1,890 passed, 84 subtests passed**; Native Dashboard **PASS**; Browser Render **PASS**; exact-head CI **3/3 successful**.

## Important scope qualification

This is a no-mock end-to-end test over deterministic persisted fixtures in the canonical Gate.io data format. It is **not** a claim that the fixture candles are an exchange capture, nor does it close the remaining live-source-byte acceptance gate. The production VPS feed was inspected read-only to confirm that a fresh canonical source is available for a later isolated run.

## Read-only VPS source availability observation

Observed from `/opt/hes-trade-agent` on 2026-12-08 around 09:17 UTC; no files, services, timers, feeds, journals, or Git state were changed.

| Feed | Records | Bytes | Last-close age | SHA-256 |
|---|---:|---:|---:|---|
| Gate.io BTC_USDT 1m | 20,195 | 6,743,044 | 5s | `5901ca796665605f795ebb829e3b82fc900ed8434a2d14887ce4cba43116c45f` |
| Gate.io BTC_USDT 15m | 3,565 | 1,200,328 | 125s | `4cea2759d837f7775c1f047d06825b1af6b4e336686ef99fa5672b724999d02c` |
| Gate.io BTC_USDT 1h | 1,577 | 530,454 | 1,025s | `8cfae233ff32a9438b595590ed28957191d4a2884265549031ba57ab1c3e27cf` |
| Gate.io BTC_USDT 4h | 769 | 259,648 | 4,625s | `777593d9658b1fccf93a159c70ddb32c996fab466594e609487e61ae7d62ce6c` |

All four tail records reported the expected `hes_global_candle_v1` schema, `gateio_public_spot` source, `BTC_USDT` symbol, and `closed=true`. The 1m feed is stored with sealed segments.

The News Monitor snapshot was present and parsed with:
- schema `hes.news_monitor_snapshot.v1`
- monitor status `OK`
- last poll `2026-12-08T09:16:11Z`
- snapshot file SHA-256 `74e579b6ec4d4b4f205aa8c407507d623d9a297f75e4de952ee7ac7e167da45d`

## Isolation and dirty-checkout boundary

The VPS checkout remains untouched and dirty:
- branch: `feat/no-trade-counterfactual-maturity-v2`
- HEAD: `30794d906e2a8ec4ea401c967c32bee1b1c08164`
- numerous pre-existing modified and untracked paths remain.

The isolated GitHub branch is the only code-bearing change. Do not copy, reset, clean, switch, or test by mutating the dirty VPS checkout. Do not run this new branch on the VPS until a separate isolated execution method and its cleanup boundary are reviewed.

## Remaining acceptance gates

- Run this same no-mock pipeline against the exact captured VPS Gate.io candle bytes and verified News snapshot bytes in an isolated environment, preserving source SHA-256 values.
- Repeat the same-source-content proof with the exact captured VPS candle bytes. The deterministic integration test now independently recomputes the persisted-row MarketData batch hashes and Range input-window hashes, and checks the Trend Candidate and Range result share the family snapshot; this still does not bind the exact production VPS file bytes.
- Expand the replay boundary to recompute raw-candle/indicator/family results from independently addressable immutable market/news bytes; current replay validates the stored decision evidence envelope.
- Independent human review of the exact combined head.
- Exact-head full regression after the above changes.

## Safety

No merge, VPS checkout modification, service/timer/feed mutation, production Journal write, policy/threshold mutation, Paper/Live authority increase, order, leverage, or capital movement. PR remains Draft/HOLD.
