# HES Strategy Arithmetic & Risk Maturity — 2026-12-11

## Scope and safety boundary

This is an isolated candidate based on release commit `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8` on branch `fix/hes-strategy-decimal-risk-maturity-v1-20261211`, tracked in Draft PR #613. The production checkout (`30794d906e2a8ec4ea401c967c32bee1b1c08164`) and active release pointer (`/opt/hes-trade-agent/current -> releases/6f03a3fd...`) were not modified. No service, timer, production artifact, release pointer, trade, or order was changed. No merge or deployment is authorized.

## Implemented P0 corrections

1. Added `core/risk/decimal_math.py` as a small shared finite-Decimal parsing and high-precision ratio contract. It rejects booleans, unsupported types, NaN, infinities, and non-positive denominators. Policy-floor comparison uses exact Decimal cross-multiplication rather than rounded division, preventing a tiny below-floor value from rounding up to equality.
2. Fixed Precision Entry's exact-3R binary-float boundary defect. Geometry and the 3R comparison now use Decimal; the policy floor remains exactly 3.0. The output schema remains float-compatible after validation.
3. Applied the shared Decimal contract to the provenance-bound strategy entry-context builder and verifier, including LONG/SHORT entry-zone geometry.
4. Applied the same contract to the forward Trend risk-evidence gate and Signal Agent geometry check.
5. Converted Range's final entry/stop/target construction and gross/net cost-adjusted ratio gate to Decimal arithmetic. The research-only net floor remains `MIN_NET_RR_RESEARCH` (1.20); it was not promoted or changed.
6. Hardened the legacy `core/risk/boundary.py::RiskPolicy`: only typed LONG/SHORT enum decisions can pass; NO_TRADE, unknown decisions, non-RiskInput values, booleans, non-numeric values and non-finite numbers veto.
7. Hardened active `RiskGateV1` / `RiskPolicyV1`: malformed/non-iterable checks, non-RiskCheck values, invalid states, empty evidence references, naive/future timestamps, duplicate check names, UNKNOWN or FAIL evidence all fail closed. A custom policy cannot return approval with malformed/non-PASS checks, substitute a different check set, or change the observed timestamp/confirmation context.
8. Expanded the active RiskPolicy's mandatory evidence set to include `portfolio_exposure`, `account_equity_and_sizing`, and `execution_cost_model` in addition to confirmation, risk context, directional geometry, RR, and execution-disabled proof. Missing any of the eight checks now rejects.
9. Made the paper portfolio assumption explicit in `paper_risk_context_v1.json`: `SINGLE_POSITION_PAPER_PROXY_NO_OPEN_POSITIONS_ASSUMED`, max concurrent paper positions = 1. This is a simulation assumption, not a verified open-position ledger. Multi-position exposure remains unauthorized until a journal-derived portfolio snapshot is integrated. The strategy evidence provider that lacks account/portfolio/cost context remains fail-closed rather than fabricating those checks.

## Position sizing and capital-risk status

`core/risk/position_sizing.py` was deliberately not rewritten. The preceding independent audit compared its float outputs with a Decimal reference across LONG/SHORT and multiple price scales; relative quantity discrepancy was approximately `1e-14` to `3e-13` percent, with no demonstrated operational defect. Its cost-aware sizing formula includes stop fraction plus round-trip fee/slippage assumptions. The paper configuration remains assumptions only, not verified account or venue parameters.

The current repository has one production call site for `size_position` in `forward/strategy_gate_pipeline_v1.py`. Range remains research-only and Trend candidate generation remains locked; Indicator is not an active router profile. Do not create duplicate per-family sizing implementations or authorize inactive families merely to increase call-site count. A single family-independent sizing/risk contract must be reused when those candidate lanes are formally integrated and authorized.

Venue tick-size, quantity-step, minimum quantity/notional and contract-multiplier quantization are still absent. Do not invent them: analysis currently uses Gate.io public Spot, while execution venue/instrument metadata must be separately verified before implementing order-quantity quantization. Spot proxy does not establish futures funding or leverage costs.

## Validation evidence

- Focused risk + strategy + forward RiskPolicy/RiskGate/Signal integration regression: **386 passed, 71 subtests passed**.
- Full repository regression: **1,815 passed, 106 subtests passed** with no failures on the latest full run.
- Paper-only position sizing, execution gate, strategy-family lane, Indicator forward-Paper, Mother family projection and Paper Evaluator/Journal linkage tests: **44 passed, 42 subtests passed**.
- Deterministic exact-boundary stress: **100,000/100,000** constructed exact-3R LONG/SHORT contexts accepted by `_valid_context`; zero rejected. These are synthetic boundary vectors, not market observations or live rejection rates.
- `git diff --check`: passed.

## Remaining maturity gates

1. Independent review of the exact candidate commit and changed-file contract.
2. Re-run exact-head GitHub CI on the final code/documentation head.
3. Paper-only end-to-end candidate → confirmation → Risk Gate → sizing → Journal replay across the authorized strategy lanes; prove identical source snapshots, stable decisions and deterministic replay.
4. Replace the single-position assumption with a journal-derived portfolio exposure snapshot before allowing multiple concurrent paper positions or any Live authority.
5. Verify the family-wide shared capital/risk/sizing contract before any family activation. Preserve Risk Gate veto and NO TRADE.
6. Add tick/lot/min-notional/contract constraints only from authoritative execution-instrument metadata, then adversarially test quantity rounding and worst-case risk after rounding.
7. Independent evidence-based acceptance before any merge or deployment.

No thresholds were relaxed. No live trading, order execution, capital movement, merge, or deployment occurred.