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
