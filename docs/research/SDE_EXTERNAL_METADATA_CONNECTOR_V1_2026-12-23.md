# SDE Approved Scholarly Metadata Sources — v1

**Approval:** User authorization received 2026-12-23.  
**Scope:** OpenAlex and Crossref bibliographic metadata only.  
**Implementation branch:** `research/sde-strategy-research-evolution-v1-20261223`.  
**Parent PR:** #750 (Draft/Open/Unmerged).

## Enabled source registry entries

Two source IDs are enabled in the code-level allowlist:

| Source ID | Exact API host | Path scope | Reuse status | Request budget |
|---|---|---|---|---|
| `openalex_metadata_v1` | `api.openalex.org` | `/works` | CC0 bibliographic metadata | 1 req/s, concurrency 1 |
| `crossref_metadata_v1` | `api.crossref.org` | `/works` | CC0 bibliographic metadata | 1 req/s, concurrency 1 |

The URL validator enforces HTTPS, exact provider hostname, exact `/works` path family, allowed query-key sets, exact provider-specific `select` projections (excluding abstract/full-text fields), no credentials/fragments, duplicate-key rejection and bounded query values. Per-batch maximum is 25 records; response maximum is 256 KiB. These are conservative local limits, not claims about provider maximums.

## Strictly excluded

- Abstracts, abstract inverted indexes, snippets, descriptions, PDF URLs, PDFs, full text, attachments, notebooks, code or executable content.
- Any provider other than the two named sources (arXiv remains deferred).
- Any automatic crawling, recurring schedule, unattended network fetcher, or runtime credentials.
- Any trading decision, Mother/Risk Gate authority, training/performance eligibility, promotion, Paper/Live activation or order.

The normalizer recursively rejects content-bearing fields, emits only a compact set of bibliographic metadata, binds response and normalized-metadata SHA-256 hashes, and marks `metadata_only=true` / `full_text_ingested=false`.

## SDE intake behavior

Normalized metadata can be attached to a preregistered AUTO_EXTERNAL hypothesis through the core immutable SDE intake contract. The core accepts the metadata provenance schema only when it is explicitly CC0, metadata-only, full-text-not-ingested, and hash-bound. The resulting hypothesis inherits the existing research-only authority flags and remains subject to adapter validation, replay, cost evidence and independent review. Metadata discovery is not evidence that a trading strategy works.

## Operational boundary

This change enables and allowlists the two metadata providers in code. It does **not** make an external HTTP request or activate a network fetcher. A caller must still supply a bounded provider response and its retrieval timestamp, byte count and SHA-256. A separately reviewed retrieval worker is still required before automated discovery can run.

No changes to the sealed 2025 dataset, Mother, Confirmation or Risk Gate. No merge, deploy, scheduled worker, Paper/Live activation or orders.


## Integrity hardening follow-up — 2026-12-23

A post-CI code review found two provenance-quality gaps and closed them in the research branch:

- OpenAlex's CC0 evidence now points to its official data licensing/pricing statement rather than the generic homepage.
- DOI URLs are normalized to canonical DOI identifiers and malformed DOI values are rejected.
- The metadata freeze boundary revalidates the allowlisted source, provider identity, exact metadata field set, CC0 status, evidence URIs, canonical DOI, normalized metadata hash, response hash shape/size and retrieval timestamp. Tampered metadata/license/source is rejected before core intake.
- The normalizer now receives the exact bounded response bytes and verifies byte length and SHA-256 against the supplied digest. OpenAlex field projection was narrowed to omit `primary_location`, avoiding incidental PDF/landing-page metadata.
- The full repository regression workflow now has `workflow_dispatch` so this branch's new SDE tests can be run manually when connector-generated commits do not emit GitHub Actions events.

New focused cases cover canonical DOI, tampered metadata/license/source, exact response-byte/hash binding and response-size mismatch. **These follow-up commits are newer than the last green CI HEAD and have not yet been executed by CI.** The previous green run (HEAD `8f70f9f`) therefore does not certify these later changes. Run the full-suite workflow on this branch before treating this hardening as accepted.


## Bounded retrieval adapter implementation — 2026-12-23

An isolated live retrieval adapter is now present in
`research/sde_external_metadata_ingestion_v1.py`, with deterministic mocked
transport tests in `tests/research/test_sde_external_metadata_ingestion_v1.py`.
It performs only GET requests to the existing validated provider URLs, disables
redirect following, enforces a 12-second default / 30-second maximum timeout,
reads at most the configured response cap plus one byte, validates the exact
OpenAlex `results` or Crossref `message.items` envelope, hashes the exact
response bytes, and delegates metadata normalization/freezing to the existing
validator. HTTP 429 and 5xx responses fail closed without automatic retries.

Accepted records are passed to the existing `freeze_metadata_hypothesis` and
`HashChainQueue`; no parallel journal or Blackbox bridge was introduced.
External metadata deduplication is enforced under the queue's existing
process lock using stable hypothesis identity plus metadata and response hashes,
so a later retrieval timestamp does not create duplicate queue events.
All existing research-only authority flags remain false for training,
performance, paper activation, execution and order placement.

**Verification status:** code and mocked tests are committed to the isolated
PR branch, but the new tests have not yet been executed by GitHub Actions.
The adapter has not been invoked against OpenAlex or Crossref, no live external
request has been made, and no scheduled/background worker is enabled. Do not
treat this implementation as accepted until the exact latest HEAD passes the
focused tests and full repository regression. No merge, VPS deployment,
Paper/Live activation or orders.


## Live provider verification — 2026-12-23

The HES VPS performed a one-shot HTTP GET against each exact allowlisted endpoint using the required metadata-only `select` projection and a one-record cap. Both returned HTTP 200. The exact `research.sde_external_metadata_ingestion_v1` adapter was then run from source commit `c043fd2635de4a21b7c74b67aef97e2689cca9fb`: each live response was normalized, hash-bound, frozen and appended to a temporary isolated HashChainQueue. The two events preserved provider identity, CC0 license evidence, metadata SHA-256, exact response-body SHA-256, and explicit metadata-only / no-full-text flags. A second ingestion of each captured response produced no duplicate Journal event.

This smoke test used a temporary Journal which was deleted after verification. It did not append to the persistent HES Journal or alter production state. It validates real provider connectivity and the current adapter-to-Journal code path, but it does not activate a persistent worker or scheduler.

