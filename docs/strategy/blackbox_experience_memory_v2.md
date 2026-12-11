# HES Blackbox Experience Memory V2 — provenance-normalized projection

**Status:** isolated implementation candidate; read-only; not deployed; no production training or policy authority.

## Why V2 exists

V1 deliberately stores compact references to canonical ledgers, but its single provenance_complete flag can represent different source-specific evidence classes. A Mother trace can be complete while an execution/outcome record is not. V2 does not rewrite V1 or reinterpret old booleans. It derives separate, auditable fields from the original source row and verifies the source payload hash before projecting it.

## V2 projection contract

For every V1 reference, V2 resolves (source_ref, source_event_id) back to exactly one canonical source row and verifies source_payload_sha256. Missing, ambiguous, or changed source rows fail closed. V2 captures logical SHA-256 fingerprints for all seven canonical source ledgers before and after projection; any ledger movement during the build rejects the entire projection rather than mixing different points in time.

The projection preserves:
- source path, source event ID, canonical source-payload SHA-256, source hash map, and run-manifest SHA;
- mother_trace_provenance_complete independently from paper_outcome_provenance_complete;
- costs_verified, maturity, outcome class, counterfactual status, and source performance eligibility;
- raw family ID, normalized spelling, and identity status.

Family normalization is spelling-only. V2 does not merge aliases, infer a family from policy_version, or treat a router destination as proof of a candidate. Family-journal rows remain blocked behind the independently verified attribution-manifest gate; V2 does not duplicate or bypass that gate.

## Training eligibility

An event-level V2 training-eligible flag requires all of the following:
1. a matured TRADE_OUTCOME, never a NO_TRADE_COUNTERFACTUAL or FAMILY_RESEARCH row;
2. a resolved WIN/LOSS/FLAT outcome and valid direction/family identity;
3. complete canonical Strategy V2 paper-outcome source hashes and a valid run-manifest hash;
4. candidate, run, release, timezone-aware resolution, and finite entry/stop/target/exit/net-R evidence;
5. verified costs, source performance_eligible=true, V1 event-level eligibility, and closed PAPER-only execution flags.

This is a necessary event-level label, not model-training authorization. The projection always reports training_performed=false and policy_mutation_enabled=false. The V2 preview does not relax the project acceptance requirements for independent OOS evidence, sufficient resolved outcomes, positive net expectancy after costs, or owner-approved release.

## Operating modes

- Default CLI mode prints summary only and performs no writes.
- --include-events prints the full reference-only projection to stdout.
- --output PATH atomically writes a mode-0600 derived JSON report. The writer rejects non-JSON paths, symlinks, and any path under data/forward, so it cannot overwrite canonical ledgers.
- There is no append flag, no automatic training, no strategy-policy mutation, and no service/timer activation.

## Validation

Tests cover independent Mother-trace and outcome provenance, source-hash mismatch, explicit family identity, no family alias merging, family-attribution fail-closed behavior, and permanent exclusion of NO_TRADE counterfactuals from training eligibility.
