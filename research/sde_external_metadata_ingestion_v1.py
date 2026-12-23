"""Bounded live retrieval and Journal intake for approved SDE metadata providers.

Only OpenAlex/Crossref CC0 bibliographic projections are fetched. Redirects,
arbitrary hosts, oversized bodies, non-JSON envelopes and content-bearing
records fail closed. Every accepted record is frozen and idempotently appended
to the existing SDE HashChainQueue; no parallel journal is created.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from research.sde_strategy_research_cycle_v1 import HashChainQueue, enqueue_hypothesis
from research.sde_external_metadata_sources_v1 import (
    MAX_RESPONSE_BYTES,
    SOURCE_REGISTRY,
    freeze_metadata_hypothesis,
    normalize_metadata_batch,
    validate_metadata_request_url,
)

_TIMEOUT_SECONDS = 12.0
_RATE_LOCKS = {key: threading.Lock() for key in SOURCE_REGISTRY}
_LAST_REQUEST_MONOTONIC: dict[str, float] = {}
_LAST_REQUEST_LOCK = threading.Lock()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _rate_limit(source_id: str) -> None:
    """Enforce the registry's 1 req/s floor; caller holds the per-source lock."""
    with _LAST_REQUEST_LOCK:
        previous = _LAST_REQUEST_MONOTONIC.get(source_id)
    if previous is not None:
        wait = 1.0 - (time.monotonic() - previous)
        if wait > 0:
            time.sleep(wait)
    with _LAST_REQUEST_LOCK:
        _LAST_REQUEST_MONOTONIC[source_id] = time.monotonic()


def _stdlib_get(url: str, timeout: float, max_bytes: int) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "HES-SDE-metadata-only/1.0",
        },
        method="GET",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        # HTTPError is also the expected result for a rejected redirect.
        return int(exc.code), b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("SDE_METADATA_TRANSPORT_FAILURE") from exc
    with response:
        status = int(getattr(response, "status", response.getcode()))
        length = response.headers.get("Content-Length")
        if length:
            try:
                if int(length) > max_bytes:
                    raise ValueError("SDE_METADATA_RESPONSE_TOO_LARGE")
            except ValueError as exc:
                if str(exc) == "SDE_METADATA_RESPONSE_TOO_LARGE":
                    raise
        body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError("SDE_METADATA_RESPONSE_TOO_LARGE")
    return status, body


def _provider_records(source_id: str, body: bytes) -> list[Mapping[str, Any]]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("SDE_METADATA_PROVIDER_JSON_INVALID") from exc
    if not isinstance(payload, dict):
        raise ValueError("SDE_METADATA_PROVIDER_ENVELOPE_INVALID")
    if source_id == "openalex_metadata_v1":
        records = payload.get("results")
    elif source_id == "crossref_metadata_v1":
        message = payload.get("message")
        records = message.get("items") if isinstance(message, dict) else None
    else:
        raise ValueError("SDE_METADATA_SOURCE_NOT_ALLOWLISTED")
    if not isinstance(records, list) or not records or len(records) > SOURCE_REGISTRY[source_id]["max_items_per_batch"]:
        raise ValueError("SDE_METADATA_PROVIDER_ENVELOPE_INVALID")
    if any(not isinstance(row, dict) for row in records):
        raise ValueError("SDE_METADATA_PROVIDER_RECORD_INVALID")
    return records


def fetch_metadata_batch(
    source_id: str,
    url: str,
    *,
    timeout_seconds: float = _TIMEOUT_SECONDS,
    transport: Callable[[str, float, int], tuple[int, bytes]] | None = None,
) -> list[dict[str, object]]:
    """Fetch one explicitly scoped provider page and return verified normalized metadata."""
    safe_url = validate_metadata_request_url(source_id, url)
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not 1 <= timeout_seconds <= 30:
        raise ValueError("SDE_METADATA_TIMEOUT_INVALID")
    getter = transport or _stdlib_get
    # Hold the provider lock through the request, not just the throttle check.
    # This enforces the registry's single in-flight request per provider.
    with _RATE_LOCKS[source_id]:
        _rate_limit(source_id)
        status, body = getter(safe_url, float(timeout_seconds), MAX_RESPONSE_BYTES)
    if status in (301, 302, 303, 307, 308):
        raise ValueError("SDE_METADATA_REDIRECT_FORBIDDEN")
    if status == 429 or status >= 500:
        raise RuntimeError("SDE_METADATA_PROVIDER_TEMPORARY_FAILURE")
    if status < 200 or status >= 300:
        raise RuntimeError("SDE_METADATA_PROVIDER_HTTP_ERROR")
    if not isinstance(body, bytes) or not body:
        raise ValueError("SDE_METADATA_RESPONSE_BODY_INVALID")
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("SDE_METADATA_RESPONSE_TOO_LARGE")
    records = _provider_records(source_id, body)
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    import hashlib
    return normalize_metadata_batch(
        source_id,
        records,
        retrieved_at_utc=retrieved_at,
        response_body=body,
        response_bytes=len(body),
        response_sha256=hashlib.sha256(body).hexdigest(),
    )


def ingest_external_metadata(
    queue: HashChainQueue,
    source_id: str,
    url: str,
    *,
    adapter_id: str,
    definition: Mapping[str, object],
    multiple_testing_family: str,
    timeout_seconds: float = _TIMEOUT_SECONDS,
    transport: Callable[[str, float, int], tuple[int, bytes]] | None = None,
) -> dict[str, Any]:
    """Fetch, freeze and idempotently journal each metadata record as research-only."""
    normalized_rows = fetch_metadata_batch(
        source_id, url, timeout_seconds=timeout_seconds, transport=transport
    )
    provider = str(SOURCE_REGISTRY[source_id]["provider"]).upper()
    journal_rows = []
    for normalized in normalized_rows:
        metadata_hash = str(normalized["metadata_sha256"])
        hypothesis = freeze_metadata_hypothesis(
            normalized,
            hypothesis_id=f"EXT-{provider}-{metadata_hash[:20]}",
            adapter_id=adapter_id,
            definition=definition,
            multiple_testing_family=multiple_testing_family,
        )
        # Retrieval timestamps legitimately change between fetches. Deduplicate
        # on stable provider-record identity plus exact response provenance instead
        # of the full hypothesis hash, which includes retrieved_at_utc.
        prior = next((
            row for row in queue.read()
            if row.get("event_type") == "HYPOTHESIS_ENQUEUED"
            and row.get("payload", {}).get("hypothesis_id") == hypothesis["hypothesis_id"]
            and row.get("payload", {}).get("hypothesis", {}).get("source_provenance", {}).get("metadata_sha256") == metadata_hash
            and row.get("payload", {}).get("hypothesis", {}).get("source_provenance", {}).get("response_sha256") == normalized["response_sha256"]
        ), None)
        journal_rows.append(prior if prior is not None else enqueue_hypothesis(queue, hypothesis))
    return {
        "schema": "hes_sde_external_metadata_ingestion_result_v1",
        "source_id": source_id,
        "records_fetched": len(normalized_rows),
        "journal_events": len(journal_rows),
        "journal_event_sha256": [row["event_sha256"] for row in journal_rows],
        "provenance_persisted": True,
        "research_only": True,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "training_eligible": False,
        "performance_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
