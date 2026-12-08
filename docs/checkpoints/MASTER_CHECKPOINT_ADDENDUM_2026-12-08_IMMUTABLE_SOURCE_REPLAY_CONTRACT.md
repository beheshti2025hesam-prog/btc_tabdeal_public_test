# Master Checkpoint Addendum — Immutable Source Evidence & Full Replay Contract — 2026-12-08

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Parent evidence:** PR #599, head `33dc3dd48207d3075f6a0172f7993c9eed92864d`  
**Branch:** `feat/mother-immutable-source-replay-contract-v1-20261208`  
**PR:** [#600](https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/600), Draft/HOLD, unmerged  
**Head:** `0b1cbadab4a06f866487e360f2acb4ca8ab3218a` (checkpoint documentation only)  
**State:** Contract and acceptance criteria only; no runtime behavior changed.

## Why this checkpoint exists

PR #599 proves the actual persisted-data Mother runtime → witness → append-only Journal → deterministic Replay chain, including a real isolated VPS-source run. However, the current Journal stores hashes/provenance summaries, not independently retrievable copies of the exact raw source bytes. A hash can verify bytes once supplied; it cannot recreate missing bytes. Therefore the next step must not be another variation of the existing E2E test. It must close the missing source-artifact and replay boundary.

This addendum is the durable implementation contract so the next session starts here instead of rediscovering or repeating the completed work.

## Non-negotiable invariants

1. Mother remains the only final decision authority. Candidate, Proposal, specialists, Journal, and Replay cannot promote a trade or bypass Confirmation/Risk.
2. Missing, altered, inaccessible, or unverifiable source artifacts produce `UNVERIFIABLE` / fail-closed behavior; never infer or silently substitute current market data.
3. No changes to trading thresholds, strategy policy, risk limits, execution authority, Paper/Live permissions, leverage, or order routing are in scope.
4. No merge, deployment, production Journal write, service/timer/feed mutation, or live order is authorized by this work.
5. The dirty VPS checkout remains off-limits. Any runtime validation must use a disposable isolated checkout and separate temporary data/artifact roots.
6. Do not copy raw market/news payloads into the Journal line. Keep the Journal compact and append-only; store bytes as immutable content-addressed artifacts and put only verifiable references in the event.
7. Do not create a second source capture path if an existing sealed JSONL/manifest mechanism can provide the exact logical bytes safely. Reuse existing source readers and segment verification.
8. Keep exact source provenance separate from exchange sequence semantics. A source-file digest proves byte identity; it does not prove event ordering, sequence uniqueness, continuity, or reconnect safety. Sequence-like fields remain opaque unless an exact venue/product/channel/message registry grants a capability.

## Required artifact contract

For every source actually consumed by the canonical Mother snapshot, persist an artifact reference with at least:

- `schema`: versioned source-artifact reference schema
- `source_id`: exact source name (currently Gate.io public Spot for market candles; News Monitor for news)
- `symbol`, `timeframe`, and product/channel where applicable
- `capture_scope`: exact consumed input window, not an ambiguous claim about the entire feed
- `content_sha256`: SHA-256 of the exact stored bytes
- `byte_length`
- `record_count` where applicable
- `media_type` / serialization identity
- `artifact_uri`: repository-relative, content-addressed path; never an arbitrary absolute path
- `captured_at` and source observation bounds
- `reader/schema version` and canonicalization version

Market artifacts must preserve the exact source records and the exact window used by the runtime. News artifact must preserve the exact snapshot bytes that passed the News Monitor digest and freshness checks. For segmented JSONL feeds, artifact bytes must represent the verified logical uncompressed stream for the selected records; include enough manifest/segment provenance to identify the original segments and prevent ambiguity.

## Immutable storage requirements

- Content-addressed naming derived from SHA-256; same bytes deduplicate to the same artifact.
- Atomic create, no overwrite; verify an existing artifact's bytes/hash/length before reuse.
- Reject symlinked artifact roots, symlinked files, path traversal, non-regular files, malformed hashes, and mismatched sizes.
- Flush file and parent directory before the Journal event references it.
- A Journal event must never be appended if any required artifact failed to persist or verify.
- Artifact retention/garbage collection is a separate reviewed policy. No automatic deletion or cleanup is permitted in this implementation.
- Do not silently fall back to current source files during Replay.

## Journal binding requirements

The event's `gate_evidence` must include a versioned `source_artifacts` manifest containing all required references. The evidence digest and event digest must cover that manifest. The existing stable event identity must also include the artifact manifest's content hashes and capture scopes, so a different raw source window cannot collapse into the same event identity.

The artifact reference list must be deterministic (stable sort by source/timeframe/path identity). The Journal remains append-only and under its existing record-size limit.

## Replay acceptance requirements

Replay must have an explicit artifact resolver/root. It must:

1. Validate the reference schema and allowed relative path shape.
2. Reject missing files, symlinks, path traversal, non-regular files, wrong lengths, or SHA-256 mismatch.
3. Parse exact raw candle/news artifacts with the same production schemas and readers, not a test-only parser.
4. Rebuild the canonical MarketData batch provenance from the artifact rows and compare it with the event.
5. Revalidate the News snapshot and brief digests from the original bytes.
6. Re-run the deterministic data-to-decision computation from the captured source window using the recorded observation time and pinned policy/agent versions.
7. Compare recomputed Market Structure, indicators, family outputs, Confirmation, Risk, Mother authority, final decision, and reason set with the persisted event.
8. Return `VERIFIED` only if all required recomputations match. If an implementation/version needed for replay is unavailable, return a distinct explicit `UNVERIFIABLE` reason; never substitute a newer policy silently.

The current `replay_mother_decision_event_v1(event)` verifier only validates the stored evidence envelope and Mother authority adjudication. It must not be described as full data-to-decision replay until the requirements above are implemented.

## Implementation order (avoid rework)

1. Inspect and reuse `forward/sealed_jsonl_segments_v1.py`, `forward/global_market_data_reader_v1.py`, and the actual News snapshot loader. Do not add a competing JSONL parser or bypass segment integrity checks.
2. Define a small source-artifact capture/resolve module with deterministic schema and path rules.
3. Add unit tests for content addressing, exact-byte preservation, deduplication, tampering, missing files, symlinks, path traversal, partial writes, and immutable collision behavior.
4. Integrate capture into the existing Mother Journal writer only after the runtime's exact consumed input windows can be recovered without a second inconsistent read. Prefer passing provenance/artifact handles from the same loaded snapshot; do not independently reread mutable source files after the decision.
5. Bind the manifest into the event identity, evidence digest, and event digest.
6. Extend Replay with explicit artifact-root resolution and independent source validation.
7. Add one no-mock end-to-end test that captures source bytes, writes one isolated Journal event, reloads artifacts independently, and reproduces the same Mother result.
8. Run exact-head full regression, dashboard/browser checks, and CI. Then perform a separate real VPS-source validation in a disposable workspace. Do not touch the dirty checkout.
9. Obtain independent human review of the exact combined head before any merge decision.

## Explicitly deferred / unresolved

- A live snapshot that actually emits a Trend Candidate and proves raw-source binding for both Trend and Range. The latest real VPS snapshot emitted zero Trend candidates; the deterministic fixture already proves the Trend candidate/shared-family-snapshot path.
- Independent human review of PR #598/#599 combined authority and runtime head.
- Artifact retention limits and disk budget. The project has a strict sub-10-GB footprint target; the artifact store must be bounded by an explicit reviewed policy, but no evidence may be deleted automatically to meet the target.
- Multi-market generalization. The current source contract is deliberately scoped to the canonical Gate.io Public Spot BTC_USDT input; adapters remain market-independent by design but are not expanded here.

## Verified baseline to reuse — do not repeat

- PR #598: Mother authority contract / fail-closed Candidate-Proposal conflict and Journal Replay hardening; Draft/HOLD, unmerged.
- PR #599: persisted runtime → seven specialists → witness → append-only Journal → deterministic Replay E2E; Draft/HOLD, unmerged.
- PR #599 validated code head: `2e6b01a4c88a4111ad45ddd0dadc73c03a7a20fa`; 1,890 passed, 84 subtests passed; Native Dashboard PASS; Browser Render PASS; exact-head CI 3/3.
- PR #599 later head `33dc3dd48207d3075f6a0172f7993c9eed92864d` contains checkpoint documentation only after the validated code head.
- Exact VPS-source run at 2026-12-08 09:31:19 UTC completed in a disposable temporary workspace; Replay `VERIFIED`; final Mother result `NO_TRADE`; no Trend Candidate on that real snapshot; no orders.
- Raw source hashes, byte lengths, record counts, stages, and isolation proof are recorded in `MASTER_CHECKPOINT_ADDENDUM_2026-12-08_MOTHER_RUNTIME_JOURNAL_E2E.md`.
- VPS checkout remains dirty and untouched at branch `feat/no-trade-counterfactual-maturity-v2`, HEAD `30794d906e2a8ec4ea401c967c32bee1b1c08164`. Never switch/reset/clean it.

## Completion definition

This work is complete only when an independent replay process, given the Journal event plus the immutable artifact root and pinned implementation versions, can verify the exact original bytes, re-run the source-to-decision path, and reproduce the same final Mother decision and reason set. A matching hash alone, a deterministic fixture alone, or a replay of stored evidence alone does not satisfy this definition.

**Safety state:** Draft/HOLD. No merge, deployment, production writes, execution authority change, order, leverage, or capital movement.
