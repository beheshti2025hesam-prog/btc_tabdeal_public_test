# HES Paper Lifecycle Runtime — Master Checkpoint

**Date:** 2026-12-11  
**Project:** HES Trade Agent / Mother Agent  
**PR:** #617 — feat: opt-in Paper lifecycle runtime and RiskGate integration  
**PR URL:** https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/617  
**Branch:** feat/hes-paper-lifecycle-runtime-v1-20261211  
**Base:** feat/hes-paper-lifecycle-bridge-v1-20261211 (PR #616)  
**Validated implementation head:** e06609ee14d3e55d950484233583dca3f789b134  
**Status:** OPEN / DRAFT / HOLD / UNMERGED

## What changed

Connected the active Strategy V2 evaluator to the existing Paper Lifecycle Bridge through a small opt-in runtime adapter:

- New module: forward/paper_lifecycle_runtime_v1.py.
- Existing evaluator: scripts/run_strategy_policy_v2_forward_eval.py, using a testable helper and the existing candidate journal, canonical Gate.io bars, and data paths.
- Existing RiskGate: forward/strategy_gate_pipeline_v1.py now accepts the single verified portfolio_exposure RiskCheck from the runtime.
- Existing components reused: PaperLifecycleBridgeV1, PaperNextBarFillEngineV1, PaperPositionLedgerV1, RiskCheck, RiskGateV1, RiskPolicyV1, sealed JSONL reader.
- No second lifecycle journal, cursor, state file, or framework was added.

## Safety contract

1. Default remains disabled: forward/paper_risk_context_v1.json has enabled=false and activation_watermark_epoch=null. No runtime activation has occurred.
2. Activation watermark is exclusive: only candidate_time strictly greater than the operator-supplied watermark can be processed.
3. New Paper fills use only the immediate next closed Gate.io public Spot BTC_USDT 15m bar. Delayed candidates are never backfilled.
4. Fill price comes from next-bar open plus adverse slippage; existing conservative stop/target handling is reused.
5. Existing open positions resume from the append-only ledger. Ledger history prevents same-candle re-entry after an exit and process restart.
6. More than one eligible candidate for the same candle blocks UNKNOWN; no arbitrary candidate ordering or selection.
7. Maximum one open Paper position and maximum three actual Paper entries per UTC day. The three-entry ceiling cannot be relaxed through config.
8. Market freshness is checked against current UTC wall-clock time, separately from the candle observation timestamp; maximum permitted age is 900 seconds and cannot be relaxed.
9. Candidate journal read is bounded to the newest 2,048 records. If an open candidate identity is outside that window, block UNKNOWN.
10. Missing/corrupt/stale/future/gapped/unverified ledger or market evidence, unsafe symlink paths, or missing open-candidate identity never yields PASS. Verified exposure or daily-cap breach yields FAIL.
11. Candidate must be explicitly preapproval-paper-eligible, with live execution and order flags false; decision_authority and risk_gate_bypass must be false. Runtime and bridge both enforce the boundary.
12. Existing theoretical candidate/outcome journals, reference prices, state file, and acceptance cohort remain unchanged.

## Exact validation evidence on implementation head

- HES Full Regression Gate: SUCCESS.
- Full repository suite: **1,890 passed; 106 subtests passed**.
- Gate.io Dashboard Full Repository Regression: SUCCESS.
- Dashboard Single Path: SUCCESS.
- Browser Render Smoke: SUCCESS.
- The checkpoint-only documentation head 816ec9ad85d44803522997f0fb20047f500c13c3 was also revalidated at its exact head: HES Full Regression Gate SUCCESS; full repository suite 1,890 passed +106 subtests; Dashboard Single Path SUCCESS; Browser Render Smoke SUCCESS.

## Explicitly not done

- No merge or deployment.
- No VPS, service, timer, or production filesystem changes.
- No live exchange calls, live orders, or real capital.
- No activation of the Paper runtime; config remains disabled.
- No dashboard visualization of Paper positions yet.

## Next steps

1. Resolve upstream Mother arbitration so the runtime receives at most one eligible candidate per candle; until then multiple candidates safely produce UNKNOWN / NO TRADE.
2. Add Paper open-position, realized/unrealized PnL, exposure, daily-entry count, and RiskGate state to the dashboard using the existing report/ledger; do not create duplicate journals.
3. Independently review the full #613 → #617 chain and exact heads before considering merge.
4. Only after explicit user approval, initialize a regular empty Paper ledger, set an exclusive activation watermark, and enable Paper runtime. Live execution remains prohibited by this path.

**Delivery target remains 2027-01-21.**
