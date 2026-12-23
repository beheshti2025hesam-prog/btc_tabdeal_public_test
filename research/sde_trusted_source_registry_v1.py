"""Bounded, provenance-first validation for SDE external research sources.

No network access or source fetching is performed here. Callers must provide
already retrieved bounded content and a versioned, explicitly approved registry.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from research.sde_strategy_research_cycle_v1 import (
    HashChainQueue,
    _SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN,
    canonical_sha256,
    enqueue_hypothesis,
    freeze_intake,
)

SCHEMA = "hes_sde_external_source_provenance_v1"
MAX_GLOBAL_RESPONSE_BYTES = 64 * 1024
ALLOWED_SOURCE_CLASSES = frozenset({
    "ACADEMIC_RESEARCH", "EXCHANGE_METHODOLOGY", "TECHNICAL_PUBLICATION",
})
# Free-to-read is not equivalent to a reuse license. Exclude NC/ND and unknown OA.
ALLOWED_LICENSES = frozenset({"CC0", "PUBLIC_DOMAIN", "CC_BY_4_0", "PERMISSION_GRANTED"})
ALLOWED_CONTENT_TYPES = frozenset({"text/html", "text/plain", "application/pdf"})


def _utc(value: object, code: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(code) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(code)
    return parsed.astimezone(timezone.utc)


def _host(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("SDE_SOURCE_HOST_INVALID")
    try:
        host = value.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("SDE_SOURCE_HOST_INVALID") from exc
    if not host or len(host) > 253 or any(not part or len(part) > 63 for part in host.split(".")):
        raise ValueError("SDE_SOURCE_HOST_INVALID")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("SDE_SOURCE_HOST_NOT_PUBLIC")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("SDE_SOURCE_HOST_NOT_PUBLIC")
    if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", part) for part in host.split(".")):
        raise ValueError("SDE_SOURCE_HOST_INVALID")
    return host


def canonicalize_source_url(value: object) -> tuple[str, str, str]:
    """Return canonical HTTPS URL, exact hostname and path; reject ambiguous URLs."""
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("SDE_SOURCE_URL_INVALID")
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError as exc:
        raise ValueError("SDE_SOURCE_URL_INVALID") from exc
    host = _host(parts.hostname or "")
    if parts.scheme.lower() != "https" or parts.username is not None or parts.password is not None:
        raise ValueError("SDE_SOURCE_URL_SCHEME_OR_CREDENTIALS_INVALID")
    if port not in (None, 443) or parts.fragment:
        raise ValueError("SDE_SOURCE_URL_PORT_OR_FRAGMENT_INVALID")
    path = parts.path or "/"
    if re.search(r"%(?:2f|5c)", path, flags=re.IGNORECASE):
        raise ValueError("SDE_SOURCE_URL_PATH_INVALID")
    decoded_path = unquote(path)
    if "\\" in decoded_path or any(segment in {".", ".."} for segment in decoded_path.split("/")):
        raise ValueError("SDE_SOURCE_URL_PATH_INVALID")
    normalized_path = quote(decoded_path, safe="/%:@!$&'()*+,;=-._~")
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    lowered_keys = [key.lower() for key, _ in query_pairs]
    if len(lowered_keys) != len(set(lowered_keys)):
        raise ValueError("SDE_SOURCE_URL_DUPLICATE_QUERY_KEY")
    if any(re.search(r"(?:token|secret|password|auth|signature|credential|api.?key)", key) for key in lowered_keys):
        raise ValueError("SDE_SOURCE_URL_SENSITIVE_QUERY")
    query = urlencode(sorted(query_pairs), doseq=True)
    canonical = urlunsplit(("https", host, normalized_path, query, ""))
    return canonical, host, path

def validate_external_source_item(
    registry: Mapping[str, Mapping[str, object]],
    item: Mapping[str, object],
    *,
    now_utc: str,
) -> dict[str, object]:
    """Validate one retrieved source item and return compact immutable provenance."""
    source_id = item.get("source_id")
    if not isinstance(source_id, str) or source_id not in registry:
        raise ValueError("SDE_EXTERNAL_SOURCE_NOT_ALLOWLISTED")
    source = registry[source_id]
    if not isinstance(source, Mapping) or source.get("enabled") is not True:
        raise ValueError("SDE_EXTERNAL_SOURCE_DISABLED")
    required = ("canonical_domain", "allowed_hosts", "allowed_path_prefixes",
                "source_class", "trust_tier", "retrieval_method", "max_response_bytes",
                "freshness_days", "allowed_license_statuses", "license_evidence_uri",
                "attribution", "approved_at_utc", "approval_ref")
    if any(source.get(key) in (None, "", []) for key in required):
        raise ValueError("SDE_EXTERNAL_SOURCE_REGISTRY_INCOMPLETE")
    canonical_domain = _host(str(source["canonical_domain"]))
    allowed_hosts = source["allowed_hosts"]
    if not isinstance(allowed_hosts, Sequence) or isinstance(allowed_hosts, (str, bytes)) or not allowed_hosts:
        raise ValueError("SDE_EXTERNAL_SOURCE_HOST_SCOPE_INVALID")
    hosts = {_host(str(host)) for host in allowed_hosts}
    if canonical_domain not in hosts:
        raise ValueError("SDE_EXTERNAL_SOURCE_HOST_SCOPE_INVALID")
    prefixes = source["allowed_path_prefixes"]
    if not isinstance(prefixes, Sequence) or isinstance(prefixes, (str, bytes)) or not prefixes:
        raise ValueError("SDE_EXTERNAL_SOURCE_PATH_SCOPE_INVALID")
    if not isinstance(source["source_class"], str) or source["source_class"] not in ALLOWED_SOURCE_CLASSES:
        raise ValueError("SDE_EXTERNAL_SOURCE_CLASS_INVALID")
    if not isinstance(source["trust_tier"], str) or source["trust_tier"] not in {"A", "B", "C"}:
        raise ValueError("SDE_EXTERNAL_SOURCE_TRUST_TIER_INVALID")
    if not isinstance(source["retrieval_method"], str) or source["retrieval_method"] not in {"MANUAL_FETCH", "APPROVED_CONNECTOR"}:
        raise ValueError("SDE_EXTERNAL_SOURCE_RETRIEVAL_METHOD_INVALID")
    allowed_licenses = source["allowed_license_statuses"]
    if (not isinstance(allowed_licenses, Sequence) or isinstance(allowed_licenses, (str, bytes))
            or not allowed_licenses or any(not isinstance(code, str) or code not in ALLOWED_LICENSES for code in allowed_licenses)):
        raise ValueError("SDE_EXTERNAL_SOURCE_LICENSE_NOT_APPROVED")
    if not isinstance(source["license_evidence_uri"], str) or not source["license_evidence_uri"].startswith("https://"):
        raise ValueError("SDE_EXTERNAL_SOURCE_LICENSE_EVIDENCE_INVALID")
    if not isinstance(source["attribution"], str) or not source["attribution"].strip():
        raise ValueError("SDE_EXTERNAL_SOURCE_ATTRIBUTION_MISSING")
    approved_at = _utc(source["approved_at_utc"], "SDE_EXTERNAL_SOURCE_APPROVAL_TIME_INVALID")
    if approved_at > _utc(now_utc, "SDE_EXTERNAL_SOURCE_NOW_INVALID"):
        raise ValueError("SDE_EXTERNAL_SOURCE_APPROVAL_TIME_IN_FUTURE")
    if not isinstance(source["approval_ref"], str) or not source["approval_ref"].strip():
        raise ValueError("SDE_EXTERNAL_SOURCE_APPROVAL_REF_MISSING")
    cap = source["max_response_bytes"]
    freshness_days = source["freshness_days"]
    if isinstance(cap, bool) or not isinstance(cap, int) or not 1 <= cap <= MAX_GLOBAL_RESPONSE_BYTES:
        raise ValueError("SDE_EXTERNAL_SOURCE_RESPONSE_CAP_INVALID")
    if isinstance(freshness_days, bool) or not isinstance(freshness_days, int) or not 1 <= freshness_days <= 365:
        raise ValueError("SDE_EXTERNAL_SOURCE_FRESHNESS_POLICY_INVALID")

    requested_url = item.get("url")
    final_url = item.get("final_url", requested_url)
    canonical_url, host, path = canonicalize_source_url(final_url)
    if host not in hosts:
        raise ValueError("SDE_EXTERNAL_SOURCE_REDIRECT_OUT_OF_SCOPE")
    requested_canonical, requested_host, requested_path = canonicalize_source_url(requested_url)
    if requested_host not in hosts:
        raise ValueError("SDE_EXTERNAL_SOURCE_URL_OUT_OF_SCOPE")
    def path_allowed(candidate: str) -> bool:
        return any(
            candidate == prefix or (str(prefix).endswith("/") and candidate.startswith(str(prefix)))
            or (not str(prefix).endswith("/") and candidate.startswith(str(prefix) + "/"))
            for prefix in prefixes if isinstance(prefix, str) and prefix.startswith("/")
        )
    if not path_allowed(path) or not path_allowed(requested_path):
        raise ValueError("SDE_EXTERNAL_SOURCE_PATH_OUT_OF_SCOPE")

    license_status = item.get("license_status")
    if not isinstance(license_status, str) or license_status not in ALLOWED_LICENSES or license_status not in allowed_licenses:
        raise ValueError("SDE_EXTERNAL_SOURCE_LICENSE_NOT_APPROVED")
    item_license_evidence_uri = item.get("license_evidence_uri")
    if not isinstance(item_license_evidence_uri, str):
        raise ValueError("SDE_EXTERNAL_SOURCE_LICENSE_EVIDENCE_INVALID")
    _, license_host, license_path = canonicalize_source_url(item_license_evidence_uri)
    if license_host not in hosts or not path_allowed(license_path):
        raise ValueError("SDE_EXTERNAL_SOURCE_LICENSE_EVIDENCE_OUT_OF_SCOPE")
    content_type = item.get("content_type")
    if not isinstance(content_type, str) or content_type not in ALLOWED_CONTENT_TYPES:
        raise ValueError("SDE_EXTERNAL_SOURCE_CONTENT_TYPE_UNSUPPORTED")
    raw_content = item.get("raw_content")
    if isinstance(raw_content, str):
        raw_bytes = raw_content.encode("utf-8")
    elif isinstance(raw_content, bytes):
        raw_bytes = raw_content
    else:
        raise ValueError("SDE_EXTERNAL_SOURCE_RAW_CONTENT_MISSING")
    response_bytes = item.get("response_bytes", len(raw_bytes))
    if isinstance(response_bytes, bool) or not isinstance(response_bytes, int) or response_bytes != len(raw_bytes):
        raise ValueError("SDE_EXTERNAL_SOURCE_RESPONSE_SIZE_MISMATCH")
    if response_bytes > min(cap, MAX_GLOBAL_RESPONSE_BYTES):
        raise ValueError("SDE_EXTERNAL_SOURCE_RESPONSE_TOO_LARGE")
    extracted_text = item.get("extracted_text")
    if not isinstance(extracted_text, str) or not extracted_text.strip():
        raise ValueError("SDE_EXTERNAL_SOURCE_EXTRACTED_TEXT_MISSING")
    normalized = " ".join(unicodedata.normalize("NFKC", extracted_text).split())
    if len(normalized.encode("utf-8")) > MAX_GLOBAL_RESPONSE_BYTES:
        raise ValueError("SDE_EXTERNAL_SOURCE_EXTRACTED_TEXT_TOO_LARGE")
    extractor_id, extractor_version = item.get("extractor_id"), item.get("extractor_version")
    if not isinstance(extractor_id, str) or not extractor_id.strip() or not isinstance(extractor_version, str) or not extractor_version.strip():
        raise ValueError("SDE_EXTERNAL_SOURCE_EXTRACTOR_IDENTITY_MISSING")
    fetched_at = _utc(item.get("fetched_at_utc"), "SDE_EXTERNAL_SOURCE_FETCH_TIME_INVALID")
    now = _utc(now_utc, "SDE_EXTERNAL_SOURCE_NOW_INVALID")
    published_value = item.get("published_at_utc")
    freshness_anchor = _utc(published_value, "SDE_EXTERNAL_SOURCE_PUBLICATION_TIME_INVALID") if published_value else fetched_at
    age_seconds = (now - freshness_anchor).total_seconds()
    if age_seconds < 0 or age_seconds > freshness_days * 86400:
        raise ValueError("SDE_EXTERNAL_SOURCE_STALE")
    title = item.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 512:
        raise ValueError("SDE_EXTERNAL_SOURCE_TITLE_INVALID")

    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    text_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    registry_hash = canonical_sha256(dict(source))
    url_hash = hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()
    source_hashes = {
        "external_source_raw": raw_hash,
        "external_source_text": text_hash,
        "external_source_registry": registry_hash,
        "external_source_url": url_hash,
    }
    provenance = {
        "schema": SCHEMA,
        "source_id": source_id,
        "source_registry_sha256": registry_hash,
        "canonical_domain": canonical_domain,
        "canonical_url": canonical_url,
        "requested_url_sha256": hashlib.sha256(requested_canonical.encode("utf-8")).hexdigest(),
        "title": title.strip(),
        "published_at_utc": published_value,
        "fetched_at_utc": fetched_at.isoformat().replace("+00:00", "Z"),
        "content_type": content_type,
        "response_bytes": response_bytes,
        "raw_content_sha256": raw_hash,
        "normalized_text_sha256": text_hash,
        "extractor_id": extractor_id,
        "extractor_version": extractor_version,
        "license_status": license_status,
        "license_evidence_uri": item_license_evidence_uri,
        "license_policy_evidence_uri": source["license_evidence_uri"],
        "attribution": source["attribution"],
        "trust_tier": source["trust_tier"],
        "source_hashes": source_hashes,
        "deduplication_keys": {
            "canonical_url_sha256": url_hash,
            "raw_content_sha256": raw_hash,
            "normalized_text_sha256": text_hash,
        },
    }
    return {"source_provenance": provenance, "source_hashes": source_hashes,
            "normalized_text": normalized}


def ingest_external_discovery_batch(
    queue: HashChainQueue,
    discoveries: Sequence[Mapping[str, object]],
    *,
    registry: Mapping[str, Mapping[str, object]],
    multiple_testing_family: str,
    now_utc: str,
) -> list[dict[str, object]]:
    """Validate every source and hypothesis before appending any queue event."""
    if not isinstance(multiple_testing_family, str) or not multiple_testing_family.strip():
        raise ValueError("SDE_EXTERNAL_MULTIPLE_TESTING_FAMILY_MISSING")
    frozen = []
    for item in discoveries:
        validated = validate_external_source_item(registry, item, now_utc=now_utc)
        hypothesis_id, definition = item.get("hypothesis_id"), item.get("definition")
        adapter_id = item.get("adapter_id")
        if (not isinstance(hypothesis_id, str) or not hypothesis_id.strip()
                or not isinstance(definition, Mapping) or not isinstance(adapter_id, str)):
            raise ValueError("SDE_EXTERNAL_HYPOTHESIS_INCOMPLETE")
        frozen.append(freeze_intake({
            "hypothesis_id": hypothesis_id,
            "hypothesis_version": str(item.get("hypothesis_version", "1")),
            "intake_source": "AUTO_EXTERNAL",
            "source_system": "SDE_TRUSTED_EXTERNAL_SOURCE_REGISTRY",
            "adapter_id": adapter_id,
            "definition": definition,
            "source_hashes": validated["source_hashes"],
            "source_provenance": validated["source_provenance"],
            "multiple_testing_family": multiple_testing_family,
        }, _source_validation_token=_SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN))
    # No queue writes occur until all source and hypothesis records are frozen.
    return [enqueue_hypothesis(queue, hypothesis) for hypothesis in frozen]
