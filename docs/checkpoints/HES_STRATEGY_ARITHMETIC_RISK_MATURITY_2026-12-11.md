# HES Strategy Arithmetic & Risk Maturity — 2026-12-11

## Scope and safety boundary

This is an isolated candidate based on release commit `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8` on branch `fix/hes-strategy-decimal-risk-maturity-v1-20261211`. The production checkout (`30794d906e2a8ec4ea401c967c32bee1b1c08164`) and active release pointer (`/opt/hes-trade-agent/current -> releases/6f03a3fd...`) were not modified. No service, timer, config, production artifact, release pointer, trade, or order was changed. No merge or deployment is authorized.

## Implemented P0 corrections

1. Added `core/risk/decimal_math.py` as a small shared finite-Decimal parsing and high-precision ratio contract. It rejects booleans, unsupported types, NaN, infinities, and non-positive denominators.
2. Fixed Precision Entry's exact-3R binary-float boundary defect. Geometry and the 3R comparison now use Decimal; the policy floor remains exactly 3.0. The output schema remains float-compatible after validation.
3. Applied the shared Decimal ratio contract to the provenance-bound strategy entry-context builder and verifier, including LONG/SHORT entry-zone geometry.
4. Applied the same contract to the forward Trend risk-evidence gate and Signal Agent geometry check.
5. Converted Range's final entry/stop/target construction and gross/net cost-adjusted ratio gate to Decimal arithmetic. The research-only net floor remains `MIN_NET_RR_RESEARCH` (1.20); it was not promoted or changed.
6. Hardened the legacy `RiskPolicy`: only typed LONG/SHORT enum decisions can pass; NO_TRADE, unknown decisions, non-RiskInput values, booleans, non-numeric values and non-finite numbers veto. Existing risk thresholds are unchanged.

## Position sizing and capital-risk status

`core/risk/position_sizing.py` was deliberately not rewritten. The preceding independent audit compared its float outputs with a Decimal reference across LONG/SHORT and multiple price scales; relative quantity discrepancy was approximately `1e-14` to `3e-13` percent, with no demonstrated operational defect. Its cost-aware sizing formula includes stop fraction plus round-trip fee/slippage assumptions. The paper configuration remains assumptions only, not verified account or venue parameters.

The current repository has one production call site for `size_position` in `forward/strategy_gate_pipeline_v1.py`. Range remains research-only and Trend candidate generation remains locked; Indicator is not an active router profile. Do not create duplicate per-family sizing implementations or authorize inactive families merely to increase call-site count. A single family-independent sizing/risk contract must be reused when those candidate lanes are formally integrated and authorized.

Venue tick-size, quantity-step, minimum quantity/notional and contract-multiplier quantization are still absent. Do not invent them: analysis currently uses Gate.io public Spot, while execution venue/instrument metadata must be separately verified before implementing order-quantity quantization. Spot proxy does not establish futures funding or leverage costs.

## Validation evidence

- Focused risk + strategy regression: **331 passed, 71 subtests passed**.
- Full repository regression: **1,800 passed, 106 subtests; one unrelated failure** in `tests/test_mother_chat_v1.py::test_http_chat_routes_require_auth_and_preserve_read_only_boundary` (`MARKET_REVIEW` returned instead of `EXPLAIN_DECISION`). The exact same test fails on the untouched baseline worktree at `6f03a3fd...` with the same assertion, so it is pre-existing and unrelated to this candidate.
- Deterministic exact-boundary stress: **100,000/100,000** constructed exact-3R LONG/SHORT contexts accepted by `_valid_context`; zero rejected. These are synthetic boundary vectors, not market observations or live rejection rates.
- `git diff --check`: passed.

## Remaining maturity gates

1. Independent review of the exact candidate commit and changed-file contract.
2. Re-run focused/full regression on the final reviewed head; retain the known baseline Mother-chat failure as separately tracked.
3. Paper-only end-to-end candidate → confirmation → Risk Gate → sizing → Journal replay across the authorized strategy lanes; prove identical source snapshots, stable decisions and deterministic replay.
4. Verify the family-wide shared capital/risk/sizing contract before any family activation. Preserve Risk Gate veto and NO TRADE.
5. Add tick/lot/min-notional/contract constraints only from authoritative execution-instrument metadata, then adversarially test quantity rounding and worst-case risk after rounding.
6. Independent evidence-based acceptance before any merge or deployment.

No thresholds were relaxed. No live trading, order execution, capital movement, merge, or deployment occurred.