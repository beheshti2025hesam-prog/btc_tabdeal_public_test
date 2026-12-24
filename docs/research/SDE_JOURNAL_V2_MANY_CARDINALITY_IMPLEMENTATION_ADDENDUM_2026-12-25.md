# Journal v2 — ONE / MANY gate cardinality implementation addendum

Date: 2026-12-25
Target: PR #750, research-only.
Status: **STRUCTURAL VALIDATOR EXTENSION; NOT WRITER AUTHORIZATION**

## Delivered in this increment

The existing pure Journal v2 validator now accepts an optional gate-manifest
`cardinality` field. Omission remains backward-compatible and means `ONE`.

- `ONE`: exactly one `GATE_EVALUATED` row per occurrence and manifest entry.
- `MANY`: one or more rows per occurrence and manifest entry. Each row must carry
  a non-negative integer `source_evaluation_index`; indices must be unique and
  preserve the manifest-declared `ASCENDING` or `DESCENDING` order.
- A `MANY` manifest entry must also freeze a non-empty `loop_id` and
  `loop_index_order`.
- Gate rows remain ordered by manifest ordinal; repeated rows for a `MANY` entry
  are retained individually and contribute individually to the completion count.
- New hostile fixtures cover valid repeated evaluations, duplicate indices and
  incorrect source-index order.

## Explicit limits — still blocking the shared Writer

This increment does **not** solve source-branch absence reconciliation. It does not
allow a missing trace to be inferred as `NOT_EVALUATED`, and it does not prove a
short-circuit predecessor or a frozen branch predicate. A `MANY` entry with no
observed loop evaluation still cannot be reconciled by this increment alone.

The Journal payload's `source_evaluation_index` must be populated losslessly from
the adapter's actual trace `evaluation_index`; the Writer must not synthesize,
renumber, sort, aggregate, or discard source rows. Source trace references and
evidence digests must remain bound to the exact source occurrence.

## Required next gates

1. Implement and adversarially test a pure branch/absence reconciliation contract
   against actual Range and Wave02 source traces.
2. Prove the exact mapping from each adapter trace row to its Journal gate row,
   including source function, namespace, check/version, source evaluation index,
   and source evidence reference.
3. Extend real-output fixtures to exercise every frozen branch and loop behavior.
4. Only after the above pass, implement one shared Range/Wave02 Journal Writer.
5. Keep Semantic Admission, Scorecard, Scheduler/worker and production append OFF
   until their separate acceptance gates pass.

No strategy behavior, Mother, Confirmation, News, Risk Gate, costs, execution,
datasets, VPS, or production state is changed. No merge or deployment is authorized.


## Integration correction — reuse the existing source reconciler

The repository already contains `research/sde_replay_gate_reconciler_v1.py`, a
pure fail-closed source-event reconciler. It already handles source-bound branch
witnesses, applicability witnesses, `ONE`/ `MANY` cardinality, exact loop
START/END boundaries, zero-iteration proof, and source event ordering. Its hostile
contract tests are in
`tests/research/test_sde_replay_gate_reconciler_v1.py`.

Therefore the next task is **not** to create another branch/absence reconciler.
Reuse this existing implementation and close the integration gap: freeze the
required controller/loop metadata in the Range and Wave02 manifests, instrument
actual source branch points, map its lossless output rows into Journal v2, and
prove the mapping with real-output fixtures. The Journal validator extension
must consume the reconciler's existing field names:
`source_evaluation_ordinal`, `source_loop_index`, and
`input_evidence_sha256`. Proof-backed `MANY` absence rows carry no loop index
and must remain a single proof row; they must never be treated as an executed
loop iteration.

This correction is specifically intended to prevent duplicate implementation and
keep the already-tested reconciler as the single source-to-Journal authority.
