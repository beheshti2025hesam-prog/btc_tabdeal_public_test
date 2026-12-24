# SDE Canonical Snapshot, Journal Scorecard and Adapter Contract v1

Status: design contract only; research-only; not an activation approval.
Target workstream: PR #750, dependent on PR #723 v1.3.0 and the existing shared replay / Journal / cost-evidence contracts.

## 1. Canonical snapshot identity

A snapshot is a content-addressed, immutable input package, not a regime label. It must bind:
- venue, market, instrument/symbol and source identity;
- one UTC decision timestamp and the exact closed-candle cutoff;
- exact 15m, 1h and 4h candle windows, ordered by open time;
- per-timeframe candle counts, first/last open and close times, gap/closure checks and SHA-256 digests;
- source manifest hash, normalization version, indicator-engine version and regime-policy hashes;
- explicit data-access class and provenance references.

SDE v1.3.0, Wave02 and Mother must receive the same snapshot_id, decision timestamp and source-window digests. An adapter may calculate a family-specific view, but it may not silently substitute another dataset, timestamp, window, or policy. Every output must preserve both snapshot_id and its own policy/version identity.

**Important compatibility boundary:** Wave02 currently uses its frozen 55-bar 4h-only CausalRegimeLabelerV2; SDE v1.3.0 uses the Universal Indicator Engine over 240-bar 15m/1h/4h windows with a 4h consensus anchor; Mother family routing currently accepts its own 15m regime vocabulary. These policies are not interchangeable. The first parity milestone proves identical source snapshot consumption and records each policy output side-by-side. It does not rewrite Wave02 or imply label equality. Any future policy migration requires a separately versioned decision, frozen mapping, adversarial tests and independent review. Missing, stale, conflicting or unmappable regime evidence remains UNKNOWN and fails closed.

## 2. Independent Journal scorecard input

The analyzer consumes only an immutable replay ledger after the independent Journal validator has verified the run manifest, record sequence, event hashes, source hashes, split membership and occurrence identity.

A scored observation must have exactly one valid candidate occurrence and a linked RESOLVED outcome. NO_TRADE, REJECTED, CENSORED, DATA_EXCLUDED, duplicate, unmatched or unresolved records remain visible in coverage/exclusion counts but never enter the resolved-trade denominator. Duplicate occurrence keys, missing family/regime identity, broken candidate-entry-outcome links, or invalid chronology block the affected scorecard rather than being silently deduplicated.

Partition independently by family/version, regime/policy version, hypothesis/variant and multiple-testing family, dataset/run/split/sample role, and cost-evidence status. No family or regime pooling may hide a weak subgroup. A pooled overview, if ever shown, is diagnostic only and cannot satisfy subgroup acceptance.

## 3. Verified net-economics eligibility

A net_R value is eligible for the verified-net scorecard only when the independent cost-evidence verifier confirms the exact execution venue, market/instrument, fee schedule, matched-fill slippage evidence, applicable funding cashflows, timestamp alignment and source hashes for that observation/run.

Caller-supplied booleans, arbitrary hashes, assumed basis-point scenarios, public-book snapshots, or a different venue/market are not proof of verified costs. Until the verifier accepts the evidence, verified net metrics are BLOCKED_COST_EVIDENCE; gross-R and assumed-cost sensitivity may be reported in separate clearly labelled diagnostic sections.

Current Wave02 cost-sensitivity rows explicitly carry costs_verified=false. Gate.io public-book collection does not establish actual Tabdeal Perpetual Futures personal fees, matched-fill realized slippage or realized funding. Do not relabel these observations as verified net results.

## 4. Frozen metric definitions

For each family × regime × version × sample-role partition, use only eligible resolved observations with finite verified net_R:
- Net win rate: count(net_R > 0) / count(all eligible resolved outcomes). Zero-R outcomes are reported as flats and remain in the denominator; negative outcomes are non-wins.
- Wilson interval: two-sided 95% Wilson score interval for the Bernoulli event net_R > 0, with fixed z = 1.959963984540054. Report both bounds and denominator.
- Expectancy: arithmetic mean of verified net_R per resolved outcome.
- Profit Factor: sum of positive verified net_R divided by the absolute sum of negative verified net_R. If there are no negative outcomes, report UNDEFINED_NO_LOSSES, not infinity.
- Risk: chronological cumulative-R maximum drawdown, worst single-outcome net_R, downside deviation and empirical 5% expected shortfall. State the sample convention and report insufficient-sample status rather than inventing a value.

All metrics include sample count, wins, losses, flats, excluded/censored counts, data/cost coverage, provenance hashes and a reproducible analyzer version. Empty or insufficient partitions return explicit INSUFFICIENT_SAMPLE; they never inherit another family's metrics.

The >90% objective is a fixed external research target, not an optimizer parameter. The analyzer, model, and optimizer cannot alter the metric definitions, confidence level, sample-role boundaries, acceptance rules or target to obtain a pass. Minimum sample requirements and any promotion thresholds must be frozen by the independent acceptance contract before the relevant evaluation begins.

## 5. Trend and Combined historical adapters

Do not treat the family router, a live/shadow candidate projection, or Indicator's forward-only family engine as a historical replay adapter.

Before implementing a Trend or Combined adapter, map and independently freeze its actual historical signal predicates, required feature windows, entry timing, stop/target geometry, same-bar conflict policy, costs, max holding period, overlap/cooldown behavior and outcome resolution. Use only source data and closed candles available at each decision timestamp. The adapter must emit the shared replay event contract and preserve family/version, hypothesis, snapshot, decision-candle, occurrence and split provenance.

Combined must identify the exact constituent Indicator/Trend rules and combination semantics; it must not be a new strategy invented by the adapter. Missing historical News evidence is UNAVAILABLE/UNKNOWN; no synthetic News events, labels or vetoes may be fabricated.

## 6. Bounded self-correction and scheduler gate

Models may propose hypotheses and explain failures. Deterministic validators alone decide whether an experiment is admissible. Every proposal is immutable, preregistered, bounded, adapter-consumed and linked to its parent and source hashes. A failed validator rejects the proposal with a reason code; no automatic retry may mutate the acceptance contract.

The research scheduler remains disabled until all of the following are independently attested: exact-head CI, snapshot parity contract, source/license validity, target-market cost evidence, storage quotas and free-space reserve, immutable evidence integrity, same-host and replacement-host recovery, rollback and safe-stop behavior. No automatic cleanup or compaction of immutable evidence is allowed.

## 7. Non-authority invariants

This design grants no Mother decision authority, Confirmation approval, Risk approval, Risk Gate bypass, training/performance eligibility, Paper/Live activation, deployment, scheduler activation or order permission. The 2025 dataset remains sealed. Historical discovery and exploratory periods remain explicitly labelled and cannot be rebranded as untouched OOS.

## 8. Structural validator is necessary, not sufficient

The current `research/historical_replay_journal_validator_v1.py` returns `valid=true` with scope `STRUCTURAL_JOURNAL_ONLY` and an explicit `not_certified` list. In particular, it does not certify source-specific gate semantics/evidence sufficiency, opportunity-anchor equivalence, decimal/raw-source semantics, adapter event-to-disposition mapping, timestamp precision compatibility, or artifact-specific split conventions.

Therefore, no scorecard may interpret structural `valid=true` as proof that a trade is eligible, that a gate passed semantically, or that a candidate/outcome pair is economically valid. Before the scorecard implementation, add a separate deterministic semantic-admission layer with its own versioned contract and adversarial tests. It must:

- require the exact validator result and run-manifest hashes, and reject any non-empty `not_certified` item relevant to the requested metric;
- define an explicit mapping from each Journal record type and disposition to candidate lifecycle states, including NO_TRADE, REJECTED, ENTRY_NOT_ELIGIBLE, EXIT_RESOLVED, CENSORED and ERROR;
- prove one-to-one linkage among candidate occurrence, entry and terminal outcome, with no silent deduplication or repair;
- bind family/version, regime/policy version, hypothesis/variant, split/sample role, source snapshot and cost-evidence identity from validated provenance rather than caller labels;
- independently verify the exact target-market cost evidence before any verified-net metric is admitted;
- emit a machine-readable admission report with accepted/excluded counts and stable reason codes, without modifying the source Journal.

This semantic-admission layer is a prerequisite, not a feature to infer inside the statistical analyzer. Keep the analyzer pure: it consumes only admitted immutable observations and computes the frozen metrics in Section 4. Until this layer exists and is tested, scorecards remain blocked; diagnostic gross/assumed-cost summaries must be separately labelled and cannot satisfy acceptance.

**Implementation order correction:** (1) freeze the Journal event-to-disposition and semantic-admission contract; (2) implement and adversarially test that admission validator; (3) implement the pure statistical analyzer; (4) connect the canonical Snapshot identity and family adapters. Do not shortcut these dependencies by treating the existing structural validator as a semantic or economic validator.

## 9. Frozen Journal event-to-disposition map v1

This section freezes the *structural lifecycle interpretation* of the existing `hes.replay_journal.v1` record vocabulary. It does not certify source-specific gate meaning, anchor validity, or economic outcome semantics. A record's presence or a disposition string is never sufficient by itself to admit a scored observation.

### 9.1 Run-level records

| Record type | Frozen meaning | Score treatment |
|---|---|---|
| `RUN_STARTED` | Opens one immutable run and binds the declared gate manifest and run identity. | Run metadata only; never a trade. |
| `RUN_COMPLETED` | Closes the run and reconciles candidate, entry, gate, terminal and integrity-root counts. | Run metadata only; never a trade. |

### 9.2 Candidate lifecycle records

| Record type / disposition | Frozen meaning | Score treatment |
|---|---|---|
| `CANDIDATE_OBSERVED` | Exactly one observed occurrence for a candidate event ID. | Denominator/coverage metadata only; not a trade or win. |
| `IDENTITY_UNRESOLVED` | Candidate market-structure/opportunity identity could not be resolved under the recorded identity state. | Candidate is not score-admissible; retain as an explicit exclusion. |
| `GATE_EVALUATED` | One ordered gate observation bound to the run's declared gate manifest. | Evidence/coverage only. PASS is not semantic approval until the gate-specific verifier and evidence contract pass. FAIL/VETO/NOT_EVALUATED/ERROR never become a trade outcome. |
| `DECISION_FINALIZED: NO_TRADE` | Mother/adapter finalized no entry for this occurrence. | No trade; retain reason and coverage. |
| `DECISION_FINALIZED: REJECTED` | Candidate was rejected before entry. | No trade; retain reason and coverage. |
| `DECISION_FINALIZED: ENTRY_NOT_ELIGIBLE` | Candidate did not qualify for entry under the recorded lifecycle. | No trade; retain reason and coverage. A pre-entry `CENSORED` terminal may close this state, but it is never scored. |
| `DECISION_FINALIZED: ENTRY_AUTHORIZED` | Lifecycle authorization to schedule/record an entry; not proof that the entry was actually filled or semantically safe. | Not scored until exactly one subsequent `ENTRY_SCHEDULED`, exactly one `ENTRY_RECORDED`, and exactly one valid terminal record are linked to the same candidate and pass all semantic checks. |
| `DECISION_FINALIZED: ERROR` | Decision processing ended in error. | Excluded; never scored. |
| `ENTRY_SCHEDULED` | One planned entry event after `ENTRY_AUTHORIZED`. | Lifecycle evidence only; not proof of fill. |
| `ENTRY_RECORDED` | One recorded entry after the scheduled entry. | Entry evidence only; still not a resolved outcome. |
| `COOLDOWN_STARTED` / `COOLDOWN_BLOCKED` / `COOLDOWN_RELEASED` | Cooldown state transitions or diagnostics. | Coverage/diagnostic only; never an entry, exit, or independent trade. |
| `EXIT_RESOLVED` | Terminal resolution of an authorized and recorded entry. | The only potentially score-bearing terminal type. Admission still requires semantic linkage, identity, provenance, chronology, split and cost gates. |
| `CENSORED` | Outcome could not be resolved within the admissible observation boundary. | Excluded from resolved-outcome denominator; retain pre-entry/post-entry censor reason and counts. |
| `CLOSED_NO_ENTRY` | Candidate lifecycle ended without an entry. | No trade; retain coverage and reason. |
| `ERROR` | Candidate lifecycle ended in error, before or after entry. | Excluded from resolved-outcome denominator; retain phase and reason. |

### 9.3 Cardinality and order invariants

For each candidate occurrence, the existing structural validator requires exactly one `CANDIDATE_OBSERVED`, exactly one `DECISION_FINALIZED`, and exactly one terminal record. For `ENTRY_AUTHORIZED`, it requires exactly one `ENTRY_SCHEDULED` and exactly one `ENTRY_RECORDED`, ordered strictly between decision and terminal. Every other disposition forbids scheduled/recorded entry. Gate rows must exactly match the frozen run gate manifest in order and version. These are structural invariants; the semantic-admission implementation must independently re-check the subset it relies on and must not silently repair, deduplicate, or reinterpret a broken chain.

### 9.4 Admission boundary and required evidence

A candidate can enter a resolved-outcome scorecard only when all of the following are independently verified from immutable source records and versioned manifests:

1. The exact Journal bytes, run manifest and structural validation result match their canonical hashes; structural validator scope is exactly `STRUCTURAL_JOURNAL_ONLY` and the validator identity/version is allowlisted.
2. The candidate has one unique run-scoped occurrence identity and one-to-one candidate → scheduled entry → recorded entry → `EXIT_RESOLVED` linkage. Duplicate, missing, ambiguous or cross-candidate links block the run/partition; they are not discarded as if harmless.
3. Candidate identity is `RESOLVED`; required market-structure and structural-opportunity anchors are present and validated by the versioned anchor resolver. A non-empty string or caller-provided identity flag is not proof of anchor equivalence.
4. Family ID/version, regime label/policy version, hypothesis ID/version, variant ID, multiple-testing family, dataset ID/hash, split ID/role, decision candle/time and canonical Snapshot ID/window digests are bound to the exact candidate by validated adapter provenance. Missing or conflicting partition identity blocks that partition; it must not be inferred from filenames, caller labels or neighboring records.
5. Every gate used by the adapter has a versioned semantic verifier. Gate `PASS` without verifier-approved evidence is not admissible. A gate `VETO`, `FAIL`, `NOT_EVALUATED` or `ERROR` cannot be overridden by downstream scorecard code.
6. The outcome is within the frozen split and has valid event/close chronology; the adapter's same-bar conflict, stop/target, holding-period and outcome rules are independently identified and versioned. Structural Journal validation alone does not certify these source-specific rules.
7. Verified-net admission additionally requires the independent target-market cost verifier and an observation-linked evidence identity for fee schedule, matched-fill slippage and applicable realized funding. A caller boolean such as `costs_verified` is never accepted as evidence.

If any item is missing, unresolved or unverifiable, emit an exclusion/block reason and preserve the original event in coverage. Do not silently downgrade an invalid resolved candidate into a valid NO_TRADE, and do not silently drop it from coverage. Gross/assumed-cost diagnostics may be generated only in a separate non-acceptance report with their unverified status explicit.

### 9.5 Deliberately unsupported by this mapping

This map does not define or certify: source-specific gate evidence semantics; structural-opportunity anchor equivalence; raw OHLCV/source timestamp correctness; adapter-specific exit price/fill assumptions; target-market fees/slippage/funding; or family/regime identity when the adapter has not emitted the required provenance. Those require independent, versioned validators and tests. The current structural Journal fixture containing `IDENTITY_UNRESOLVED` is valid as a structural fixture but is explicitly not a score-admissible trade.

## 10. Adapter-to-Journal compatibility gate — no synthetic lifecycle records

A review of the upstream replay source-to-contract mapping identifies a dependency that must be completed before semantic-admission code can be meaningfully exercised against real adapter output:

- The current shared replay runner emits the coarser event vocabulary `WINDOW_EVALUATED`, `NO_TRADE`, `REJECTED`, `CANDIDATE`, `ENTRY`, `RESOLVED`, `CENSORED` and `DATA_EXCLUDED`. It does not emit Journal v1's per-gate `GATE_EVALUATED` records or `DECISION_FINALIZED` records. Its event chain is not the gate-complete Journal contract.
- Range's legacy `candidate_event_id` is hypothesis/window-dependent. It must not be reinterpreted as a cross-hypothesis opportunity identity. SDE's adapter-produced candidate ID also cannot be promoted to a canonical structural identity without tracing its generator and stability.
- Both adapters have pre-candidate branches (warmup, no signal, regime mismatch, data exclusion, overlap and invalid next-open geometry) that may occur before a candidate ID exists. A canonical occurrence identity must be assigned from the frozen selected decision-row sequence *before* any such strategy or outcome branch filters the row.
- The current SDE combined censor reason `SPLIT_OR_DATA_END_BEFORE_RESOLUTION` cannot be split into `SPLIT_BOUNDARY` versus `DATA_END` by guesswork. The adapter must emit the distinction from authoritative split/data-boundary evidence or retain an explicit unresolved censor code that is never scored.
- Range and SDE window hashes are useful input/output provenance but do not by themselves prove canonical Snapshot identity, structural anchors, family/regime policy identity, or semantic gate evidence.

**Required order correction:**

1. Keep Section 9 as the frozen interpretation of Journal v1 records; do not map legacy event names directly to Journal record names by string substitution.
2. Implement the canonical Journal writer/adapter bridge from the actual shared replay event stream. It must assign pre-branch occurrence IDs, preserve every pre-candidate NO_TRADE/REJECTED/DATA_EXCLUDED observation in coverage, and bind immutable run/dataset/split/source-window provenance.
3. Emit `GATE_EVALUATED` and `DECISION_FINALIZED` only when the corresponding real gate/decision inputs exist and are recorded. Never manufacture per-gate rows or infer Mother decisions from a coarse adapter event.
4. Resolve and version candidate identity/anchor semantics and distinguish split-boundary censor from data-end censor using authoritative evidence. Unresolved identity/censor states remain explicit and score-ineligible.
5. Add real-output contract fixtures for both Wave02 and Range, then implement the semantic-admission validator against those fixtures and the existing structural validator.
6. Only after semantic admission is independently tested should the pure statistical analyzer be implemented.

This means the semantic-admission validator is **not implementation-ready against live adapter output yet**. Implementing it against synthetic Journal fixtures alone would certify the test fixture rather than the research pipeline and would create rework. The next code slice is the canonical Journal writer/adapter bridge and its real-output contract tests; the frozen Journal event map remains unchanged.

## 11. Range occurrence identity bridge — implemented and exact-head verified

The existing occurrence-key helper and selection-manifest contract have now been reused for `blackbox_range_v2`; no second identity implementation was introduced.

- The frozen Range selection policy binds 15m decision timeframe, the hypothesis's bounded `evaluation_stride_bars`, chronological ordinal scope, source candle-open identity and the strict decision-close-before-split-end rule into immutable run material/run ID.
- The Range adapter assigns the run-scoped occurrence key and selection-manifest hash before warmup, diagnostic, motif, candidate, next-open geometry, overlap or outcome branches. Every emitted event for a selected decision row carries the same decision candle ID, ordinal, occurrence key and manifest hash, including pre-candidate `NO_TRADE`, `REJECTED` and `DATA_EXCLUDED` events and candidate/entry/resolved/censored lifecycle events.
- The shared runner now independently reconstructs the expected selected decision rows, selection manifest hash and occurrence key. It checks full ordered coverage, contiguous ordinals, key/hash equality and collision/conflict conditions; a missing row or forged key/hash fails before immutable ledger output is written.
- The existing SDE Wave02 occurrence identity path remains intact. Its previously wired selection policy is still 4h-only and unchanged.
- Adversarial fixtures cover Range pre-branch identity, stride selection, runner-side recomputation, forged occurrence key, forged selection-manifest hash and missing-row rejection.

**Exact code/test head:** `73f208fefad80a1e036cc7d1aab31253c5c5888c`. All four PR workflows passed on this exact head:
- Universal Indicator Engine V1: focused tests **27 passed**; full suite **2,394 passed, 1 skipped, 113 subtests passed**.
- Gate.io Dashboard Full Repository Regression: **2,394 passed, 1 skipped, 113 subtests passed**.
- Native OHLCV Dashboard Single Path: PASS.
- Native OHLCV Browser Render Smoke: PASS.

**Scope boundary:** this is a source-row occurrence/provenance improvement, not the canonical multi-timeframe Snapshot bridge and not Journal v1 writer integration. It does not create per-gate `GATE_EVALUATED` rows, infer `DECISION_FINALIZED`, mint structural-opportunity IDs, resolve cross-family anchor equivalence, or certify semantic/economic outcomes. Do not feed the legacy replay event ledger directly into scorecards. The semantic-admission validator and statistical analyzer remain blocked until the actual Journal writer/adapter bridge and its real-output contract tests exist. No signal, regime, entry/exit, cost, cooldown or strategy behavior changed; no Mother/Confirmation/Risk changes; no 2025 access, scheduler, merge, deployment, Paper/Live activation or orders.
