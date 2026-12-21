# SDE-04 Post-Run Report V1 — 2026-12-21

## Decision

**Result: INSUFFICIENT_EVIDENCE — NOT ACCEPTED.** The frozen funding-crowding reversal hypothesis did not meet its preregistered acceptance criteria. Do not tune against or reuse the already-inspected 2026 OOS window.

This is a research result, not a trading signal. No Mother integration, Paper activation, Risk Gate changes, deployment, account writes, or orders are authorized.

## Frozen experiment

- Gate.io BTC_USDT USDT perpetual; official public archives; 2023-01 through 2026-11.
- 15-minute signal bars, 5-minute execution and mark-price bars, executed funding events.
- Frozen preregistration SHA-256: a7ae6020d46e6c3a5e691773d581dafb4c8a3aab11fec23cb123108b91e3e045.
- 146 raw archive files verified; 411,813 common execution/mark 5-minute rows; 137,264 complete 15-minute bars; 4,290 executed funding events.
- 4,290 decisions recorded, including NO_TRADE and data-gap reasons; 38 resolved trades across all splits.
- No unexplained simulator non-fills and no unresolved candidate events.
- All decision and outcome JSONL hash chains independently revalidated after the run.

## Primary 32 bps stress results

| Split | Resolved trades | Wins | Win rate | Mean net R | Total net R | Profit factor |
|---|---:|---:|---:|---:|---:|---:|
| Train | 17 | 10 | 58.82% | -0.1789R | -3.0417R | 0.669 |
| Validation | 7 | 3 | 42.86% | -0.5198R | -3.6387R | 0.328 |
| OOS (2026-01-02 to 2026-11-30) | 14 | 10 | 71.43% | +0.1393R | +1.9503R | 1.356 |

OOS has only 14 resolved trades, below the preregistered minimum of 100. Its 95% month-cluster bootstrap interval is unavailable for that sample size. The observed 71.43% win rate is below both the user's 80% aspiration (4 of 5) and the frozen 90% acceptance gate. Validation is negative, so the hypothesis also fails the same-direction expectancy requirement.

## Cost sensitivity

| Split | 19 bps mean net R / total net R | 32 bps mean net R / total net R | 40 bps mean net R / total net R |
|---|---:|---:|---:|
| Train | -0.0386 / -0.6554 | -0.1789 / -3.0417 | -0.2648 / -4.5022 |
| Validation | -0.3774 / -2.6415 | -0.5198 / -3.6387 | -0.6161 / -4.3126 |
| OOS | +0.2642 / +3.6994 | +0.1393 / +1.9503 | +0.0653 / +0.9143 |

All cost values are stress assumptions, not measured fills. The central Tabdeal BTC_USDT perpetual cost evidence remains UNVERIFIED. Therefore no net-performance claim is eligible even if a future research screen passes.

## Opportunity funnel

| Split | Funding not extreme | Price move below threshold | Direction mismatch | Confirmed candidates | Other gap/warmup/censor events |
|---|---:|---:|---:|---:|---:|
| Train | 1,808 | 223 | 41 | 17 | 8 |
| Validation | 957 | 104 | 12 | 7 | 9 |
| OOS | 825 | 142 | 14 | 14 | 4 |

The primary bottleneck is the conjunction of extreme executed funding and a same-direction prior-hour move. The hypothesis produced very few candidates, and the development/validation evidence is negative. Do not relax thresholds or tune stop/target settings against the consumed OOS. A genuinely new hypothesis must have a new preregistration and a future untouched evaluation window.

## Audit note — frozen-document hash discrepancy

The preregistration lists a standalone data_audit.json SHA-256 of c9821f40f84124dd695cb667edcfff13bdec80b443db14774c36992f5d7aba9e. The final committed audit file is actually d8def8ea252245507c26d66e73ad711e8622385620f4e31be446ca1fc18fbf19. This is a stale standalone hash line in the frozen document and is recorded transparently here; the preregistration itself is not altered after scoring. The preregistered normalized-manifest SHA-256 (0d4ef4eaa96452d1ca751834b61042bf87d8acf40d60a9ff6e787c1dbc5d4326) is correct, and that manifest embeds the final audit hash. The evaluator verified that embedded hash against the committed audit file before scoring. Dataset CSV hashes, raw archive manifests, and the 244-row API/archive funding cross-check (244 exact matches, zero mismatches) also passed verification. This documentation discrepancy does not change the normalized CSV bytes or score calculation, but it is a reproducibility defect that must remain visible.

## Evidence hashes

- Report JSON: d73928599851b1b48c96571ff104e5fc51d8d89232be98291c8c7f9e5596c636.
- Decision journal (4,290 rows): 5cbb64884a0b55bb6f1c1dce5cdc2d6f012ad69987ba942ade1584eeddc63bce.
- Outcome journals: hashes and row counts are recorded in report.json; all ten JSONL hash chains revalidated.
- Acceptance status in machine report: INSUFFICIENT_EVIDENCE; net_performance_eligible=false.

## Next research direction

Retire this exact hypothesis as a candidate for optimization. Use only development and validation evidence to formulate a different, independently preregistered market hypothesis. The consumed 2026 OOS period must remain excluded from development and selection. Given the sparse conjunction, the next research family should investigate a more direct price/market-structure setup rather than weakening the funding thresholds post hoc. Any new experiment must preserve realistic costs, complete NO_TRADE journaling, gap censoring, and the central Risk Gate boundary.
