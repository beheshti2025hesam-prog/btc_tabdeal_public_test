# SDE-01 — Strategy Discovery Engine Charter (V1)

**Status:** Research-only charter. Created 2026-12-20 UTC. No strategy is approved or promoted by this document.

## Mission

Build a repeatable, auditable research process that discovers genuinely distinct trading hypotheses from Gate.io Spot BTC_USDT historical data, evaluates them across bullish, bearish, and range regimes, and rejects weak ideas without tuning them after seeing outcomes.

SDE is a research coordinator and evidence registry. It does not generate production candidates, arbitrate live strategies, control Mother, bypass Risk Gate, activate Paper/Live execution, or place orders.

## Why this starts with an inventory, not another strategy

The repository already contains independent studies of EMA pullback, wick sweep/reversal, failed Donchian breakout, Bollinger re-entry, Donchian swing trend, multi-symbol pullback, Indicator entry/exit diagnostics, and historical candidate evaluation. SDE must reuse those artifacts and must not rename, duplicate, or silently retest rejected hypotheses.

The initial registry is in `reports/research/SDE_01_EXISTING_HYPOTHESIS_REGISTRY_V1_2026-12-20.json`. Registry status is evidence status, not a promotion decision.

## Data policy

### Discovery dataset

- Primary instrument: Gate.io Spot BTC_USDT.
- Base interval: closed 15-minute OHLCV bars; 1h and 4h bars may be derived only by deterministic UTC-aligned aggregation from the verified 15m series.
- Discovery window: 2021-01-01 through 2024-12-31 UTC.
- Existing verified historical archive: 2021-01 through 2025-12, 175,296 15m bars, 43,824 1h bars, and 10,956 4h bars, with dataset manifest SHA-256 `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- The archive combines official Gate.io monthly Spot-deals data through 2023-03 with the previously verified candle archive from 2023-04 onward. File-level provenance, continuity and hashes are documented in the historical-candidate-evaluation research.
- The 2021–2024 window is **discovery/development data, not untouched out-of-sample validation**. 2024 has already been used by prior experiments and is exploratory only.

### Holdout policy

- Do not call any previously inspected 2021–2024 period a fresh validation set.
- Do not repeatedly reuse 2025 or 2026 as a pristine global holdout: multiple existing research studies have already inspected or scored portions of those periods.
- Every new hypothesis must have its own preregistered, hash-pinned evaluation plan and a one-time untouched final period. Prefer prospective data collected after the hypothesis, evaluator, costs, and acceptance criteria are frozen.
- If a hypothesis has already influenced feature or rule selection through prior results, mark the relevant period contaminated/exploratory.
- No final win-rate, expectancy, or leverage claim may be based solely on in-sample discovery.

## Regime coverage

Every eligible hypothesis must declare its intended regime before scoring:

1. **Bull:** directional positive drift / rising structure.
2. **Bear:** directional negative drift / falling structure.
3. **Range:** bounded structure with low directional persistence.

Regime labels must be causal and computed using only information available at the decision timestamp. The regime classifier itself must be frozen and tested for look-ahead leakage. Do not force every strategy to trade every regime: a family may specialize in one regime, while the combined research portfolio must demonstrate coverage across all three. Report regime-specific results separately; never hide a weak regime inside a pooled average.

## Discovery method

SDE uses a staged funnel:

1. **Inventory:** map existing strategies, experiments, rejected hypotheses, datasets, costs, and known blind spots.
2. **Hypothesis generation:** propose structurally distinct price/volatility/market-structure mechanisms. A new name or parameter change is not a new hypothesis.
3. **Novelty check:** compare each idea against the registry and existing family rules. Reject duplicates and near-duplicates before coding.
4. **Preregistration:** freeze the question, causal features, exact signal/entry/exit rules, regime scope, direction, sample splits, costs, event handling, sample gate, statistical tests, and rejection conditions. Hash the preregistration before outcome scoring.
5. **Implementation:** write a deterministic, isolated research evaluator; no production imports with decision authority.
6. **Scoring:** use closed candles only, next-contiguous-open entries, conservative stop/target collision handling, adverse stop-gap fills, chronological non-overlap, and explicit censored/unscorable/rejected event records.
7. **Evaluation:** report gross and net results, win rate, mean R, profit factor, drawdown diagnostics, direction/regime splits, Wilson intervals, and calendar-month block-bootstrap intervals.
8. **Decision:** ACCEPT_FOR_FURTHER_VALIDATION, REJECT, or INSUFFICIENT_EVIDENCE. Never silently retune a rejected hypothesis.
9. **Prospective check:** only a hypothesis that passes its frozen development and exploratory gates may receive its one-time untouched final evaluation.

## Initial discovery portfolio

The first wave is an inventory-led programme, not an instruction to run 30 variations of one formula. The research queue should target genuinely different mechanisms:

- Trend continuation after volatility compression and expansion.
- Trend continuation after a structural pullback that does not rely on EMA reclaim.
- Trend exhaustion / failed continuation with causal swing failure.
- Range-edge rejection using normalized distance and close location, without Bollinger re-entry.
- Range rotation conditioned on failed acceptance outside a value boundary.
- Volatility-regime transition from compression to expansion.
- Multi-timeframe structure agreement with a single executable trigger.
- Gap/inefficiency repair only where the data resolution supports causal identification.
- Time-of-week or liquidity-cycle effects only if a robust, preregistered market microstructure rationale and adequate sample exist.

These are idea classes only, **not frozen strategies**. Each concrete hypothesis requires its own preregistration and novelty review. Do not create a 30-way parameter sweep. A target of 30 means 30 distinct, documented hypotheses over time, including rejected and underpowered hypotheses, not 30 attempts to manufacture a winner.

## Statistical and economic acceptance

- Minimum initial evidence gate: at least 100 independent resolved positions per claimed cohort, with direction and regime coverage reported. A 100-trade count alone is not proof of edge.
- Require positive net expectancy after all supported costs, net profit factor greater than 1, and a calendar-month block-bootstrap 95% confidence interval whose lower bound is above zero for any promotion recommendation.
- Report Wilson 95% intervals for win rate. Do not market a high win rate without its denominator, confidence interval, payoff ratio, and tail-loss profile.
- Correct for multiple hypothesis testing across the discovery programme (predeclared family-wise or false-discovery procedure). Preserve every tested hypothesis in the registry, including failures.
- Report sensitivity to realistic fee, spread, slippage, conversion and, where applicable, funding/borrow costs. Unverified stress assumptions must be labelled unverified, never represented as measured costs.
- Separate signal edge from execution economics. A strategy with positive gross edge but negative net expectancy is not accepted.

## Leverage 15x–20x: separate safety gate

The Spot archive is a reference price path, not historical Tabdeal futures/Professional Leverage execution data. The existing historical evaluator explicitly uses 1x baseline and does not simulate liquidation. Therefore SDE must **not** claim that a Spot backtest proves 15x–20x tradability.

Before any 15x or 20x simulation can be considered decision-grade, a separate instrument-specific model must be validated for:
- contract/reference/mark-price differences and intrabar mark-price paths;
- initial and maintenance margin tiers, liquidation fees, and liquidation trigger semantics;
- isolated/cross margin behavior and available collateral;
- exact account fee tier, spread, depth, slippage, and fill assumptions;
- funding/renewal/borrow costs where the actual instrument charges them;
- stop execution failure, gaps, partial fills, and adverse liquidation ordering.

Until those inputs are independently evidenced, leverage results are **scenario analysis only**. No live or Paper activation follows from SDE. Any eventual risk sizing must cap loss by account equity and stop distance; leverage is not a substitute for edge or risk control.

## Journal and reproducibility contract

Every evaluated event must be reconstructable and append-only, including SIGNAL, NO_TRADE/REJECTED with reason, entry eligibility, overlap exclusion, resolved outcome, or censoring. Bind at minimum:
- hypothesis ID and version;
- preregistration hash;
- evaluator/code hash;
- dataset manifest and relevant candle-slice hashes;
- regime classifier version/hash and decision-time label;
- candidate/event ID and deterministic ordering;
- cost-model version and each cost component;
- entry/exit timestamps, prices, fill classifications, direction, initial risk and gross/net R;
- all exclusion and rejection reasons;
- authority flags proving research-only execution isolation.

Use the existing Journal V2 and historical evaluator contracts where compatible; do not create a competing production journal or duplicate shared schemas. Any required schema gap must be documented and addressed in an isolated research adapter first.

## Safety and change boundaries

- Research-only. No production strategy changes, Mother changes, Risk Gate changes, Observer changes, production Journal mutation, execution configuration changes, scheduler/service changes, Paper activation, VPS deployment, merge to main, or live orders.
- Do not alter or weaken frozen existing hypotheses to improve results.
- Do not lower sample gates to reach 100 trades.
- Do not use future candles, future regime labels, same-candle close fills, or future-derived features.
- Keep rejected studies immutable and link new studies to their predecessors for auditability.

## Immediate implementation sequence

1. Preserve and validate the existing hypothesis registry.
2. Verify the 2021–2024 archive slice against the published manifest and exact coverage before any new scoring.
3. Build a causal, independently tested three-regime labelling module; compare labels against known market periods without tuning labels to strategy outcomes.
4. Conduct novelty review and preregister the first structurally new hypothesis in each regime.
5. Reuse the historical evaluator and Journal V2-compatible event contract; add only missing research-only adapters.
6. Run focused tests and full repository regression on an isolated draft branch.
7. Keep every result research-only until independent costs, statistical gates, and prospective validation pass.

## Current decision

SDE-01 charter and registry are documentation/control-plane foundations only. No new strategy has been scored, no 15x–20x leverage performance has been established, and no production authority is granted.

## Archive verification checkpoint — 2026-12-21

The first SDE implementation step is complete. The read-only validator
**scripts/validate_sde_gateio_archive_v1.py** verifies the exact frozen archive
against the charter's pinned manifest SHA-256, checks each JSONL file's SHA,
row count, first/last candle and closed-candle continuity, validates canonical
OHLCV fields, and reconstructs every 1h and 4h bar from its 15m source rows.

Verified result:
- Manifest SHA-256: **62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab** (exact match).
- 15m: 175,296 rows; file SHA-256 **f19f98f929791a3c4e3bb975a7388099aa57f0c436a254d580ffb3976f7c30b0**.
- 1h: 43,824 rows; file SHA-256 **72f533d6ffda777d3dd63a66fbcb0e61645efaa66af36549e4e56ca4e755a7c3**.
- 4h: 10,956 rows; file SHA-256 **80d51a713af7457df1500db302690cd050b297aa5053129cfb79dc6f525292ae**.
- The 2021–2024 discovery slice contains exactly 140,256 15m, 35,064 1h and 8,766 4h bars.
- All 43,824 1h and 10,956 4h bars exactly reconcile to their 15m source aggregation within the declared numeric tolerance; zero gaps, duplicates, malformed rows or aggregation mismatches.

Full machine-readable evidence is preserved in
**reports/research/SDE_01_ARCHIVE_VALIDATION_V1_2026-12-21.json**.

This proves archive integrity and time coverage only. It does not prove that
2021–2024 is untouched OOS; those years remain previously inspected discovery
data, and 2024 remains exploratory. No strategy was scored or promoted, and no
production, Mother, Risk, Paper, deployment or execution authority changed.

**Next SDE step:** implement and independently test a causal bull/bear/range
regime labeler, frozen without reference to strategy outcomes. Only after its
causality and known-period sanity checks pass should a structurally new
hypothesis be preregistered.

## Causal regime labeler checkpoint — 2026-12-21

SDE regime-labeler v1.2.0 is implemented in
**forward/sde_causal_regime_labeler_v1.py**. It reuses the existing
Universal Indicator Engine and its frozen regime policy rather than
reimplementing indicators. The labeler uses 240 trailing closed bars per
timeframe (minimum 220), no volume semantics, and a 4h anchor:
- BULL/BEAR: the 4h anchor is directional and neither 1h nor 15m shows an
  opposite directional label.
- RANGE: the 4h anchor is RANGE or TRANSITION and both lower timeframes are
  non-directional (RANGE or TRANSITION).
- UNKNOWN: missing/transitioning evidence or directional disagreement; it is
  never forced into a regime.

The first all-timeframe-unanimity rule was rejected as over-restrictive
(only 1 of 8 coarse known-period contexts matched; 7 were UNKNOWN). A
higher-timeframe anchored rule was then checked without using any strategy
outcomes. The final v1.2.0 rule preserves UNKNOWN when a 4h neutral regime
conflicts with a directional 1h/15m move.

Sanity results:
- 8 preselected broad historical context windows: 6 matched their coarse
  BULL/BEAR/RANGE context; 2 remained UNKNOWN because lower timeframes were
  directional while the 4h anchor was RANGE. There were no contradictory
  directional labels.
- Monthly samples from 2021-03 through 2024-12 (46 points): BULL 9, BEAR 10,
  RANGE 8, UNKNOWN 19. All three regimes are represented; UNKNOWN remains
  explicit rather than being relabelled to increase coverage.
- Future-candle injection tests confirm that appending later candles does not
  change an earlier label. Gap, unclosed-candle and insufficient-history
  inputs fail closed.

The frozen policy hash and every sample's input digest are preserved in
**reports/research/SDE_01_REGIME_LABELER_SANITY_V1_2026-12-21.json**.
These are regime-context sanity checks, not strategy performance, win-rate
evidence, or OOS validation. No strategy outcomes were used and no thresholds
were tuned to trade results.

**Next SDE step:** use the frozen labels to perform a novelty review against
the existing hypothesis registry, then preregister one structurally new
hypothesis per regime before any strategy scoring. Keep 2021–2024 as discovery
data; do not describe it as untouched OOS.

A read-only current VPS snapshot at 2026-12-21 07:30 UTC also labels UNKNOWN
(15m TRANSITION, 1h BEARISH, 4h RANGE). This agrees with the current Mother
lane's regime-disagreement NO_TRADE and is recorded only as a diagnostic; the
research labeler is not connected to production decision authority.

## Multiple-testing control checkpoint — 2026-12-21

The SDE confirmatory programme now has a fixed family-wise correction in
**forward/sde_multiple_testing_control_v1.py**:
- Bonferroni family size: 30 new preregistered SDE hypothesis tests; legacy
  registry studies are exploratory context for novelty review only.
- Family-wise alpha: 0.05; one-sided per-test threshold: 0.0016666667.
- The p-value is for positive net expectancy (H0: net expectancy <= 0), using
the preregistered month-block bootstrap procedure.
- The denominator remains 30 even when fewer tests have been scored. A new
versioned policy is required before exceeding 30.
- One exact rule per hypothesis. Every parameter/rule variant is separately
preregistered and consumes one of the 30 planned tests. No post-result parameter
sweeps. If the programme exceeds 30, publish a versioned family-size increase
before scoring additional tests.
- Legacy studies remain exploratory and are not retroactively promoted or
represented as confirmatory evidence.

The project-specific high-win-rate acceptance gate is also explicit: the
net win-rate point estimate must exceed 90% and the Wilson 95% lower bound
must exceed 90% on the untouched final validation. Positive net expectancy,
net profit factor above 1, drawdown controls, verified costs and prospective
validation remain mandatory; win rate alone is not sufficient.

Policy evidence is in
**reports/research/SDE_01_MULTIPLE_TESTING_POLICY_V1_2026-12-21.json**.
No p-values or strategy outcomes were scored by this control implementation.

## Novelty review checkpoint — 2026-12-21

The existing 12-study registry was compared against three candidate mechanisms:
- **VCE_BULL_01** — bullish volatility compression-to-expansion continuation.
  Conditional novelty: the trigger must be the compression/expansion state,
  not a Donchian breakout or EMA/MACD/RSI stack.
- **SPL_BEAR_01** — bearish structural pullback continuation. Conditional
  novelty: confirmed swing/impulse/retracement structure, with no EMA reclaim
  or Donchian breakout trigger.
- **RCL_RANGE_01** — range close-location edge rejection. High-overlap,
  conditional novelty only: no Bollinger re-entry, wick sweep, or RSI/MFI
  reversal; if it becomes the existing Range V2 sweep/reclaim mechanism, reject.

EMA pullback, Donchian breakout, failed Donchian reversal, Bollinger re-entry,
wick sweep reversal, and Range V2's two-sided sweep/reclaim variants were
marked duplicate/near-duplicate and excluded. The machine-readable comparison
is in **reports/research/SDE_01_NOVELTY_REVIEW_V1_2026-12-21.json**.

These three ideas are **not preregistered and not scored**. Next step is to
freeze each exact rule, causal timing, regime hash, geometry, costs, splits,
sample gates, rejection conditions and multiplicity treatment before any
outcome scoring. If the range idea cannot preserve its distinguishing
mechanism, reject it rather than relabel a duplicate.

## Hypothesis preregistration checkpoint — 2026-12-21

Three exact research-only hypotheses are frozen in
**reports/research/SDE_01_HYPOTHESIS_PREREGISTRATION_V1_2026-12-21.json**:
- VCE_BULL_01 — volatility compression-release continuation in BULL.
- SPL_BEAR_01 — confirmed swing-structure pullback continuation in BEAR.
- RCL_RANGE_01 — close-location rejection at a rolling range edge in RANGE;
  this one has high overlap risk and must be rejected if it requires a sweep,
  Bollinger, RSI/MFI or Range V2's two-sided sweep/reclaim.

The exact JSON is pinned by
**reports/research/SDE_01_HYPOTHESIS_PREREGISTRATION_V1_2026-12-21.sha256**.
The frozen regime policy, dataset manifest, cost scenarios, stop/target/timeout
rules, collision handling, sample gates, Bonferroni family size and final
90%-plus Wilson acceptance gate are all included. Any post-score rule change
requires a new hypothesis ID; no parameter sweep is permitted.

Outcome evaluation must reuse the generic evaluator from PR #708 at exact
commit **1c7d5e009bb664edef55da9565789808a9f9311a**:
- research/historical_candidate_eval_v1.py SHA-256
  d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c
- scripts/run_historical_candidate_evaluation_v1.py SHA-256
  bc4fb7a5b2eacd9eb9db8866bc2caf7d67357f06557370b884ca7ee6d06ba5b8

Reuse its next-open preparation, independent cohort evaluation, outcome
resolution and summary functions. Do not copy or rebuild those mechanics.
The new month-block bootstrap p-value helper is limited to the statistical
inference not supplied by that evaluator.

Research-only historical discovery scoring is authorized after this exact
preregistration commit. Use only 2021-03 through 2024-12; 2025/2026 historical
data remain locked and must not be called untouched OOS. Final validation is
prospective and blocked until Tabdeal account fees and slippage are verified.
No Paper activation, live authority or orders.


## Tabdeal cost-evidence gate — 2026-12-21

The current Tabdeal cost record remains PARTIAL. Six fills support a provisional
10 bps maker/taker fee observation, but the account fee tier and full fee history
are not verified, and no historical arrival-reference-to-fill slippage series
is available. The preregistered 20/30/32/40/50 bps round-trip values are explicit
scenario assumptions only, not verified execution costs. The 40 bps scenario is
the primary screening stress. No final promotion or >90% net-win-rate claim is
valid until account fees and slippage are independently evidenced. Leverage and
futures funding/liquidation evidence remain separate blockers.
