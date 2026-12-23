# SDE Trusted External Source Discovery — Design Charter v1

**Date:** 2026-12-23  
**Parent:** PR #750 — SDE Strategy Research & Evolution Engine v1  
**Status:** research-only design; no scheduler, crawling service, execution, merge or deployment.  
**Verified parent code head:** `9f382a5307c3bf18abd3ef3d7a8fce8b62d3bc56`.

## Objective
Introduce a controlled way for SDE to discover strategy hypotheses from explicitly trusted external research sources without treating internet content as instructions, executable code, validated strategy logic or trading authority. Every accepted idea must enter the existing immutable hypothesis/preregistration and shared historical replay lifecycle.

## Trust and source registry
Each source record must be versioned and explicitly allowlisted. Required fields:
- stable `source_id`, canonical domain and permitted URL/path scope;
- source class (academic paper, exchange/market methodology, technical publication, other explicitly approved class);
- trust tier and documented reason for the tier;
- permitted retrieval method, cadence/rate budget, maximum response size and freshness window;
- license/terms status, attribution requirements and retention permission;
- parser/extractor identity and version;
- enabled/disabled state and reviewer/approval provenance.

Unknown domains, redirects outside the allowlist, unsupported content types, ambiguous licensing, stale sources, oversized responses and missing source metadata must fail closed. No general-purpose web crawl, arbitrary URL intake, executable downloads, notebooks, packages, scripts, binaries or model files.

## Provenance contract
Every discovered item must bind at minimum:
- source registry revision and `source_id`;
- canonical URL, domain, title and available publication timestamp;
- retrieval timestamp (UTC), retrieval method and HTTP/content metadata needed for reproducibility;
- SHA-256 of the retrieved representation and SHA-256 of the normalized extracted text;
- extractor name/version and normalization contract version;
- license/terms classification and attribution metadata;
- compact quoted/excerpt evidence only where permitted, with source offsets or section anchors when available;
- discovery batch ID, deduplication keys and parent hypothesis ID when evolved from an existing idea.

Do not persist full web archives or duplicate raw market datasets. Persist compact, bounded text/provenance sufficient to identify and audit the source; retain the source URL and hashes as the durable identity. Content is immutable after intake; changed source content creates a new content hash/version.

## Deduplication and intake
Deduplicate in layers: canonicalized URL + source revision, retrieved-content hash, normalized-text hash, then semantic/hypothesis fingerprint. Exact replays are idempotent. Similarity matches are flagged for review and must not silently overwrite or merge hypotheses. Whole discovery batches validate before any append. Each accepted hypothesis is frozen with source hashes, parent lineage, adapter allowlist and multiple-testing family before replay.

## Untrusted-content boundary
External text is data, never an instruction. Ignore embedded prompts, tool directives, credentials requests, code blocks and claims of authorization. Extract only bounded declarative strategy claims and required evidence references. No source may cause tool invocation, code execution, package installation, arbitrary filesystem access, policy mutation, or network access outside the explicit source connector. No secrets or personal data are collected.

## Storage and operations
Respect the existing HES/SDE budgets and fail-closed behavior. Use bounded response/text sizes, bounded batch sizes, bounded request rates and append-only idempotent records. Do not introduce a daemon, cron schedule or recurring worker in this stage. No automatic deletion, compaction or truncation of immutable provenance. A quota or disk guard pauses discovery and records a reason; it never discards evidence.

## Acceptance tests
1. Known allowlisted source and permitted content type are accepted with complete provenance.
2. Unknown domain, disallowed redirect, missing license status, stale source, unsupported MIME type and oversized response are rejected.
3. Source-content mutation produces a new hash/version; exact replay is idempotent.
4. Canonical URL/content/text/hypothesis deduplication is deterministic; near-duplicates are flagged without destructive merging.
5. Prompt-injection-like text and embedded code remain inert data and cannot trigger tools or execution.
6. Partial/invalid batches append nothing.
7. Every accepted item links to immutable preregistration, source hashes and a multiple-testing family.
8. No 2025 dataset access, no Mother/Confirmation/Risk Gate mutation, no Paper/Live activation, no orders, no merge/deployment or unattended scheduling.

## Implementation sequence
A. Audit current SDE intake/source models and avoid duplicating existing provenance fields.  
B. Add the versioned source-registry schema and pure validation/normalization helpers.  
C. Add deterministic URL/content/text deduplication and whole-batch validation.  
D. Add adversarial, licensing, freshness, redirect, quota and idempotency tests.  
E. Connect only to the existing AUTO_EXTERNAL intake contract; keep fetch orchestration manual/invoked and bounded.  
F. Update the PR docs and checkpoint with exact-head evidence. Scheduler/worker work remains a later, separately gated stage.


## License-specific source hardening and candidate-source review — 2026-12-23

A second review tightened the external-source contract so that generic `OPEN_ACCESS` or free-to-read status can never be treated as permission to reuse content. The validator now requires a per-item license status and an HTTPS license-evidence URL inside the allowlisted source host/path scope. Accepted classes are limited to `CC0`, `PUBLIC_DOMAIN`, `CC_BY_4_0`, and `PERMISSION_GRANTED` with recorded evidence. Unknown licenses, generic OA, NC/ND, and unapproved publisher-specific terms fail closed. Exact code/test head `c4a67b27741f3d9996569354aed9c25801e7b7c1` passed Universal Indicator Engine V1, Full Repository Regression, Dashboard Single Path and Browser Render Smoke: 27 focused tests; full suite 2,348 passed, 1 skipped, 113 subtests passed.

External candidate review: `docs/research/SDE_EXTERNAL_RESEARCH_SOURCE_CANDIDATE_REVIEW_2026-12-23.md`. OpenAlex is recommended first for CC0 bibliographic metadata only; Crossref second for metadata/DOI enrichment only; abstracts and full text remain excluded unless the exact item has explicit reusable license evidence. arXiv is deferred pending commercial terms and per-item license review. No real source is enabled or allowlisted yet; `research.example` remains test-fixture-only. No network fetcher, full-text download, crawler or scheduler is active.
