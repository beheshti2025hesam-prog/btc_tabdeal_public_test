# Range Structural Regime v3 — Prospective Forward Holdout Preregistration V2

**Frozen:** 2026-12-06 UTC  
**Test ID:** `HES-RANGE-STRUCTURE-V3-FWD-2026-12-07-V2`  
**Protocol:** `hes-range-structure-v3-forward-holdout-v2.0.0`  
**Collector:** `hes-range-structure-v3-forward-holdout-collector-v1.0.0`  
**Policy version:** `hes-market-structure-regime-policy-v3-research.0.1.0`  
**Pinned implementation tree:** `f89e750f278782fa51530f667d8057ab38067f93`  
**Status:** REGISTERED / NOT ARMED / RESEARCH ONLY / NOT VALIDATION / NOT ACCEPTED FOR MOTHER

## 0. Supersession and reason

This V2 registration supersedes the earlier 2026-12-06 preregistration, which froze implementation commit `8d8621b150bf4027f34b8f0a6c890c47db206b19`. Before the holdout began, the implementation received stricter fail-closed validation for all structural events and a causal per-snapshot audit-harness correction. The earlier registration therefore cannot be used with the later code.

V2 explicitly pins the corrected implementation tree `f89e750f278782fa51530f667d8057ab38067f93` and the source blobs in the Collector Contract. The policy's valid-input classification rules, eight-swing window, episode boundary, event semantics, thresholds, data source, holdout interval, sufficiency floor, and interpretation rules remain unchanged. The code changes only harden malformed-evidence rejection and correct causal audit construction. This is a new registration, not a silent amendment.

No holdout observation from the registered interval may be counted until the collector-specific tests and arming gates pass. If they do not pass before the start, the run is not started retrospectively; a new future interval requires another preregistration.

## 1. Hypothesis and purpose

A timestamp-aware structural episode boundary may reduce false UNKNOWN classifications caused by directional BOS/CHOCH events from a previous contraction episode, while preserving the existing UPTREND and DOWNTREND classifications.

This holdout evaluates frozen classifier coverage and causal integrity only. It does not test profitability, strategy expectancy, execution quality, or a tradable edge.

## 2. Frozen implementation and unchanged classification rules

Use only the exact pinned implementation tree and source identities recorded above and in the Collector Contract.

- Use the existing confirmed 15m swing extraction and same-kind HH/HL/LH/LL labels.
- Use the latest eight labeled swings; require at least two high labels and two low labels.
- Preserve directional classification: latest high HH + latest low HL → UPTREND; latest high LH + latest low LL → DOWNTREND.
- A possible RANGE requires latest high LH + latest low HL.
- The contraction episode begins at the earlier timestamp of the latest LH high pivot and HL low pivot.
- A directional BOS/CHOCH with reference timestamp at or after the episode start blocks RANGE. Older events belong to the previous episode.
- Insufficient, malformed, naive-timestamp, or future-dated evidence fails closed; it must never be silently discarded to create RANGE.
- No changes to the eight-swing window, episode boundary, event semantics, thresholds, or source scope are permitted.

The v2 Mother structural classifier is retained as the frozen comparison. It is not replaced or tuned.

## 3. Dataset and exact time boundary

- Source: Gate.io public Spot, `BTC_USDT`.
- Timeframes: 15m, 1h, 4h.
- Holdout observation interval: `[2026-12-07T00:00:00Z, 2027-01-06T00:00:00Z)`.
- Count only snapshots whose 15m candle close time is within that interval.
- Only closed candles may be used. Require gap-free, duplicate-free canonical candle sequences for every timeframe used by each evaluated snapshot.
- Each evaluated snapshot must have at least 220 closed candles available for each required timeframe.
- Pre-window candles may be used only as causal warm-up state; no pre-window snapshot may be counted in holdout results.
- Swing/event availability must obey the existing Mother confirmation delay. No event or swing may be used before its evidence is available at the snapshot timestamp.
- Preserve raw source archives, exact used time ranges, row counts, and SHA-256 hashes for all three timeframes.

If a source gap, duplicate, malformed candle, or archive-integrity error occurs, fail closed for the affected segment and record the skipped interval. Do not repair, interpolate, or backfill it into the holdout.

## 4. Collector and capture protocol

The collector MUST implement `hes-range-structure-v3-forward-holdout-collector-v1.0.0` exactly. It is a read-only consumer of the existing Gate.io 15m/1h/4h canonical files, not a second exchange feed.

- Capture once per closed 15m candle, no earlier than 30 seconds after close.
- Use exact 15m close time as `observed_at`; retain wall-clock capture time separately.
- Select only 1h/4h candles with close time less than or equal to `observed_at`.
- Record every expected observation as captured or explicitly skipped.
- Use deterministic snapshot/event IDs, append-only JSONL, single-writer locking, fsync, immutable daily manifests, raw and bounded-window hashes, and exact replay/idempotency checks.
- No backfill, interpolation, source repair, production journal writes, Learning writes, service restarts, or alternate data sources.
- Do not arm until all collector-specific acceptance tests, exact-head CI, archive restore verification, and independent protocol review pass.

## 5. Frozen outputs

Report without tuning:

1. Eligible snapshot count and daily coverage.
2. v2 and v3 regime counts and proportions.
3. Full v2→v3 transition matrix.
4. Number of unique LH/HL contraction episodes observed.
5. Number of contractions classified RANGE versus UNKNOWN due to an active in-episode directional break.
6. Exact counts of malformed, future-dated, duplicate, gapped, skipped, and otherwise rejected evidence.
7. Deterministic replay equality, raw source hashes, canonical-window hashes, exact time ranges, and daily manifest integrity.

Because snapshots overlap in time, do not treat every 15m observation as an independent statistical sample. Report snapshot counts and unique contraction episodes separately.

## 6. Data sufficiency and interpretation — unchanged

- Minimum sufficiency: 1,000 eligible snapshots and 30 distinct contraction episodes over the fixed 30-day interval.
- If either minimum is missed, classify the holdout as INCONCLUSIVE. Do not extend the interval after inspecting results; a new interval requires a new preregistration.
- Causal-integrity invariants must hold 100%: no future evidence accepted, no malformed evidence silently dropped, no directional regime drift relative to the frozen v2 comparison, and deterministic replay must match.
- Regime coverage is descriptive, not a ground-truth accuracy score. Without independently labeled structural ground truth, a larger RANGE count is not evidence of better classification.
- No win rate, expectancy, R-multiple, profitability, or risk-adjusted return claim may be derived from this holdout.

## 7. Prohibited actions during the holdout

- No policy, threshold, parameter, feature, or event-definition changes.
- No use of holdout outcomes to tune the rule.
- No Mother integration, routing authority, candidate generation authority, Confirmation/Risk policy change, Paper/Live activation, deployment, service restart, or order placement.
- No Validation or acceptance claim.
- No production Decision Journal or Learning ledger mutation.

Any required code change invalidates this registration. Stop the run, preserve collected data as an interrupted exploratory archive, and create a new preregistration before collecting a replacement holdout.

## 8. Decision after the holdout

A complete and sufficient holdout may justify a separate review of classifier behavior and a decision on whether a formally labeled Validation protocol is warranted. It cannot by itself authorize Mother integration or trading. Any later strategy evaluation must independently test entries, exits, costs, missed opportunities, risk, and net outcomes on a separate protocol.

**Arming remains false.** Registration freezes the protocol; it does not imply the collector is implemented, deployed, running, or authorized.
