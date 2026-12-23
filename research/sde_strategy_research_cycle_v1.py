"""SDE Strategy Research & Evolution cycle: bounded, immutable, research-only.
Manual and automatic ideas share one intake/queue contract. This module freezes
hypotheses, creates bounded variants, journals lifecycle events and gates evidence.
"""
from __future__ import annotations
import fcntl, hashlib, itertools, json, math, os
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA = "hes_sde_strategy_research_cycle_v1"
QUEUE_EVENT_SCHEMA = "hes_sde_research_queue_event_v1"
ALLOWED_ADAPTERS = frozenset({"sde_wave02_v2", "blackbox_range_v2", "blackbox_indicator_v1"})
ALLOWED_SOURCES = frozenset({"MANUAL", "AUTO_EXTERNAL", "AUTO_MARKET", "BLACKBOX_FEEDBACK"})
FORBIDDEN_DEFINITION_KEYS = frozenset({"net_r", "gross_r", "outcome", "win_rate", "profit_factor", "label", "target_label"})
RESEARCH_AUTHORITY = {"research_only": True, "decision_authority": False, "mother_decision_authority": False,
 "confirmation_approved": False, "risk_approved": False, "risk_gate_bypass": False,
 "training_eligible": False, "performance_eligible": False, "paper_activation": False,
 "execution_enabled": False, "orders_placed": False}


# Disk safeguards: fail closed; never prune immutable research evidence automatically.
DEFAULT_QUEUE_MAX_BYTES = 64 * 1024 * 1024
DEFAULT_QUEUE_MAX_EVENTS = 100_000
DEFAULT_QUEUE_MAX_EVENT_BYTES = 256 * 1024
DEFAULT_QUEUE_MIN_FREE_BYTES = 512 * 1024 * 1024
DEFAULT_REPLAY_MIN_FREE_BYTES = 2 * 1024 * 1024 * 1024
DEFAULT_REPLAY_OUTPUT_MAX_BYTES = 1024 * 1024 * 1024
DEFAULT_REPLAY_MAX_EVENTS = 250_000


def _available_disk_bytes(path: Path) -> int:
    stats = os.statvfs(path)
    return stats.f_bavail * stats.f_frsize


def _tree_size_bytes(path: Path, *, max_files: int = 100_000) -> int:
    if path.is_symlink():
        raise ValueError("SDE_REPLAY_OUTPUT_SYMLINK_FOUND")
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat(follow_symlinks=False).st_size
    total = 0
    files_seen = 0
    def _scan_error(_error: OSError) -> None:
        raise ValueError("SDE_REPLAY_OUTPUT_SCAN_INCOMPLETE")
    for root, dirs, files in os.walk(path, followlinks=False, onerror=_scan_error):
        if any((Path(root) / name).is_symlink() for name in dirs + files):
            raise ValueError("SDE_REPLAY_OUTPUT_SYMLINK_FOUND")
        for name in files:
            files_seen += 1
            if files_seen > max_files:
                raise ValueError("SDE_REPLAY_OUTPUT_FILE_COUNT_LIMIT_EXCEEDED")
            item = Path(root) / name
            try:
                total += item.stat(follow_symlinks=False).st_size
            except OSError:
                raise ValueError("SDE_REPLAY_OUTPUT_SCAN_INCOMPLETE") from None
    return total

def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

def _contains_forbidden(value: Any) -> bool:
    if isinstance(value, Mapping):
        return bool(FORBIDDEN_DEFINITION_KEYS.intersection(str(k).lower() for k in value)) or any(_contains_forbidden(v) for v in value.values())
    if isinstance(value, (list, tuple)): return any(_contains_forbidden(v) for v in value)
    return False

def freeze_intake(record: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize manual/automatic/Blackbox ideas into a preregistered immutable record."""
    source, hid, adapter = record.get("intake_source"), record.get("hypothesis_id"), record.get("adapter_id")
    definition, hashes = record.get("definition"), record.get("source_hashes")
    if source not in ALLOWED_SOURCES: raise ValueError("SDE_INTAKE_SOURCE_INVALID")
    if not isinstance(hid, str) or not hid.strip() or adapter not in ALLOWED_ADAPTERS:
        raise ValueError("SDE_HYPOTHESIS_ID_OR_ADAPTER_INVALID")
    if not isinstance(definition, Mapping) or not definition or _contains_forbidden(definition):
        raise ValueError("SDE_HYPOTHESIS_DEFINITION_INVALID_OR_LABEL_LEAKAGE")
    if not isinstance(hashes, Mapping) or not hashes: raise ValueError("SDE_SOURCE_PROVENANCE_MISSING")
    if any(not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v) for v in hashes.values()):
        raise ValueError("SDE_SOURCE_HASH_INVALID")
    parent = record.get("parent_hypothesis_sha256")
    if parent is not None and (not isinstance(parent, str) or len(parent) != 64
                               or any(c not in "0123456789abcdef" for c in parent)):
        raise ValueError("SDE_PARENT_HASH_INVALID")
    body = {"schema": SCHEMA, "hypothesis_id": hid, "hypothesis_version": str(record.get("hypothesis_version", "1")),
      "intake_source": source, "source_system": str(record.get("source_system", source)), "adapter_id": adapter,
      "definition": dict(definition), "source_hashes": dict(sorted(hashes.items())), "parent_hypothesis_sha256": parent,
      "multiple_testing_family": str(record.get("multiple_testing_family") or hid.split("-")[0]),
      "created_at_utc": record.get("created_at_utc"), **RESEARCH_AUTHORITY}
    body["hypothesis_sha256"] = canonical_sha256(body)
    body["preregistration_sha256"] = canonical_sha256({"hypothesis_sha256": body["hypothesis_sha256"],
      "source_hashes": body["source_hashes"], "multiple_testing_family": body["multiple_testing_family"]})
    body["status"] = "PREREGISTERED"
    return body

def generate_bounded_variants(parent: Mapping[str, Any], parameter_grid: Mapping[str, Sequence[Any]], *, max_variants: int = 64) -> list[dict[str, Any]]:
    """Create new immutable hypotheses; never edit the parent or strategy code."""
    if parent.get("schema") != SCHEMA or parent.get("status") != "PREREGISTERED": raise ValueError("SDE_OPTIMIZER_PARENT_NOT_FROZEN")
    if not parameter_grid or max_variants < 1 or max_variants > 256: raise ValueError("SDE_OPTIMIZER_BOUNDS_INVALID")
    keys, values = sorted(parameter_grid), []
    for key in keys:
        choices = parameter_grid[key]
        if not isinstance(choices, (list, tuple)) or not choices: raise ValueError("SDE_OPTIMIZER_GRID_EMPTY")
        if len(choices) > 16: raise ValueError("SDE_OPTIMIZER_AXIS_TOO_LARGE")
        values.append(list(choices))
    combination_count = math.prod(len(axis) for axis in values)
    if combination_count > max_variants: raise ValueError("SDE_OPTIMIZER_VARIANT_CAP_EXCEEDED")
    variants = []
    for ordinal, combination in enumerate(itertools.product(*values)):
        definition = dict(parent["definition"])
        for key, value in zip(keys, combination):
            if key not in definition: raise ValueError("SDE_OPTIMIZER_PARAMETER_NOT_IN_DEFINITION")
            if isinstance(value, bool) or not isinstance(value, (int, float, str)) or (isinstance(value, float) and not math.isfinite(value)):
                raise ValueError("SDE_OPTIMIZER_VALUE_INVALID")
            definition[key] = value
        variants.append(freeze_intake({"hypothesis_id": f"{parent['hypothesis_id']}-V{ordinal+1:03d}",
          "hypothesis_version": f"{parent['hypothesis_version']}.{ordinal+1}", "intake_source": "AUTO_MARKET",
          "source_system": "SDE_BOUNDED_OPTIMIZER", "adapter_id": parent["adapter_id"], "definition": definition,
          "source_hashes": parent["source_hashes"], "parent_hypothesis_sha256": parent["hypothesis_sha256"],
          "multiple_testing_family": parent["multiple_testing_family"]}))
    return variants

class HashChainQueue:
    """Append-only, fsync'd JSONL queue with shared/exclusive process locks."""
    def __init__(self, path: str | Path, *, max_queue_bytes: int = DEFAULT_QUEUE_MAX_BYTES,
                 max_events: int = DEFAULT_QUEUE_MAX_EVENTS,
                 max_event_bytes: int = DEFAULT_QUEUE_MAX_EVENT_BYTES,
                 minimum_free_bytes: int = DEFAULT_QUEUE_MIN_FREE_BYTES):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        if self.path.is_symlink() or self.lock_path.is_symlink():
            raise ValueError("SDE_QUEUE_SYMLINK_FORBIDDEN")
        if min(max_queue_bytes, max_events, max_event_bytes) <= 0 or minimum_free_bytes < 0:
            raise ValueError("SDE_STORAGE_LIMITS_INVALID")
        self.max_queue_bytes = max_queue_bytes
        self.max_events = max_events
        self.max_event_bytes = max_event_bytes
        self.minimum_free_bytes = minimum_free_bytes

    def _open_lock(self) -> int:
        if self.lock_path.is_symlink():
            raise ValueError("SDE_QUEUE_LOCK_SYMLINK_FORBIDDEN")
        flags = os.O_RDWR | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            return os.open(self.lock_path, flags, 0o600)
        except OSError as exc:
            if getattr(exc, "errno", None) in {40, 62}:
                raise ValueError("SDE_QUEUE_LOCK_SYMLINK_FORBIDDEN") from None
            raise

    def _read_unlocked(self) -> list[dict[str, Any]]:
        if self.path.is_symlink():
            raise ValueError("SDE_QUEUE_SYMLINK_FORBIDDEN")
        if not self.path.exists():
            return []
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(self.path, flags)
        except OSError as exc:
            if getattr(exc, "errno", None) in {40, 62}:
                raise ValueError("SDE_QUEUE_SYMLINK_FORBIDDEN") from None
            if isinstance(exc, FileNotFoundError):
                return []
            raise
        rows: list[dict[str, Any]] = []
        with os.fdopen(fd, "r", encoding="utf-8") as source:
            if os.fstat(source.fileno()).st_size > self.max_queue_bytes:
                raise ValueError("SDE_QUEUE_STORAGE_LIMIT_EXCEEDED")
            for line in source:
                if len(line.encode("utf-8")) > self.max_event_bytes:
                    raise ValueError("SDE_QUEUE_EVENT_SIZE_LIMIT_EXCEEDED")
                if line.strip():
                    rows.append(json.loads(line))
        if len(rows) > self.max_events:
            raise ValueError("SDE_QUEUE_EVENT_COUNT_LIMIT_EXCEEDED")
        previous = "0" * 64
        for seq, row in enumerate(rows):
            digest = row.pop("event_sha256", None)
            if row.get("sequence") != seq or row.get("previous_event_sha256") != previous:
                raise ValueError("SDE_QUEUE_CHAIN_ORDER_INVALID")
            if digest != canonical_sha256(row):
                raise ValueError("SDE_QUEUE_EVENT_HASH_INVALID")
            row["event_sha256"] = digest
            previous = digest
        return rows

    def read(self) -> list[dict[str, Any]]:
        lock_fd = self._open_lock()
        with os.fdopen(lock_fd, "r+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_SH)
            try:
                return self._read_unlocked()
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def append(self, event_type: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        if event_type not in {
            "HYPOTHESIS_ENQUEUED", "REPLAY_STARTED", "REPLAY_COMPLETED",
            "JOURNAL_REPLAY_STARTED", "JOURNAL_REPLAY_COMPLETED",
            "RESULT_ROUTED", "HYPOTHESIS_BLOCKED",
        }:
            raise ValueError("SDE_QUEUE_EVENT_TYPE_INVALID")
        lock_fd = self._open_lock()
        with os.fdopen(lock_fd, "r+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                rows = self._read_unlocked()
                def _dedupe_key(event: str, value: Mapping[str, Any]):
                    if event in {"HYPOTHESIS_ENQUEUED", "REPLAY_STARTED", "REPLAY_COMPLETED",
                                 "JOURNAL_REPLAY_STARTED", "JOURNAL_REPLAY_COMPLETED"}:
                        return value.get("hypothesis_sha256")
                    if event == "HYPOTHESIS_BLOCKED":
                        identity = value.get("hypothesis_sha256") or value.get("source_event_sha256")
                        return (identity, value.get("reason_code")) if identity else None
                    if event == "RESULT_ROUTED":
                        return (value.get("hypothesis_sha256"), value.get("packet_sha256"))
                    return None

                dedupe_key = _dedupe_key(event_type, payload)
                if dedupe_key is not None:
                    prior = next((row for row in rows if row["event_type"] == event_type
                                  and _dedupe_key(event_type, row["payload"]) == dedupe_key), None)
                    if prior:
                        if canonical_sha256(prior["payload"]) != canonical_sha256(dict(payload)):
                            raise ValueError("SDE_QUEUE_EVENT_CONTENT_CONFLICT")
                        return prior
                if len(rows) >= self.max_events:
                    raise ValueError("SDE_QUEUE_EVENT_COUNT_LIMIT_EXCEEDED")
                if _available_disk_bytes(self.path.parent) < self.minimum_free_bytes:
                    raise ValueError("SDE_STORAGE_FREE_SPACE_RESERVE_REACHED")
                body = {
                    "schema": QUEUE_EVENT_SCHEMA,
                    "sequence": len(rows),
                    "previous_event_sha256": rows[-1]["event_sha256"] if rows else "0" * 64,
                    "event_type": event_type,
                    "payload": dict(payload),
                    **RESEARCH_AUTHORITY,
                }
                row = {**body, "event_sha256": canonical_sha256(body)}
                encoded = json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
                encoded_bytes = len(encoded.encode("utf-8"))
                try:
                    current_bytes = self.path.stat(follow_symlinks=False).st_size
                except FileNotFoundError:
                    current_bytes = 0
                if encoded_bytes > self.max_event_bytes:
                    raise ValueError("SDE_QUEUE_EVENT_SIZE_LIMIT_EXCEEDED")
                if current_bytes + encoded_bytes > self.max_queue_bytes:
                    raise ValueError("SDE_QUEUE_STORAGE_LIMIT_EXCEEDED")
                flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                try:
                    queue_fd = os.open(self.path, flags, 0o600)
                except OSError as exc:
                    if getattr(exc, "errno", None) in {40, 62}:
                        raise ValueError("SDE_QUEUE_SYMLINK_FORBIDDEN") from None
                    raise
                with os.fdopen(queue_fd, "a", encoding="utf-8") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                return row
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

def enqueue_hypothesis(queue: HashChainQueue, hypothesis: Mapping[str, Any]) -> dict[str, Any]:
    if hypothesis.get("schema") != SCHEMA or hypothesis.get("status") != "PREREGISTERED":
        raise ValueError("SDE_QUEUE_REQUIRES_PREREGISTERED_HYPOTHESIS")
    return queue.append("HYPOTHESIS_ENQUEUED", {"hypothesis_id": hypothesis["hypothesis_id"],
      "hypothesis_sha256": hypothesis["hypothesis_sha256"], "preregistration_sha256": hypothesis["preregistration_sha256"],
      "adapter_id": hypothesis["adapter_id"], "intake_source": hypothesis["intake_source"],
      "source_hashes": hypothesis["source_hashes"], "hypothesis": dict(hypothesis)})

def score_research_evidence(evidence: Mapping[str, Any], *, minimum_n: int = 100, maximum_drawdown_r: float = 10.0) -> dict[str, Any]:
    """Conservative ranking gate; no promotion is granted by this score."""
    required = ("resolved_n", "wins", "mean_net_r", "profit_factor", "max_drawdown_r", "costs_verified",
      "independent_oos", "chronological_purged", "provenance_complete", "multiple_testing_adjusted")
    missing = [k for k in required if k not in evidence]
    if missing: raise ValueError("SDE_EVIDENCE_FIELDS_MISSING:" + ",".join(missing))
    n, wins = evidence["resolved_n"], evidence["wins"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0 or isinstance(wins, bool) or not isinstance(wins, int) or not 0 <= wins <= n:
        raise ValueError("SDE_EVIDENCE_COUNTS_INVALID")
    numeric = ("mean_net_r", "profit_factor", "max_drawdown_r")
    if any(not isinstance(evidence[k], (int, float)) or isinstance(evidence[k], bool) or not math.isfinite(float(evidence[k])) for k in numeric):
        raise ValueError("SDE_EVIDENCE_METRICS_INVALID")
    blockers = []
    if n < minimum_n: blockers.append("INSUFFICIENT_RESOLVED_SAMPLE")
    for field, reason in (("costs_verified","COSTS_UNVERIFIED"),("independent_oos","OOS_NOT_INDEPENDENT"),
      ("chronological_purged","CHRONOLOGY_NOT_PURGED"),("provenance_complete","PROVENANCE_INCOMPLETE"),
      ("multiple_testing_adjusted","MULTIPLE_TESTING_NOT_ADJUSTED")):
        if evidence[field] is not True: blockers.append(reason)
    if float(evidence["mean_net_r"]) <= 0: blockers.append("NON_POSITIVE_NET_EXPECTANCY")
    if float(evidence["profit_factor"]) <= 1: blockers.append("PROFIT_FACTOR_NOT_ABOVE_ONE")
    if float(evidence["max_drawdown_r"]) > maximum_drawdown_r: blockers.append("DRAWDOWN_LIMIT_EXCEEDED")
    eligible = not blockers; win_rate = wins/n if n else 0.0
    score = float(evidence["mean_net_r"])*min(float(evidence["profit_factor"]),5.0)*(1-min(float(evidence["max_drawdown_r"])/maximum_drawdown_r,1.0)) if eligible else None
    return {"resolved_n":n,"win_rate":win_rate,"mean_net_r":float(evidence["mean_net_r"]),
      "profit_factor":float(evidence["profit_factor"]),"max_drawdown_r":float(evidence["max_drawdown_r"]),
      "research_rank_score":score,"research_eligible_for_comparison":eligible,"blockers":blockers,
      "promotion_authorized":False,**RESEARCH_AUTHORITY}

def blackbox_research_packet(hypothesis: Mapping[str, Any], report: Mapping[str, Any], evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Prepare a provenance-complete research reference; never a performance-memory claim."""
    if hypothesis.get("schema") != SCHEMA or report.get("evidence_class") != "HISTORICAL_RESEARCH_SIMULATION":
        raise ValueError("SDE_BLACKBOX_PACKET_SOURCE_INVALID")
    packet = {"schema":"hes_sde_blackbox_research_packet_v1","hypothesis_id":hypothesis["hypothesis_id"],
      "hypothesis_sha256":hypothesis["hypothesis_sha256"],"preregistration_sha256":hypothesis["preregistration_sha256"],
      "source_hashes":hypothesis["source_hashes"],"replay_run_id":report.get("run_id"),
      "replay_report_sha256":report.get("report_sha256"),"events_sha256":report.get("events_sha256"),
      "evidence_class":"FAMILY_RESEARCH","evidence":dict(evidence or {}),
      "blackbox_consumption_mode":"RESEARCH_REFERENCE_ONLY",**RESEARCH_AUTHORITY}
    packet["packet_sha256"] = canonical_sha256(packet); return packet


def build_shared_replay_hypothesis(hypothesis: Mapping[str, Any]) -> dict[str, Any]:
    """Bridge the SDE lifecycle record into the canonical shared replay contract."""
    if hypothesis.get("schema") != SCHEMA or hypothesis.get("status") != "PREREGISTERED":
        raise ValueError("SDE_REPLAY_BRIDGE_REQUIRES_FROZEN_INTAKE")
    if hypothesis.get("adapter_id") == "sde_wave02_v2":
        from research import sde_wave02_evaluator_v2
        definition = hypothesis.get("definition", {})
        if definition.get("sde_hypothesis_id") not in sde_wave02_evaluator_v2.HYP:
            raise ValueError("SDE_REPLAY_BRIDGE_HYPOTHESIS_NOT_IN_FROZEN_REGISTRY")
        allowed_metadata = {
            "sde_hypothesis_id", "parent_hypothesis_sha256", "prior_hypothesis_id",
            "prior_report_sha256", "new_dataset_manifest_sha256", "parameter_changes", "retest_only",
        }
        if set(definition) - allowed_metadata:
            raise ValueError("SDE_REPLAY_BRIDGE_UNCONSUMED_PARAMETER_VARIANT")
        if definition.get("parameter_changes", []) != []:
            raise ValueError("SDE_REPLAY_BRIDGE_PARAMETER_VARIANTS_NOT_WIRED")
    from research.historical_hypothesis_replay_v1 import freeze_hypothesis
    return freeze_hypothesis({
        "schema": "hes_frozen_research_hypothesis_v1",
        "hypothesis_id": hypothesis["hypothesis_id"],
        "hypothesis_version": hypothesis["hypothesis_version"],
        "source_system": hypothesis["source_system"],
        "adapter_id": hypothesis["adapter_id"],
        "definition": hypothesis["definition"],
        "source_hashes": hypothesis["source_hashes"],
        "status": "PREREGISTERED",
        "preregistration_sha256": hypothesis["preregistration_sha256"],
    })


def ingest_discovered_hypotheses(queue: HashChainQueue, discoveries: Sequence[Mapping[str, Any]], *,
                                 intake_source: str, adapter_id: str,
                                 source_hashes: Mapping[str, str],
                                 multiple_testing_family: str) -> list[dict[str, Any]]:
    """Freeze and enqueue a batch from an internal discovery or Blackbox feedback feed."""
    if intake_source not in {"AUTO_MARKET", "BLACKBOX_FEEDBACK", "AUTO_EXTERNAL"}:
        raise ValueError("SDE_DISCOVERY_INTAKE_SOURCE_INVALID")
    if not discoveries:
        return []
    frozen_batch = []
    for item in discoveries:
        definition = item.get("definition", item.get("feature_definition"))
        hid = item.get("hypothesis_id")
        if not isinstance(definition, Mapping) or not isinstance(hid, str) or not hid:
            raise ValueError("SDE_DISCOVERY_RECORD_INCOMPLETE")
        frozen_batch.append(freeze_intake({
            "hypothesis_id": hid,
            "hypothesis_version": str(item.get("hypothesis_version", "1")),
            "intake_source": intake_source,
            "source_system": str(item.get("source_system", intake_source)),
            "adapter_id": adapter_id,
            "definition": definition,
            "source_hashes": source_hashes,
            "parent_hypothesis_sha256": item.get("parent_hypothesis_sha256"),
            "multiple_testing_family": multiple_testing_family,
        }))
    # Validate the whole batch before the first append to avoid partial ingestion.
    return [enqueue_hypothesis(queue, frozen) for frozen in frozen_batch]


def run_queued_hypotheses(
    queue: HashChainQueue, *, rows: Sequence[Mapping[str, Any]],
    manifest: Any, splits: Sequence[Any],
    adapters: Mapping[str, Any] | None = None,
    output_dir: str | Path,
    minimum_free_bytes: int = DEFAULT_REPLAY_MIN_FREE_BYTES,
    max_output_bytes: int = DEFAULT_REPLAY_OUTPUT_MAX_BYTES,
    max_events_per_run: int = DEFAULT_REPLAY_MAX_EVENTS,
    blackbox_memory_path: str | Path | None = None,
    blackbox_hypothesis_ledger_path: str | Path | None = None,
    repository_root: str | Path | None = None,
    confirm_research_only: bool = False,
) -> list[dict[str, Any]]:
    """Dispatch SDE Wave02 hypotheses through the canonical Journal Writer/Validator.

    This queue never falls back to the generic event ledger for an adapter without
    a Journal bridge. SDE Wave02 is run once per authorized chronological split;
    each completed Journal is immutable, deterministic and safely reusable after
    a crash. A compact FAMILY_RESEARCH reference is appended before queue completion.
    """
    import fcntl
    import hashlib
    import json
    import os
    from datetime import datetime, timezone

    from research.historical_hypothesis_replay_v1 import validate_splits
    from research.sde_blackbox_replay_adapter_v1 import SEALED_2025_START, TF_SECONDS
    from research.sde_journal_replay_run_v1 import run_sde_wave02_journal_replay_v1
    from research.sde_blackbox_feedback_v1 import (
        append_sde_research_reference,
        transition_blackbox_hypothesis_for_replay,
    )

    if minimum_free_bytes < 0 or max_output_bytes <= 0 or max_events_per_run <= 0:
        raise ValueError("SDE_REPLAY_STORAGE_LIMITS_INVALID")
    if confirm_research_only is not True or blackbox_memory_path is None:
        raise ValueError("SDE_BLACKBOX_CONFIRMATION_AND_MEMORY_PATH_REQUIRED")
    root = Path(repository_root or Path(__file__).resolve().parents[1]).resolve()
    memory_path = Path(blackbox_memory_path)
    if not memory_path.is_absolute():
        memory_path = root / memory_path
    if memory_path.is_symlink():
        raise ValueError("SDE_BLACKBOX_MEMORY_SYMLINK_FORBIDDEN")
    try:
        memory_path.resolve().relative_to(root)
    except ValueError:
        raise ValueError("SDE_BLACKBOX_MEMORY_PATH_OUTSIDE_ROOT") from None
    output_root = Path(output_dir)
    if not output_root.is_absolute():
        output_root = root / output_root
    if output_root.is_symlink():
        raise ValueError("SDE_REPLAY_OUTPUT_ROOT_SYMLINK_FORBIDDEN")
    try:
        output_root.resolve().relative_to(root)
    except ValueError:
        raise ValueError("SDE_REPLAY_OUTPUT_PATH_OUTSIDE_ROOT") from None
    output_root.mkdir(parents=True, exist_ok=True)

    if manifest is None or not rows:
        raise ValueError("SDE_REPLAY_AUTHORIZED_DATASET_REQUIRED")
    if (
        getattr(manifest, "timeframe", None) != "4h"
        or getattr(manifest, "timeframe_seconds", None) != TF_SECONDS
        or getattr(manifest, "symbol", None) != "BTC_USDT"
        or str(getattr(manifest, "market", "")).upper() != "SPOT"
        or getattr(manifest, "access_class", None) not in {
            "DEVELOPMENT", "EXPLORATORY", "MIXED_DEVELOPMENT_EXPLORATORY"
        }
        or getattr(manifest, "authorized_prefix_rows_only", None) is not True
        or getattr(manifest, "row_count", None) != len(rows)
        or getattr(manifest, "closed_rows", None) != len(rows)
        or getattr(manifest, "duplicate_count", None) != 0
        or getattr(manifest, "gap_count", None) != 0
        or getattr(manifest, "invalid_ohlcv_count", None) != 0
    ):
        raise ValueError("SDE_REPLAY_DATASET_MANIFEST_SCOPE_INVALID")
    timestamps = [int(row.get("open_time", row.get("timestamp"))) for row in rows]
    if (
        timestamps != sorted(timestamps)
        or len(set(timestamps)) != len(timestamps)
        or timestamps[0] < 1609459200
        or timestamps[0] != manifest.first_open_time
        or timestamps[-1] != manifest.last_open_time
        or any(stamp >= SEALED_2025_START for stamp in timestamps)
    ):
        raise ValueError("SDE_REPLAY_DATASET_ROWS_OUTSIDE_AUTHORIZED_2021_2024_SCOPE")
    validate_splits(splits)
    if any(split.role not in {"DEVELOPMENT", "EXPLORATORY"} for split in splits):
        raise ValueError("SDE_REPLAY_SPLIT_ROLE_NOT_AUTHORIZED")
    dataset_end_exclusive = manifest.last_open_time + TF_SECONDS
    for split in splits:
        if (split.start_open_time < 1609459200
                or split.end_open_time_exclusive > SEALED_2025_START
                or split.start_open_time < manifest.first_open_time
                or split.end_open_time_exclusive > dataset_end_exclusive):
            raise ValueError("SDE_REPLAY_SPLIT_OUTSIDE_AUTHORIZED_DATASET_WINDOW")
    if manifest.access_class == "DEVELOPMENT" and any(s.role != "DEVELOPMENT" for s in splits):
        raise ValueError("SDE_REPLAY_SPLIT_EXCEEDS_DEVELOPMENT_AUTHORIZATION")
    if manifest.access_class == "EXPLORATORY" and any(s.role != "EXPLORATORY" for s in splits):
        raise ValueError("SDE_REPLAY_SPLIT_EXCEEDS_EXPLORATORY_AUTHORIZATION")

    dispatch_lock_path = queue.path.with_suffix(queue.path.suffix + ".dispatch.lock")
    if dispatch_lock_path.is_symlink():
        raise ValueError("SDE_QUEUE_DISPATCH_LOCK_SYMLINK_FORBIDDEN")
    dispatch_flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        dispatch_flags |= os.O_NOFOLLOW
    try:
        dispatch_fd = os.open(dispatch_lock_path, dispatch_flags, 0o600)
    except OSError as exc:
        if getattr(exc, "errno", None) in {40, 62}:
            raise ValueError("SDE_QUEUE_DISPATCH_LOCK_SYMLINK_FORBIDDEN") from None
        raise
    with os.fdopen(dispatch_fd, "r+", encoding="utf-8") as dispatch_lock:
        fcntl.flock(dispatch_lock.fileno(), fcntl.LOCK_EX)
        try:
            queue_events = queue.read()
            enqueued = [row["payload"] for row in queue_events if row["event_type"] == "HYPOTHESIS_ENQUEUED"]
            completed = {
                row["payload"].get("hypothesis_sha256") for row in queue_events
                if row["event_type"] == "JOURNAL_REPLAY_COMPLETED"
            }
            reports: list[dict[str, Any]] = []

            def _write_report(path: Path, core: dict[str, Any]) -> dict[str, Any]:
                if path.is_symlink():
                    raise ValueError("SDE_BUNDLE_REPORT_SYMLINK_FORBIDDEN")
                if path.exists():
                    try:
                        existing = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        raise ValueError("SDE_BUNDLE_REPORT_EXISTING_INVALID") from None
                    digest = existing.get("report_sha256")
                    body = {key: value for key, value in existing.items() if key != "report_sha256"}
                    if digest != canonical_sha256(body):
                        raise ValueError("SDE_BUNDLE_REPORT_EXISTING_HASH_INVALID")
                    for key, value in core.items():
                        if existing.get(key) != value:
                            raise ValueError("SDE_BUNDLE_REPORT_EXISTING_CONTENT_CONFLICT")
                    return existing
                report = {
                    **core,
                    "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                report["report_sha256"] = canonical_sha256(report)
                data = (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                fd = os.open(path, flags, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                return report

            for payload in enqueued:
                digest = payload.get("hypothesis_sha256")
                if digest in completed:
                    continue
                hypothesis = payload.get("hypothesis")
                if not isinstance(hypothesis, Mapping) or hypothesis.get("hypothesis_sha256") != digest:
                    raise ValueError("SDE_QUEUE_HYPOTHESIS_PAYLOAD_MISSING_OR_MISMATCHED")
                try:
                    frozen = build_shared_replay_hypothesis(hypothesis)
                    frozen["sde_intake_hypothesis_sha256"] = digest
                    frozen["sde_parent_hypothesis_sha256"] = hypothesis.get("parent_hypothesis_sha256")
                    frozen["sde_preregistration_sha256"] = hypothesis["preregistration_sha256"]
                    frozen["sde_source_hashes"] = dict(hypothesis["source_hashes"])
                except Exception as exc:
                    queue.append("HYPOTHESIS_BLOCKED", {
                        "hypothesis_id": hypothesis.get("hypothesis_id"),
                        "hypothesis_sha256": digest,
                        "reason_code": (str(exc).split(":", 1)[0] or type(exc).__name__)[:200],
                    })
                    continue

                adapter_id = frozen.get("adapter_id")
                if adapter_id != "sde_wave02_v2":
                    queue.append("HYPOTHESIS_BLOCKED", {
                        "hypothesis_id": hypothesis.get("hypothesis_id"),
                        "hypothesis_sha256": digest,
                        "adapter_id": adapter_id,
                        "reason_code": "SDE_QUEUE_JOURNAL_RUNNER_UNAVAILABLE",
                    })
                    continue
                if hypothesis.get("intake_source") == "BLACKBOX_FEEDBACK" and blackbox_hypothesis_ledger_path is None:
                    raise ValueError("SDE_BLACKBOX_HYPOTHESIS_LEDGER_REQUIRED")

                queue.append("JOURNAL_REPLAY_STARTED", {
                    "hypothesis_id": hypothesis["hypothesis_id"],
                    "hypothesis_sha256": digest,
                    "dataset_manifest_sha256": manifest.manifest_sha256,
                    "split_ids": [split.split_id for split in splits],
                    "journal_schema": "hes_historical_replay_journal_v1",
                })
                if hypothesis.get("intake_source") == "BLACKBOX_FEEDBACK":
                    transition_blackbox_hypothesis_for_replay(
                        blackbox_hypothesis_ledger_path, hypothesis,
                        next_status="TESTING",
                        rationale="SDE started the preregistered research-only historical Journal replay.",
                    )

                hypothesis_dir = output_root / digest
                hypothesis_dir.mkdir(parents=True, exist_ok=True)
                split_reports: list[dict[str, Any]] = []
                total_adapter_events = 0
                try:
                    for split in splits:
                        disk_check_path = output_root if output_root.exists() else (
                            output_root.parent if output_root.parent.exists() else Path(".")
                        )
                        if _available_disk_bytes(disk_check_path) < minimum_free_bytes:
                            raise ValueError("SDE_STORAGE_FREE_SPACE_RESERVE_REACHED")
                        if _tree_size_bytes(output_root) >= max_output_bytes:
                            raise ValueError("SDE_REPLAY_OUTPUT_STORAGE_LIMIT_EXCEEDED")
                        selected_rows = [
                            row for row in rows
                            if split.start_open_time <= int(row.get("open_time", row.get("timestamp")))
                            < split.end_open_time_exclusive
                        ]
                        context_rows = [
                            row for row in rows
                            if int(row.get("open_time", row.get("timestamp"))) < split.end_open_time_exclusive
                        ]
                        split_slug = canonical_sha256({"split_id": split.split_id})[:16]
                        run_id = "HES-SDE-JOURNAL-" + canonical_sha256({
                            "hypothesis_sha256": digest,
                            "dataset_manifest_sha256": manifest.manifest_sha256,
                            "split_id": split.split_id,
                            "adapter_id": "sde_wave02_v2",
                            "journal_schema": "v1",
                        })[:24]
                        journal_path = hypothesis_dir / split_slug / (run_id + ".journal.jsonl")
                        run = run_sde_wave02_journal_replay_v1(
                            authorized_context_rows=context_rows,
                            selected_split_rows=selected_rows,
                            frozen_hypothesis=frozen,
                            split=split,
                            run_id=run_id,
                            dataset_manifest_sha256=manifest.manifest_sha256,
                            output_path=journal_path,
                            max_events_per_run=max_events_per_run,
                        )
                        total_adapter_events += run["adapter_event_count"]
                        split_reports.append({
                            "split_id": split.split_id,
                            "split_role": split.role,
                            "run_id": run["run_id"],
                            "journal_path": journal_path.resolve().relative_to(root).as_posix(),
                            "journal_sha256": run["journal_sha256"],
                            "journal_bytes": run["journal_bytes"],
                            "record_count": run["record_count"],
                            "adapter_event_count": run["adapter_event_count"],
                            "selection_manifest_sha256": run["selection_manifest_sha256"],
                            "summary": run["summary"],
                            "validation": run["validation"],
                                })
                except Exception as exc:
                    queue.append("HYPOTHESIS_BLOCKED", {
                        "hypothesis_id": hypothesis.get("hypothesis_id"),
                        "hypothesis_sha256": digest,
                        "adapter_id": adapter_id,
                        "reason_code": (str(exc).split(":", 1)[0] or type(exc).__name__)[:200],
                    })
                    raise

                bundle_run_id = "HES-SDE-BUNDLE-" + digest[:24]
                summary_totals = {
                    key: sum(int(item["summary"].get(key, 0)) for item in split_reports)
                    for key in ("selected_decisions", "no_trade", "rejected", "entered", "resolved", "censored")
                }
                core = {
                    "schema": "hes_sde_journal_replay_bundle_v1",
                    "bundle_run_id": bundle_run_id,
                    "hypothesis_id": hypothesis["hypothesis_id"],
                    "hypothesis_sha256": digest,
                    "preregistration_sha256": hypothesis["preregistration_sha256"],
                    "parent_hypothesis_sha256": hypothesis.get("parent_hypothesis_sha256"),
                    "sde_hypothesis_id": hypothesis.get("definition", {}).get("sde_hypothesis_id"),
                    "intake_source": hypothesis["intake_source"],
                    "adapter_id": adapter_id,
                    "dataset_id": manifest.dataset_id,
                    "dataset_manifest_sha256": manifest.manifest_sha256,
                    "dataset_scope": "AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
                    "dataset_window": {
                        "start": datetime.fromtimestamp(manifest.first_open_time, timezone.utc).isoformat(),
                        "end": datetime.fromtimestamp(manifest.last_open_time + TF_SECONDS, timezone.utc).isoformat(),
                    },
                    "sealed_2025_accessed": False,
                    "split_reports": split_reports,
                    "summary": summary_totals,
                    "adapter_event_count": total_adapter_events,
                    "journal_record_count": sum(item["record_count"] for item in split_reports),
                    "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
                    "research_eligible": False,
                    "performance_eligible": False,
                    "training_eligible": False,
                    "costs_verified": False,
                    "execution_enabled": False,
                    "orders_placed": False,
                    "decision_authority": False,
                    "confirmation_approved": False,
                    "risk_approved": False,
                    "risk_gate_bypass": False,
                    "paper_activation": False,
                    "promotion_authorized": False,
                }
                report_path = hypothesis_dir / (bundle_run_id + ".report.json")
                report = _write_report(report_path, core)
                memory_result = append_sde_research_reference(
                    blackbox_memory_path,
                    report_path,
                    report,
                    hypothesis,
                    repository_root=root,
                    confirm_research_only=True,
                )
                if hypothesis.get("intake_source") == "BLACKBOX_FEEDBACK":
                    transition_blackbox_hypothesis_for_replay(
                        blackbox_hypothesis_ledger_path, hypothesis,
                        next_status="INCONCLUSIVE",
                        evidence_sha256=report["report_sha256"],
                        rationale="Replay completed, but this research-only run is not independent cost-verified OOS evidence and cannot authorize promotion.",
                    )
                completed_payload = {
                    "hypothesis_id": hypothesis["hypothesis_id"],
                    "hypothesis_sha256": digest,
                    "bundle_run_id": bundle_run_id,
                    "report_sha256": report["report_sha256"],
                    "journal_sha256s": [item["journal_sha256"] for item in split_reports],
                    "adapter_event_count": total_adapter_events,
                    "journal_record_count": report["journal_record_count"],
                    "evidence_class": "FAMILY_RESEARCH",
                    "performance_eligible": False,
                    "training_eligible": False,
                    "execution_enabled": False,
                    "orders_placed": False,
                }
                completed_payload["journal_schema"] = "hes_historical_replay_journal_v1"
                queue.append("JOURNAL_REPLAY_COMPLETED", completed_payload)
                completed.add(digest)
                report["blackbox_memory_append"] = memory_result["append"]
                reports.append(report)

            return reports
        finally:
            fcntl.flock(dispatch_lock.fileno(), fcntl.LOCK_UN)