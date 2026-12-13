"""Laboratory-only fail-closed guard for exchange sequence-like fields.

This wrapper reuses the canonical SequenceSemanticsRegistryV1 and
SequenceIntegrityV2. It does not collect data, mutate a market book, start a
service, make trading decisions, or authorize execution.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping

from .sequence_semantics_v1 import (
    DEFAULT_REGISTRY_SHA256,
    SequenceCapabilitiesV1,
    SequenceIntegrityV2,
    SequenceSemanticsRegistryV1,
)


@dataclass(frozen=True)
class GuardResultV1:
    status: str
    action: str
    reason: str
    record_id: str
    raw_payload_sha256: str | None
    registry_revision: int | None
    registry_sha256: str | None
    record_status: str | None
    source_content_sha256: str | None
    independent_review_revision: str | None
    contract_key: tuple[tuple[str, str], ...] | None
    normalized_scope: tuple[tuple[str, str], ...]
    session_provenance: tuple[tuple[str, str], ...]
    raw_payload: bytes | None = None
    sequence_value_used: bool = False
    execution_allowed: bool = False


class SequenceGuardError(ValueError):
    """Invalid guard configuration or scope."""


class SequenceSemanticsGuardV1:
    """Apply only exact-scope registry permissions; otherwise preserve + block.

    Unknown/unpinned semantics are never parsed as sequence values. Different
    payloads that happen to repeat an opaque value are retained as independent
    observations, not converted into identity conflicts or gaps.
    """

    def __init__(
        self,
        registry: Any,
        *,
        record_id: str,
        expected_key: Mapping[str, str],
        scope_context: Mapping[str, str],
        max_records: int = 100_000,
        max_payload_bytes: int = 1_048_576,
    ) -> None:
        if type(max_records) is not int or max_records <= 0:
            raise SequenceGuardError("GUARD_MAX_RECORDS_INVALID")
        if type(max_payload_bytes) is not int or max_payload_bytes <= 0:
            raise SequenceGuardError("GUARD_MAX_PAYLOAD_BYTES_INVALID")
        if type(registry) is not SequenceSemanticsRegistryV1:
            raise SequenceGuardError("GUARD_CANONICAL_REGISTRY_REQUIRED")
        if registry.registry_sha256 != DEFAULT_REGISTRY_SHA256:
            raise SequenceGuardError("GUARD_REGISTRY_HASH_NOT_PINNED")
        self.registry = registry
        self.record_id = record_id
        self.expected_key = dict(expected_key)
        self.max_records = max_records
        self.max_payload_bytes = max_payload_bytes
        try:
            record = registry.inspect(record_id)
        except Exception as exc:
            raise SequenceGuardError("GUARD_REGISTRY_RECORD_UNAVAILABLE") from exc
        if record.get("key") != self.expected_key:
            raise SequenceGuardError("GUARD_REGISTRY_SCOPE_MISMATCH")
        scope_fields = record.get("scope")
        if not isinstance(scope_fields, list) or not scope_fields:
            raise SequenceGuardError("GUARD_REGISTRY_SCOPE_INVALID")
        self._scope_fields = tuple(scope_fields)
        self._scope = self._validate_scope(scope_context)
        # Bind every overlapping transport-scope field to the exact registry
        # key. A caller cannot pair a Tabdeal contract with a different venue,
        # product, endpoint, or channel context.
        for field_name, expected_value in self.expected_key.items():
            if field_name in dict(self._scope) and dict(self._scope)[field_name] != expected_value:
                raise SequenceGuardError(f"GUARD_CONTRACT_SCOPE_CONTEXT_MISMATCH:{field_name}")
        self._record = record
        self._seen_payload_hashes: set[str] = set()
        self._count = 0
        self._engine = None
        self._capabilities = None

        # Positive permissions are obtained only through the canonical
        # registry's resolver, which enforces status, pinned source hash,
        # independent review, exact key and freshness. No local flag can
        # manufacture a verified capability.
        if record.get("status") == "VERIFIED":
            try:
                self._capabilities = registry.resolve(
                    record_id, expected_key=self.expected_key
                )
            except Exception:
                self._capabilities = None
            if (type(self._capabilities) is SequenceCapabilitiesV1
                    and self._capabilities.verified
                    and self._capabilities.semantic_class == "ORDERED_EVENT_SEQUENCE"
                    and self._capabilities.supports_scalar_sequence_integrity):
                self._engine = SequenceIntegrityV2(self._capabilities, max_records=max_records)
            else:
                self._capabilities = None

    def _validate_scope(self, values: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
        if not isinstance(values, Mapping):
            raise SequenceGuardError("GUARD_SCOPE_CONTEXT_INVALID")
        normalized: list[tuple[str, str]] = []
        for field in self._scope_fields:
            value = values.get(field)
            if not isinstance(value, str) or not value.strip():
                raise SequenceGuardError(f"GUARD_SCOPE_FIELD_REQUIRED:{field}")
            normalized.append((field, value.strip()))
        return tuple(normalized)

    def _result(self, status: str, reason: str, digest: str | None,
                *, sequence_value_used: bool = False,
                raw_payload: bytes | None = None) -> GuardResultV1:
        evidence = self._record.get("source_evidence", {})
        source_hash = evidence.get("source_content_sha256")
        if not isinstance(source_hash, str) or len(source_hash) != 64:
            source_hash = None
        review_revision = self._record.get("independent_review_revision")
        if not isinstance(review_revision, str) or not review_revision.strip():
            review_revision = None
        session_fields = {"connection_id", "session_id", "depth_stream_session", "connection_session"}
        return GuardResultV1(
            status=status,
            action="NO_TRADE_ONLY",
            reason=reason,
            record_id=self.record_id,
            raw_payload_sha256=digest,
            registry_revision=getattr(self.registry, "registry_version", None),
            registry_sha256=getattr(self.registry, "registry_sha256", None),
            record_status=self._record.get("status"),
            source_content_sha256=source_hash,
            independent_review_revision=review_revision,
            contract_key=tuple(sorted(self.expected_key.items())),
            normalized_scope=self._scope,
            session_provenance=tuple((key, value) for key, value in self._scope if key in session_fields),
            raw_payload=raw_payload,
            sequence_value_used=sequence_value_used,
            execution_allowed=False,
        )

    def observe(self, raw_payload: bytes) -> GuardResultV1:
        if not isinstance(raw_payload, bytes) or not raw_payload:
            return self._result("BLOCKED", "RAW_PAYLOAD_BYTES_REQUIRED", None)
        digest = hashlib.sha256(raw_payload).hexdigest()
        if len(raw_payload) > self.max_payload_bytes:
            return self._result("BLOCKED", "GUARD_PAYLOAD_SIZE_EXCEEDED", digest)
        if self._count >= self.max_records:
            return self._result("BLOCKED", "GUARD_STATE_BOUND_EXCEEDED", digest, raw_payload=raw_payload)

        # A raw registry flag is not an authorization. The canonical resolver
        # must have issued a fresh, evidence-backed capability object first.
        exact_replay_only = bool(
            self._capabilities is not None
            and self._capabilities.verified
            and self._capabilities.exact_payload_replay_only
        )
        if exact_replay_only and digest in self._seen_payload_hashes:
            return self._result("EXACT_REPLAY", "EXACT_RAW_PAYLOAD_REPLAY", digest, raw_payload=raw_payload)

        if self._engine is None:
            # Critical invariant: do not decode JSON or read the sequence field
            # while the registry is unknown, unpinned, stale, or unsupported.
            self._count += 1
            if exact_replay_only:
                self._seen_payload_hashes.add(digest)
                return self._result("OPAQUE_RETAINED", "SEQUENCE_SEMANTICS_NOT_AUTHORIZED", digest, raw_payload=raw_payload)
            return self._result("OPAQUE_RETAINED", "SEQUENCE_SEMANTICS_NOT_VERIFIED", digest, raw_payload=raw_payload)

        try:
            event = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._result("BLOCKED", "SEQUENCE_EVENT_JSON_INVALID", digest, raw_payload=raw_payload)
        if not isinstance(event, dict):
            return self._result("BLOCKED", "SEQUENCE_EVENT_ROOT_INVALID", digest, raw_payload=raw_payload)
        for field, value in self._scope:
            observed = event.get(field)
            if observed is not None and str(observed).strip() != value:
                return self._result("BLOCKED", f"SEQUENCE_SCOPE_PAYLOAD_MISMATCH:{field}", digest, raw_payload=raw_payload)
            event[field] = value
        event["sequence_contract_key"] = self.expected_key
        event["raw_payload_sha256"] = digest
        result = self._engine.observe(event)
        self._count += 1
        if result.status == "ACCEPTED":
            if exact_replay_only:
                self._seen_payload_hashes.add(digest)
            return self._result("ACCEPTED", "VERIFIED_SCALAR_SEQUENCE", digest,
                                sequence_value_used=True, raw_payload=raw_payload)
        return self._result(result.status, result.reason or "SEQUENCE_GUARD_BLOCKED", digest,
                            sequence_value_used=result.sequence is not None, raw_payload=raw_payload)

    def reset_for_reconnect(self, *, new_scope_context: Mapping[str, str]) -> None:
        """Start a new session epoch; all prior IDs/hashes become incomparable."""
        new_scope = self._validate_scope(new_scope_context)
        old = dict(self._scope)
        new = dict(new_scope)
        mutable_epoch_fields = {"connection_id", "session_id", "depth_stream_session", "connection_session"}
        changed = {key for key in old if old[key] != new[key]}
        if not changed or not changed.issubset(mutable_epoch_fields):
            raise SequenceGuardError("GUARD_RECONNECT_SCOPE_NOT_NEW_EPOCH")
        for key in old:
            if key not in mutable_epoch_fields and old[key] != new[key]:
                raise SequenceGuardError("GUARD_RECONNECT_STATIC_SCOPE_CHANGED")
        self._scope = new_scope
        self._seen_payload_hashes.clear()
        self._count = 0
        if self._engine is not None:
            self._engine.reset_for_reconnect()
