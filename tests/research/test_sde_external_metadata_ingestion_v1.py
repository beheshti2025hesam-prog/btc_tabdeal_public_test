from __future__ import annotations

import hashlib
import json

import pytest

from research.sde_external_metadata_ingestion_v1 import (
    fetch_metadata_batch,
    ingest_external_metadata,
)
from research.sde_strategy_research_cycle_v1 import HashChainQueue, enqueue_hypothesis


OPENALEX_URL = (
    "https://api.openalex.org/works?per-page=1&select="
    "id%2Cdoi%2Ctitle%2Cpublication_date%2Cauthorships"
)
CROSSREF_URL = (
    "https://api.crossref.org/works?rows=1&select="
    "DOI%2Ctitle%2Cauthor%2Cpublished-print%2Cpublished-online%2Cpublished%2Ccontainer-title"
)


def openalex_body():
    return json.dumps({"results": [{
        "id": "https://openalex.org/W123",
        "doi": "https://doi.org/10.1234/example",
        "title": "A bounded metadata record",
        "publication_date": "2024-01-02",
        "authorships": [{"author": {"display_name": "A. Author"}}],
    }]}).encode()


def test_openalex_fetch_parses_envelope_and_binds_exact_response_hash(monkeypatch):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    body = openalex_body()
    rows = fetch_metadata_batch(
        "openalex_metadata_v1", OPENALEX_URL,
        transport=lambda url, timeout, cap: (200, body),
    )
    assert len(rows) == 1
    assert rows[0]["response_sha256"] == hashlib.sha256(body).hexdigest()
    assert rows[0]["metadata"]["title"] == "A bounded metadata record"


def test_crossref_fetch_parses_message_items(monkeypatch):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    body = json.dumps({"message": {"items": [{
        "DOI": "10.5555/example",
        "title": ["Crossref title"],
        "author": [{"given": "B", "family": "Writer"}],
        "published": {"date-parts": [[2023, 4, 5]]},
        "container-title": ["Journal"],
    }]}}).encode()
    rows = fetch_metadata_batch(
        "crossref_metadata_v1", CROSSREF_URL,
        transport=lambda url, timeout, cap: (200, body),
    )
    assert rows[0]["metadata"]["doi"] == "10.5555/example"


@pytest.mark.parametrize(("status", "error"), [
    (302, "REDIRECT_FORBIDDEN"),
    (429, "TEMPORARY_FAILURE"),
    (503, "TEMPORARY_FAILURE"),
    (403, "HTTP_ERROR"),
])
def test_http_statuses_fail_closed(monkeypatch, status, error):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    with pytest.raises((ValueError, RuntimeError), match=error):
        fetch_metadata_batch(
            "openalex_metadata_v1", OPENALEX_URL,
            transport=lambda url, timeout, cap: (status, b""),
        )


def test_timeout_and_oversized_response_fail_closed(monkeypatch):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    def timeout(url, seconds, cap):
        raise TimeoutError("fixture")
    with pytest.raises(TimeoutError):
        fetch_metadata_batch("openalex_metadata_v1", OPENALEX_URL, transport=timeout)
    with pytest.raises(ValueError, match="TOO_LARGE"):
        fetch_metadata_batch(
            "openalex_metadata_v1", OPENALEX_URL,
            transport=lambda url, seconds, cap: (200, b"x" * (cap + 1)),
        )


@pytest.mark.parametrize("body", [b"{", b"[]", b'{"results":[]}'])
def test_malformed_provider_envelopes_fail_closed(monkeypatch, body):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    with pytest.raises(ValueError, match="PROVIDER_"):
        fetch_metadata_batch(
            "openalex_metadata_v1", OPENALEX_URL,
            transport=lambda url, seconds, cap: (200, body),
        )


def test_invalid_host_is_rejected_before_transport(monkeypatch):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    called = []
    with pytest.raises(ValueError, match="SCOPE_INVALID"):
        fetch_metadata_batch(
            "openalex_metadata_v1", "https://evil.example/works?select=id",
            transport=lambda *args: called.append(args),
        )
    assert called == []


def test_ingestion_persists_provenance_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("research.sde_external_metadata_ingestion_v1._rate_limit", lambda _: None)
    body = openalex_body()
    queue = HashChainQueue(
        tmp_path / "sde.jsonl",
        minimum_free_bytes=0,
    )
    kwargs = dict(
        adapter_id="blackbox_range_v2",
        definition={
            "family_id": "range_mean_reversion",
            "regime": "RANGE",
            "feature": "choppiness_14",
            "operator": "gte",
            "value": 0.6,
        },
        multiple_testing_family="EXT-METADATA-TEST",
        transport=lambda url, timeout, cap: (200, body),
    )
    first = ingest_external_metadata(queue, "openalex_metadata_v1", OPENALEX_URL, **kwargs)
    second = ingest_external_metadata(queue, "openalex_metadata_v1", OPENALEX_URL, **kwargs)
    rows = queue.read()
    assert first["journal_events"] == 1
    assert second["journal_events"] == 1
    assert len(rows) == 1
    hypothesis = rows[0]["payload"]["hypothesis"]
    assert hypothesis["source_provenance"]["source_id"] == "openalex_metadata_v1"
    assert hypothesis["source_provenance"]["response_sha256"] == hashlib.sha256(body).hexdigest()
    assert hypothesis["research_only"] is True
    assert hypothesis["risk_gate_bypass"] is False
    assert hypothesis["execution_enabled"] is False

    # A second retrieval has a different timestamp and therefore a different
    # full hypothesis hash. The queue's locked source-identity dedupe must still
    # return the original event rather than append a duplicate.
    import copy
    replayed = copy.deepcopy(hypothesis)
    replayed["source_provenance"]["retrieved_at_utc"] = "2026-12-24T00:00:00Z"
    replayed["hypothesis_sha256"] = "f" * 64
    duplicate = enqueue_hypothesis(queue, replayed)
    assert duplicate["event_sha256"] == rows[0]["event_sha256"]
    assert len(queue.read()) == 1
