# Master Checkpoint Addendum — Range v3 Holdout Collector Contract V2
## 2026-12-06

### Objective
Resolve the previously identified mismatch between the frozen Range v3 forward-holdout preregistration and the later hardened implementation, and specify a non-duplicative, auditable future-capture contract without changing Range classification rules.

### Registration
- New test ID: `HES-RANGE-STRUCTURE-V3-FWD-2026-12-07-V2`.
- Protocol: `hes-range-structure-v3-forward-holdout-v2.0.0`.
- Collector contract: `hes-range-structure-v3-forward-holdout-collector-v1.0.0`.
- Pinned implementation tree: `f89e750f278782fa51530f667d8057ab38067f93`.
- Policy source blob: `1e460313efb6371578508a455fed7a8b3bcda1cf`.
- Audit runner blob: `d5150e8e18de97e922aa66002380bc683ce2d798`.
- Policy version string remains `hes-market-structure-regime-policy-v3-research.0.1.0`; no classification rule or threshold was changed.
- The old registration is preserved as historical evidence and is superseded before the holdout start; it is not silently rewritten.

### Collector design
- The collector is a read-only consumer of the existing Gate.io canonical 15m/1h/4h feed files. It is not a second market-data producer.
- Exact file paths, observation schedule, as-of rules, validation, hashes, deterministic identity, append-only journal schema, skip behavior, recovery, manifests, and acceptance tests are frozen in `RANGE_STRUCTURE_V3_FORWARD_HOLDOUT_COLLECTOR_CONTRACT_V1_2026-12-06.md`.
- The holdout period and all statistical sufficiency/interpretation rules remain identical to the earlier preregistration: 2026-12-07 00:00 UTC through 2027-01-06 00:00 UTC; minimum 1,000 eligible snapshots and 30 distinct contraction episodes.
- The holdout is classifier coverage/causal integrity only, not profitability validation.

### Runtime inspection
- The active Gate.io producer unit definitions were read-only inspected on the VPS.
- The 15m, 1h and 4h canonical feed outputs are respectively `global_market_candles_v1.jsonl`, `global_market_candles_1h_v1.jsonl`, and `global_market_candles_4h_v1.jsonl` under `data/forward`.
- The corresponding 15m, 1h and 4h feed services were active at inspection time.
- No new feed service, capture service, timer, production journal write, or data mutation was created.

### Gates still open
1. Implement the collector as a read-only consumer and add its dedicated deterministic acceptance tests.
2. Run exact-head full regression and all collector tests; pin the resulting implementation commit and hashes before arming.
3. Perform an archive restore/hash verification and independent protocol review.
4. Only then may the owner explicitly arm the fixed interval. If the prerequisites miss the start boundary, do not backdate capture; issue a new preregistration for a future interval.
5. Continue the separate real Range/Trend candidate → independent Confirmation → Risk → Mother → Journal read-back work. Existing Trend E2E proof covers a fail-closed NO_TRADE path; Range remains research-only and has not yet demonstrated a genuine Mother-selected candidate.

### Safety
- Range v2 rules unchanged.
- Mother v2 comparison unchanged.
- No Range v3 Mother integration or candidate authority.
- No Confirmation/Risk policy mutation.
- No Paper/Live activation, deployment, service restart, production Journal/Learning mutation, or orders.
- Collector arming and all authority flags remain false.
