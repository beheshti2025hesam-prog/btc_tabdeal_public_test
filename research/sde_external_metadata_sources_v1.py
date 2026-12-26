"""Metadata-only adapters for explicitly approved scholarly indexes.

This module accepts bounded API response objects supplied by a caller. It
performs no network I/O, never reads abstracts/full text, and emits only
compact CC0 bibliographic metadata with source/license provenance.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlsplit

from research.sde_strategy_research_cycle_v1 import (
    _SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN,
    canonical_sha256,
    freeze_intake,
)

SCHEMA = "hes_sde_external_metadata_provenance_v1"
MAX_ITEMS_PER_BATCH = 25
MAX_RESPONSE_BYTES = 256 * 1024
MAX_TITLE_CHARS = 512
MAX_AUTHORS = 12

# Explicit owner approval applies only to CC0 bibliographic metadata endpoints.
# No abstracts, snippets, PDFs, full text, attachments or arbitrary URLs.
SOURCE_REGISTRY = {
    "openalex_metadata_v1": {
        "provider": "OpenAlex",
        "api_host": "api.openalex.org",
        "api_path_prefix": "/works",
        "license_status": "CC0",
        "license_evidence_uri": "https://help.openalex.org/access/pricing/",
        "terms_evidence_uri": "https://help.openalex.org/api/",
        "metadata_only": True,
        "max_response_bytes": MAX_RESPONSE_BYTES,
        "max_items_per_batch": MAX_ITEMS_PER_BATCH,
        "requests_per_second": 1,
        "max_concurrency": 1,
        "allowed_query_keys": ["filter", "select", "per-page", "cursor", "mailto"],
        "required_select": "id,doi,title,publication_date,authorships",
        "enabled": True,
    },
    "crossref_metadata_v1": {
        "provider": "Crossref",
        "api_host": "api.crossref.org",
        "api_path_prefix": "/works",
        "license_status": "CC0",
        "license_evidence_uri": "https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-metadata-license-information/",
        "terms_evidence_uri": "https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/",
        "metadata_only": True,
        "max_response_bytes": MAX_RESPONSE_BYTES,
        "max_items_per_batch": MAX_ITEMS_PER_BATCH,
        "requests_per_second": 1,
        "max_concurrency": 1,
        "allowed_query_keys": ["rows", "offset", "select", "mailto"],
        "required_select": "DOI,title,author,published-print,published-online,published,container-title",
        "enabled": True,
    },
}


def validate_metadata_request_url(source_id: str, url: str) -> str:
    """Allow only exact HTTPS provider hosts and /works endpoints; no arbitrary URLs."""
    source = SOURCE_REGISTRY.get(source_id)
    if source is None or source.get("enabled") is not True:
        raise ValueError("SDE_METADATA_SOURCE_NOT_ALLOWLISTED")
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("SDE_METADATA_REQUEST_URL_INVALID")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("SDE_METADATA_REQUEST_URL_INVALID") from exc
    if (parts.scheme.lower() != "https" or parts.hostname != source["api_host"]
            or parts.username is not None or parts.password is not None
            or port not in (None, 443) or parts.fragment):
        raise ValueError("SDE_METADATA_REQUEST_SCOPE_INVALID")
    path = parts.path.rstrip("/")
    prefix = str(source["api_path_prefix"])
    if path != prefix and not path.startswith(prefix + "/"):
        raise ValueError("SDE_METADATA_REQUEST_PATH_INVALID")
    allowed = set(source["allowed_query_keys"])
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if any(key.lower() not in allowed for key, _ in pairs):
        raise ValueError("SDE_METADATA_REQUEST_QUERY_INVALID")
    if len({key.lower() for key, _ in pairs}) != len(pairs):
        raise ValueError("SDE_METADATA_REQUEST_QUERY_DUPLICATE")
    query = {key.lower(): value for key, value in pairs}
    if query.get("select") != source["required_select"]:
        raise ValueError("SDE_METADATA_REQUEST_SELECT_NOT_ALLOWLISTED")
    if any(len(value) > 512 for _, value in pairs):
        raise ValueError("SDE_METADATA_REQUEST_QUERY_VALUE_TOO_LONG")
    return url


def _contains_forbidden_content(value: object) -> bool:
    forbidden = {"abstract", "abstract_inverted_index", "fulltext", "full_text",
                 "content", "raw_content", "pdf", "pdf_url", "snippet", "description"}
    if isinstance(value, Mapping):
        return bool(forbidden.intersection(str(k).lower() for k in value)) or any(
            _contains_forbidden_content(v) for v in value.values())
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return any(_contains_forbidden_content(v) for v in value)
    return False


def _utc(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("SDE_METADATA_RETRIEVED_AT_INVALID")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("SDE_METADATA_RETRIEVED_AT_INVALID") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("SDE_METADATA_RETRIEVED_AT_INVALID")
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _text(value: object, code: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(code)
    normalized = " ".join(value.split())
    if not normalized or len(normalized) > limit:
        raise ValueError(code)
    return normalized


def _authors_openalex(authorships: object) -> list[str]:
    if not isinstance(authorships, Sequence) or isinstance(authorships, (str, bytes)):
        return []
    result = []
    for row in authorships[:MAX_AUTHORS]:
        if isinstance(row, Mapping):
            author = row.get("author")
            if isinstance(author, Mapping) and isinstance(author.get("display_name"), str):
                result.append(" ".join(author["display_name"].split())[:160])
    return result


def _authors_crossref(authors: object) -> list[str]:
    if not isinstance(authors, Sequence) or isinstance(authors, (str, bytes)):
        return []
    result = []
    for row in authors[:MAX_AUTHORS]:
        if isinstance(row, Mapping):
            name = " ".join(str(x) for x in (row.get("given"), row.get("family")) if isinstance(x, str) and x)
            if name:
                result.append(name[:160])
    return result


def _publication_date_openalex(row: Mapping[str, object]) -> str | None:
    value = row.get("publication_date")
    return value if isinstance(value, str) and re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value) else None


def _publication_date_crossref(row: Mapping[str, object]) -> str | None:
    for key in ("published-print", "published-online", "published"):
        value = row.get(key)
        date_parts = value.get("date-parts") if isinstance(value, Mapping) else None
        if isinstance(date_parts, Sequence) and date_parts and isinstance(date_parts[0], Sequence):
            parts = date_parts[0]
            if parts and all(isinstance(x, int) and not isinstance(x, bool) for x in parts[:3]):
                return "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate(parts[:3]))
    return None


def normalize_metadata_batch(
    source_id: str,
    records: Sequence[Mapping[str, object]],
    *,
    retrieved_at_utc: str,
    response_body: bytes,
    response_bytes: int,
    response_sha256: str,
) -> list[dict[str, object]]:
    """Normalize provider records to bounded CC0 metadata; no content fields accepted."""
    source = SOURCE_REGISTRY.get(source_id)
    if source is None or source.get("enabled") is not True:
        raise ValueError("SDE_METADATA_SOURCE_NOT_ALLOWLISTED")
    if not source.get("metadata_only") or source.get("license_status") != "CC0":
        raise ValueError("SDE_METADATA_SOURCE_POLICY_INVALID")
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)) or not records:
        raise ValueError("SDE_METADATA_BATCH_EMPTY")
    if len(records) > int(source["max_items_per_batch"]):
        raise ValueError("SDE_METADATA_BATCH_LIMIT_EXCEEDED")
    if isinstance(response_bytes, bool) or not isinstance(response_bytes, int) or not 1 <= response_bytes <= int(source["max_response_bytes"]):
        raise ValueError("SDE_METADATA_RESPONSE_SIZE_INVALID")
    if not isinstance(response_body, bytes) or not response_body:
        raise ValueError("SDE_METADATA_RESPONSE_BODY_INVALID")
    if len(response_body) != response_bytes or response_bytes > int(source["max_response_bytes"]):
        raise ValueError("SDE_METADATA_RESPONSE_SIZE_MISMATCH")
    actual_response_hash = hashlib.sha256(response_body).hexdigest()
    if not isinstance(response_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", response_sha256):
        raise ValueError("SDE_METADATA_RESPONSE_HASH_INVALID")
    if actual_response_hash != response_sha256:
        raise ValueError("SDE_METADATA_RESPONSE_HASH_MISMATCH")
    retrieved = _utc(retrieved_at_utc)
    output = []
    seen = set()
    for raw in records:
        if not isinstance(raw, Mapping):
            raise ValueError("SDE_METADATA_RECORD_INVALID")
        # Reject content-bearing fields recursively, including nested payloads.
        if _contains_forbidden_content(raw):
            raise ValueError("SDE_METADATA_CONTENT_FIELD_FORBIDDEN")
        if source_id == "openalex_metadata_v1":
            provider_id = _text(raw.get("id"), "SDE_METADATA_ID_INVALID", 512)
            title = _text(raw.get("title"), "SDE_METADATA_TITLE_INVALID", MAX_TITLE_CHARS)
            doi = raw.get("doi")
            authors = _authors_openalex(raw.get("authorships"))
            publication_date = _publication_date_openalex(raw)
            source_name = None
        else:
            provider_id = _text(raw.get("DOI"), "SDE_METADATA_ID_INVALID", 512)
            title_values = raw.get("title")
            title = _text(title_values[0] if isinstance(title_values, Sequence) and not isinstance(title_values, (str, bytes)) and title_values else None,
                          "SDE_METADATA_TITLE_INVALID", MAX_TITLE_CHARS)
            doi = raw.get("DOI")
            authors = _authors_crossref(raw.get("author"))
            publication_date = _publication_date_crossref(raw)
            container = raw.get("container-title")
            source_name = container[0] if isinstance(container, Sequence) and not isinstance(container, (str, bytes)) and container else None
        canonical_id = str(doi or provider_id).strip().lower()
        if canonical_id in seen:
            continue
        seen.add(canonical_id)
        if doi is not None and not isinstance(doi, str):
            raise ValueError("SDE_METADATA_DOI_INVALID")
        doi_value = _canonical_doi(doi)
        metadata = {
            "provider": source["provider"],
            "provider_record_id": provider_id,
            "doi": doi_value,
            "title": title,
            "authors": authors,
            "publication_date": publication_date,
            "venue": " ".join(source_name.split())[:256] if isinstance(source_name, str) else None,
            "metadata_license": "CC0",
        }
        metadata_hash = canonical_sha256(metadata)
        output.append({
            "schema": SCHEMA,
            "source_id": source_id,
            "metadata": metadata,
            "metadata_sha256": metadata_hash,
            "response_sha256": response_sha256,
            "response_bytes": response_bytes,
            "retrieved_at_utc": retrieved,
            "license_status": "CC0",
            "license_evidence_uri": source["license_evidence_uri"],
            "terms_evidence_uri": source["terms_evidence_uri"],
            "metadata_only": True,
            "full_text_ingested": False,
        })
    return output


def _canonical_doi(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("SDE_METADATA_DOI_INVALID")
    value = value.strip()
    if value.lower().startswith(("https://doi.org/", "http://doi.org/")):
        value = value.split("/", 3)[-1]
    value = value.lower()
    if not re.fullmatch(r"10\.\d{4,9}/[^\s]+", value):
        raise ValueError("SDE_METADATA_DOI_INVALID")
    return value


def _validate_normalized_metadata(normalized: Mapping[str, object]) -> tuple[dict[str, object], dict[str, str]]:
    if normalized.get("schema") != SCHEMA or normalized.get("metadata_only") is not True:
        raise ValueError("SDE_METADATA_PROVENANCE_REQUIRED")
    if normalized.get("full_text_ingested") is not False or normalized.get("license_status") != "CC0":
        raise ValueError("SDE_METADATA_LICENSE_OR_SCOPE_INVALID")
    source_id = normalized.get("source_id")
    source = SOURCE_REGISTRY.get(source_id) if isinstance(source_id, str) else None
    if source is None or source.get("enabled") is not True:
        raise ValueError("SDE_METADATA_SOURCE_NOT_ALLOWLISTED")
    if normalized.get("license_evidence_uri") != source["license_evidence_uri"] or normalized.get("terms_evidence_uri") != source["terms_evidence_uri"]:
        raise ValueError("SDE_METADATA_LICENSE_EVIDENCE_INVALID")
    metadata = normalized.get("metadata")
    if not isinstance(metadata, Mapping):
        raise ValueError("SDE_METADATA_BODY_INVALID")
    expected_keys = {"provider", "provider_record_id", "doi", "title", "authors", "publication_date", "venue", "metadata_license"}
    if set(metadata) != expected_keys or metadata.get("provider") != source["provider"] or metadata.get("metadata_license") != "CC0":
        raise ValueError("SDE_METADATA_BODY_INVALID")
    if _canonical_doi(metadata.get("doi")) != metadata.get("doi"):
        raise ValueError("SDE_METADATA_DOI_INVALID")
    metadata_hash = canonical_sha256(dict(metadata))
    if normalized.get("metadata_sha256") != metadata_hash:
        raise ValueError("SDE_METADATA_HASH_MISMATCH")
    response_hash = normalized.get("response_sha256")
    response_bytes = normalized.get("response_bytes")
    if not isinstance(response_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", response_hash):
        raise ValueError("SDE_METADATA_RESPONSE_HASH_INVALID")
    if isinstance(response_bytes, bool) or not isinstance(response_bytes, int) or not 1 <= response_bytes <= int(source["max_response_bytes"]):
        raise ValueError("SDE_METADATA_RESPONSE_SIZE_INVALID")
    retrieved = _utc(normalized.get("retrieved_at_utc"))
    return dict(metadata), {
        "external_metadata": metadata_hash,
        "external_api_response": response_hash,
    }


def freeze_metadata_hypothesis(
    normalized: Mapping[str, object],
    *,
    hypothesis_id: str,
    adapter_id: str,
    definition: Mapping[str, object],
    multiple_testing_family: str,
) -> dict[str, object]:
    """Freeze a hypothesis with CC0 metadata hashes; metadata remains evidence, not authority."""
    metadata, hashes = _validate_normalized_metadata(normalized)
    metadata_hash = hashes["external_metadata"]
    response_hash = hashes["external_api_response"]
    provenance = {
        "schema": SCHEMA,
        "source_id": normalized.get("source_id"),
        "provider": metadata.get("provider"),
        "metadata_sha256": metadata_hash,
        "response_sha256": response_hash,
        "license_status": "CC0",
        "license_evidence_uri": normalized.get("license_evidence_uri"),
        "terms_evidence_uri": normalized.get("terms_evidence_uri"),
        "metadata_only": True,
        "full_text_ingested": False,
        "retrieved_at_utc": normalized.get("retrieved_at_utc"),
    }
    provenance["source_hashes"] = hashes
    provenance["metadata"] = dict(normalized["metadata"])
    return freeze_intake({
        "hypothesis_id": hypothesis_id,
        "intake_source": "AUTO_EXTERNAL",
        "source_system": "SDE_APPROVED_METADATA_INDEX",
        "adapter_id": adapter_id,
        "definition": dict(definition),
        "source_hashes": hashes,
        "source_provenance": provenance,
        "multiple_testing_family": multiple_testing_family,
    }, _source_validation_token=_SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN)
