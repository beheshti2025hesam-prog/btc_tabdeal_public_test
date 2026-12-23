# SDE External Research Source Candidate Review — 2026-12-23

**Status:** research-only candidate assessment. No production source is enabled or allowlisted by this document.

## Recommended discovery indexes

### 1. OpenAlex — first candidate for scholarly metadata discovery

- Candidate API host: `api.openalex.org`.
- Use only bibliographic metadata for the first integration: work ID, title, DOI, authors, publication date, venue, topics, references/citation metadata, and the per-location OA/license indicators.
- OpenAlex states that its own metadata is CC0. Its full-text downloads retain the original source copyright; OpenAlex grants no additional rights to the PDF. Each location has its own license and version, and the license may be unknown.
- Therefore: metadata-only intake can be classified `CC0`; do not store or analyze abstracts/full text unless the exact work/location has an explicit permitted license. For a first full-text pilot, accept only explicit CC BY 4.0 or public-domain/CC0 evidence; reject `other-oa`, unknown, bronze/free-to-read-only, NC, ND and publisher-specific licenses pending separate review.
- Keep full-text retrieval disabled in the initial connector. Query only bounded metadata fields and use small pages, caching and conservative cadence.

Official references:
- https://help.openalex.org/api/
- https://help.openalex.org/data/works/attributes/
- https://help.openalex.org/data/locations/
- https://help.openalex.org/products/fulltext/

### 2. Crossref — second candidate for DOI metadata enrichment

- Candidate API host: `api.crossref.org`.
- Use bibliographic metadata and DOI resolution only. Crossref states that most bibliographic metadata is reusable, and Crossref-generated data is CC0.
- Do not persist or process Crossref abstracts by default: Crossref explicitly notes that abstracts may remain copyrighted by publishers/authors.
- Follow the current polite-pool rules: include a contact email/User-Agent, cache results, back off on 429/403, and respect response rate/concurrency headers. Crossref's December 2025 update states public pool 5 requests/second with concurrency 1 and polite pool 10 requests/second with concurrency 5.
- This is a metadata enrichment source, not a full-text license grant.

Official references:
- https://www.crossref.org/documentation/retrieve-metadata/rest-api/
- https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/
- https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-metadata-license-information/
- https://www.crossref.org/blog/announcing-changes-to-rest-api-rate-limits/

## Deferred candidate

### arXiv

arXiv offers public API access, but its own API guidance says commercial projects should review the API documentation and consider affiliation before use. Article licenses vary by submission; free-to-read is not a blanket commercial reuse or derivative-work permission. Defer activation until a separate commercial-terms and per-paper license review is completed. No arXiv domain is currently allowlisted.

Official reference:
- https://info.arxiv.org/help/api/index.html

## License policy encoded in SDE

The validator now rejects the generic `OPEN_ACCESS` label. The initial allowlist of reuse classes is deliberately narrow:

- `CC0`
- `PUBLIC_DOMAIN`
- `CC_BY_4_0`
- `PERMISSION_GRANTED` with a recorded permission reference

It rejects unknown/unspecified licenses, free-to-read-only or bronze OA, NC/ND licenses, and unapproved publisher-specific terms. Every item must carry its own license status and HTTPS license-evidence URI within the source's allowlisted host/path scope. Attribution remains mandatory.

This policy is intentionally stricter than OpenAlex's broad open-access definition. An `is_oa=true` flag is discovery metadata, not a reuse license.

## Decision and activation gate

Recommended order: OpenAlex metadata-only first, Crossref metadata-only second, arXiv deferred. This is a technical recommendation, not an activation record.

Before any source is enabled, its registry entry must have a reviewed scope, exact host/path, terms/license evidence, source-specific rate/freshness/response caps, approval reference and tests. The production registry remains empty until those source-specific approvals are recorded. No crawler, external HTTP fetcher, full-text download, scheduled worker or automatic discovery schedule is activated by this review.
