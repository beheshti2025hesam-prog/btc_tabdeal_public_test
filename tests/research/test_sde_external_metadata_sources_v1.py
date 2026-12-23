from __future__ import annotations

import copy
import hashlib
import pytest

from research.sde_external_metadata_sources_v1 import (
    SOURCE_REGISTRY,
    freeze_metadata_hypothesis,
    normalize_metadata_batch,
    validate_metadata_request_url,
)

NOW = "2026-12-23T18:00:00Z"
RESPONSE = b'bounded fixture metadata response'
RESPONSE_HASH = hashlib.sha256(RESPONSE).hexdigest()


def openalex_record(**overrides):
    base = {
        "id": "https://openalex.org/W123",
        "doi": "https://doi.org/10.1234/example",
        "title": "Market Regime Detection with Robust Statistics",
        "publication_date": "2024-06-01",
        "authorships": [{"author": {"display_name": "A. Researcher"}}],
        "primary_location": {"source": {"display_name": "Journal of Market Methods"}},
    }
    return {**base, **overrides}


def crossref_record(**overrides):
    base = {
        "DOI": "10.5555/crossref.example",
        "title": ["Causal Market Regime Estimation"],
        "author": [{"given": "B.", "family": "Scientist"}],
        "published-print": {"date-parts": [[2023, 5, 2]]},
        "container-title": ["Quantitative Finance Review"],
    }
    return {**base, **overrides}


def test_metadata_request_urls_are_exact_host_and_path_scoped():
    assert validate_metadata_request_url("openalex_metadata_v1",
        "https://api.openalex.org/works?per-page=10&select=id%2Cdoi%2Ctitle%2Cpublication_date%2Cauthorships") .startswith("https://api.openalex.org/works")
    assert validate_metadata_request_url("crossref_metadata_v1",
        "https://api.crossref.org/works?rows=10&select=DOI%2Ctitle%2Cauthor%2Cpublished-print%2Cpublished-online%2Cpublished%2Ccontainer-title").startswith("https://api.crossref.org/works")
    for source_id, url in [
        ("openalex_metadata_v1", "https://evil.example/works"),
        ("openalex_metadata_v1", "http://api.openalex.org/works"),
        ("openalex_metadata_v1", "https://api.openalex.org/authors"),
        ("crossref_metadata_v1", "https://api.crossref.org/works?mailto=x&access_token=secret"),
        ("crossref_metadata_v1", "https://api.crossref.org/works?rows=1&ROWS=2"),
    ]:
        with pytest.raises(ValueError):
            validate_metadata_request_url(source_id, url)


def test_provider_rate_limits_are_conservative_and_single_threaded():
    assert all(x["requests_per_second"] == 1 and x["max_concurrency"] == 1
               for x in SOURCE_REGISTRY.values())


def test_only_two_approved_metadata_sources_are_enabled():
    assert set(SOURCE_REGISTRY) == {"openalex_metadata_v1", "crossref_metadata_v1"}
    assert all(x["enabled"] and x["metadata_only"] and x["license_status"] == "CC0"
               for x in SOURCE_REGISTRY.values())
    assert all(x["api_path_prefix"] == "/works" for x in SOURCE_REGISTRY.values())


def test_openalex_metadata_normalizes_without_abstract_or_full_text():
    result = normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
        retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)
    assert len(result) == 1
    row = result[0]
    assert row["metadata"]["provider"] == "OpenAlex"
    assert row["metadata"]["title"] == "Market Regime Detection with Robust Statistics"
    assert row["metadata"]["metadata_license"] == "CC0"
    assert row["metadata_only"] is True and row["full_text_ingested"] is False
    assert "abstract" not in row["metadata"] and "full_text" not in row["metadata"]


def test_crossref_metadata_normalizes_doi_authors_and_date():
    result = normalize_metadata_batch("crossref_metadata_v1", [crossref_record()],
        retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)
    metadata = result[0]["metadata"]
    assert metadata["doi"] == "10.5555/crossref.example"
    assert metadata["authors"] == ["B. Scientist"]
    assert metadata["publication_date"] == "2023-05-02"


@pytest.mark.parametrize("source_id", ["unknown", "arxiv_metadata_v1"])
def test_unknown_or_deferred_sources_are_rejected(source_id):
    with pytest.raises(ValueError, match="NOT_ALLOWLISTED"):
        normalize_metadata_batch(source_id, [openalex_record()], retrieved_at_utc=NOW,
            response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)


@pytest.mark.parametrize("record", [
    {"abstract": "not permitted"},
    {"abstract_inverted_index": {"market": [0]}},
    {"full_text": "not permitted"},
    {"pdf_url": "https://publisher.example/paper.pdf"},
    {"snippet": "not permitted"},
])
def test_abstracts_snippets_and_full_text_are_rejected(record):
    with pytest.raises(ValueError, match="CONTENT_FIELD_FORBIDDEN"):
        normalize_metadata_batch("openalex_metadata_v1", [openalex_record(**record)],
            retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)


def test_batch_and_response_caps_fail_closed():
    with pytest.raises(ValueError, match="BATCH_LIMIT"):
        normalize_metadata_batch("openalex_metadata_v1", [openalex_record()] * 26,
            retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)
    with pytest.raises(ValueError, match="RESPONSE_SIZE"):
        normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
            retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=300_000, response_sha256=RESPONSE_HASH)


def test_response_bytes_and_hash_are_bound_exactly():
    with pytest.raises(ValueError, match="RESPONSE_HASH_MISMATCH"):
        normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
            retrieved_at_utc=NOW, response_body=b"altered response",
            response_bytes=len(b"altered response"), response_sha256=RESPONSE_HASH)
    with pytest.raises(ValueError, match="RESPONSE_SIZE_MISMATCH"):
        normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
            retrieved_at_utc=NOW, response_body=RESPONSE,
            response_bytes=len(RESPONSE) + 1, response_sha256=RESPONSE_HASH)


def test_invalid_hash_and_timestamp_fail_closed():
    with pytest.raises(ValueError, match="RESPONSE_HASH"):
        normalize_metadata_batch("crossref_metadata_v1", [crossref_record()],
            retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256="bad")
    with pytest.raises(ValueError, match="RETRIEVED_AT"):
        normalize_metadata_batch("crossref_metadata_v1", [crossref_record()],
            retrieved_at_utc="2026-12-23T18:00:00", response_body=RESPONSE, response_bytes=len(RESPONSE),
            response_sha256=RESPONSE_HASH)


def test_doi_url_is_normalized_to_canonical_doi():
    normalized = normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
        retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)[0]
    assert normalized["metadata"]["doi"] == "10.1234/example"


def test_freeze_rejects_tampered_metadata_hash_license_and_source():
    normalized = normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
        retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)[0]
    kwargs = dict(hypothesis_id="EXT-META-TAMPER", adapter_id="blackbox_range_v2",
        definition={"family_id": "range_mean_reversion", "regime": "RANGE",
                    "feature": "choppiness_14", "operator": "gte", "value": 0.6},
        multiple_testing_family="EXT-META-2026-12")
    tampered = copy.deepcopy(normalized)
    tampered["metadata"]["title"] = "tampered title"
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        freeze_metadata_hypothesis(tampered, **kwargs)
    tampered = copy.deepcopy(normalized)
    tampered["license_status"] = "OPEN_ACCESS"
    with pytest.raises(ValueError, match="LICENSE_OR_SCOPE"):
        freeze_metadata_hypothesis(tampered, **kwargs)
    tampered = copy.deepcopy(normalized)
    tampered["source_id"] = "arxiv_metadata_v1"
    with pytest.raises(ValueError, match="NOT_ALLOWLISTED"):
        freeze_metadata_hypothesis(tampered, **kwargs)


def test_metadata_hypothesis_enters_research_only_core_intake():
    normalized = normalize_metadata_batch("openalex_metadata_v1", [openalex_record()],
        retrieved_at_utc=NOW, response_body=RESPONSE, response_bytes=len(RESPONSE), response_sha256=RESPONSE_HASH)[0]
    hypothesis = freeze_metadata_hypothesis(
        normalized, hypothesis_id="EXT-META-001", adapter_id="blackbox_range_v2",
        definition={"family_id": "range_mean_reversion", "regime": "RANGE",
                    "feature": "choppiness_14", "operator": "gte", "value": 0.6},
        multiple_testing_family="EXT-META-2026-12",
    )
    assert hypothesis["intake_source"] == "AUTO_EXTERNAL"
    assert hypothesis["source_provenance"]["metadata_only"] is True
    assert hypothesis["source_provenance"]["full_text_ingested"] is False
    assert hypothesis["training_eligible"] is False
    assert hypothesis["performance_eligible"] is False
    assert hypothesis["execution_enabled"] is False
    assert hypothesis["risk_gate_bypass"] is False
