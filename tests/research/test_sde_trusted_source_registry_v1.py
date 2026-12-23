from __future__ import annotations

import pytest

from research.sde_strategy_research_cycle_v1 import HashChainQueue, freeze_intake, ingest_discovered_hypotheses
from research.sde_trusted_source_registry_v1 import (
    canonicalize_source_url,
    ingest_external_discovery_batch,
    validate_external_source_item,
)

NOW = "2026-12-23T12:00:00Z"
REGISTRY = {
    "fixture-paper": {
        "canonical_domain": "research.example",
        "allowed_hosts": ["research.example"],
        "allowed_path_prefixes": ["/papers/"],
        "source_class": "ACADEMIC_RESEARCH",
        "trust_tier": "A",
        "retrieval_method": "MANUAL_FETCH",
        "max_response_bytes": 4096,
        "freshness_days": 180,
        "allowed_license_statuses": ["CC_BY_4_0"],
        "license_evidence_uri": "https://research.example/license",
        "attribution": "Research Example",
        "approved_at_utc": "2026-12-01T00:00:00Z",
        "approval_ref": "fixture-approval-001",
        "enabled": True,
    }
}


def item(**overrides):
    raw = "<html><body>Range strategy paper</body></html>"
    base = {
        "source_id": "fixture-paper",
        "url": "https://research.example/papers/range?b=2&a=1",
        "final_url": "https://research.example/papers/range?a=1&b=2",
        "title": "Range Strategy Paper",
        "published_at_utc": "2026-12-20T00:00:00Z",
        "fetched_at_utc": NOW,
        "content_type": "text/html",
        "license_status": "CC_BY_4_0",
        "license_evidence_uri": "https://research.example/papers/range#license",
        "raw_content": raw,
        "response_bytes": len(raw.encode()),
        "extracted_text": "  Range   strategy paper ",
        "extractor_id": "fixture-html",
        "extractor_version": "1",
        "hypothesis_id": "EXT-RANGE-001",
        "adapter_id": "blackbox_range_v2",
        "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                       "feature": "choppiness_14", "operator": "gte", "value": 0.6},
    }
    return {**base, **overrides}


def test_canonical_url_normalizes_host_and_query_and_rejects_non_https():
    url, host, path = canonicalize_source_url("https://RESEARCH.example:443/papers/a?z=2&a=1")
    assert url == "https://research.example/papers/a?a=1&z=2"
    assert host == "research.example" and path == "/papers/a"
    with pytest.raises(ValueError, match="SCHEME"):
        canonicalize_source_url("http://research.example/papers/a")


@pytest.mark.parametrize("url,reason", [
    ("https://127.0.0.1/papers/x", "HOST_NOT_PUBLIC"),
    ("https://localhost/papers/x", "HOST_NOT_PUBLIC"),
    ("https://research.example/papers/x?access_token=secret", "SENSITIVE_QUERY"),
    ("https://research.example/papers/x?api-key=secret", "SENSITIVE_QUERY"),
    ("https://research.example/papers/x?a=1&a=2", "DUPLICATE_QUERY_KEY"),
    ("https://research.example/papers/%2fprivate", "PATH_INVALID"),
    ("https://research.example/papers/%2e%2e/private", "PATH_INVALID"),
])
def test_url_canonicalizer_rejects_private_hosts_secrets_and_encoded_traversal(url, reason):
    with pytest.raises(ValueError, match=reason):
        canonicalize_source_url(url)


def test_valid_source_returns_compact_hash_bound_provenance():
    result = validate_external_source_item(REGISTRY, item(), now_utc=NOW)
    provenance = result["source_provenance"]
    assert provenance["schema"] == "hes_sde_external_source_provenance_v1"
    assert provenance["source_hashes"] == result["source_hashes"]
    assert provenance["raw_content_sha256"] and provenance["normalized_text_sha256"]
    assert result["normalized_text"] == "Range strategy paper"


@pytest.mark.parametrize("changes,reason", [
    ({"source_id": "unknown"}, "NOT_ALLOWLISTED"),
    ({"final_url": "https://evil.example/papers/range"}, "REDIRECT_OUT_OF_SCOPE"),
    ({"url": "https://research.example/private/range"}, "PATH_OUT_OF_SCOPE"),
    ({"url": "http://research.example/papers/range"}, "SCHEME"),
    ({"published_at_utc": "2020-01-01T00:00:00Z"}, "STALE"),
    ({"content_type": "application/octet-stream"}, "CONTENT_TYPE_UNSUPPORTED"),
    ({"license_evidence_uri": "https://evil.example/papers/license"}, "LICENSE_EVIDENCE_OUT_OF_SCOPE"),
    ({"raw_content": "x" * 5000, "response_bytes": 5000}, "RESPONSE_TOO_LARGE"),
    ({"fetched_at_utc": "2026-12-23T12:00:00"}, "FETCH_TIME_INVALID"),
])
def test_external_source_rejects_untrusted_or_invalid_items(changes, reason):
    with pytest.raises(ValueError, match=reason):
        validate_external_source_item(REGISTRY, item(**changes), now_utc=NOW)


def test_disabled_or_unlicensed_sources_fail_closed():
    disabled = {"fixture-paper": {**REGISTRY["fixture-paper"], "enabled": False}}
    with pytest.raises(ValueError, match="DISABLED"):
        validate_external_source_item(disabled, item(), now_utc=NOW)
    unlicensed = {"fixture-paper": {**REGISTRY["fixture-paper"], "allowed_license_statuses": ["OPEN_ACCESS"]}}
    with pytest.raises(ValueError, match="LICENSE_NOT_APPROVED"):
        validate_external_source_item(unlicensed, item(), now_utc=NOW)


def test_free_to_read_without_reuse_license_is_rejected():
    with pytest.raises(ValueError, match="LICENSE_NOT_APPROVED"):
        validate_external_source_item(REGISTRY, item(license_status="OPEN_ACCESS"), now_utc=NOW)
    with pytest.raises(ValueError, match="LICENSE_NOT_APPROVED"):
        validate_external_source_item(REGISTRY, item(license_status="CC_BY_NC_4_0"), now_utc=NOW)


def test_external_intake_requires_provenance_and_legacy_path_is_blocked(tmp_path):
    with pytest.raises(ValueError, match="TRUSTED_SOURCE_VALIDATION"):
        freeze_intake({
            "hypothesis_id": "EXT-1", "intake_source": "AUTO_EXTERNAL",
            "adapter_id": "blackbox_range_v2",
            "definition": {"family_id": "range", "value": 0.5},
            "source_hashes": {"source": "a" * 64},
        })
    forged = {
        "schema": "hes_sde_external_source_provenance_v1",
        "source_hashes": {"source": "a" * 64},
    }
    with pytest.raises(ValueError, match="TRUSTED_SOURCE_VALIDATION"):
        freeze_intake({
            "hypothesis_id": "EXT-2", "intake_source": "AUTO_EXTERNAL",
            "adapter_id": "blackbox_range_v2",
            "definition": {"family_id": "range", "value": 0.5},
            "source_hashes": {"source": "a" * 64},
            "source_provenance": forged,
        })
    queue = HashChainQueue(tmp_path / "legacy-external.jsonl", minimum_free_bytes=0)
    with pytest.raises(ValueError, match="TRUSTED_SOURCE_VALIDATION"):
        ingest_discovered_hypotheses(queue, [], intake_source="AUTO_EXTERNAL",
            adapter_id="blackbox_range_v2", source_hashes={"source": "a" * 64},
            multiple_testing_family="external")


def test_batch_validation_is_atomic_and_persists_provenance(tmp_path):
    queue = HashChainQueue(tmp_path / "external.jsonl", minimum_free_bytes=0)
    valid = item()
    accepted = ingest_external_discovery_batch(queue, [valid], registry=REGISTRY,
        multiple_testing_family="EXT-RANGE-2026-12", now_utc=NOW)
    assert len(accepted) == 1
    stored = queue.read()[0]["payload"]["hypothesis"]
    assert stored["intake_source"] == "AUTO_EXTERNAL"
    assert stored["source_provenance"]["canonical_domain"] == "research.example"
    assert stored["source_provenance"]["source_hashes"] == stored["source_hashes"]

    before = len(queue.read())
    with pytest.raises(ValueError, match="NOT_ALLOWLISTED"):
        ingest_external_discovery_batch(queue, [item(hypothesis_id="EXT-2"), item(source_id="evil")],
            registry=REGISTRY, multiple_testing_family="EXT-RANGE-2026-12", now_utc=NOW)
    assert len(queue.read()) == before


def test_identical_source_item_is_content_address_deterministic():
    first = validate_external_source_item(REGISTRY, item(), now_utc=NOW)
    second = validate_external_source_item(REGISTRY, item(), now_utc=NOW)
    assert first["source_hashes"] == second["source_hashes"]
    assert first["source_provenance"]["deduplication_keys"] == second["source_provenance"]["deduplication_keys"]
