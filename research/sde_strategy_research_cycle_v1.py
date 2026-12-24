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
ALLOWED_ADAPTERS = frozenset({"sde_wave02_v2", "blackbox_range_v2", "dst01_donchian_trend_v1"})
# Only fields read by the corresponding replay adapter may be optimizer axes.
# SDE Wave02 is a frozen registry (not a parameterized strategy); Indicator has
# no native replay adapter in this branch yet and is excluded from intake.
VARIANT_PARAMETER_ALLOWLIST = {
    "sde_wave02_v2": frozenset(),
    "blackbox_range_v2": frozenset({
        "regime", "feature", "bucket", "operator", "value", "evaluation_stride_bars",
    }),
    "dst01_donchian_trend_v1": frozenset(),
}
ALLOWED_SOURCES = frozenset({"MANUAL", "AUTO_EXTERNAL", "AUTO_MARKET", "BLACKBOX_FEEDBACK"})
FORBIDDEN_DEFINITION_KEYS = frozenset({"net_r", "gross_r", "outcome", "win_rate", "profit_factor", "label", "target_label"})
_SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN = object()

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


def _tree_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(root) / name).is_symlink()]
        for name in files:
            item = Path(root) / name
            if not item.is_symlink():
                try:
                    total += item.stat().st_size
                except FileNotFoundError:
                    continue
    return total

def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

def _contains_forbidden(value: Any) -> bool:
    if isinstance(value, Mapping):
        return bool(FORBIDDEN_DEFINITION_KEYS.intersection(str(k).lower() for k in value)) or any(_contains_forbidden(v) for v in value.values())
    if isinstance(value, (list, tuple)): return any(_contains_forbidden(v) for v in value)
    return False

def freeze_intake(record: Mapping[str, Any], *, _source_validation_token: object | None = None) -> dict[str, Any]:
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
    source_provenance = record.get("source_provenance")
    if source == "AUTO_EXTERNAL":
        if _source_validation_token is not _SDE_EXTERNAL_SOURCE_VALIDATION_TOKEN:
            raise ValueError("SDE_EXTERNAL_REQUIRES_TRUSTED_SOURCE_VALIDATION")
        if not isinstance(source_provenance, Mapping) or source_provenance.get("schema") not in {
            "hes_sde_external_source_provenance_v1",
            "hes_sde_external_metadata_provenance_v1",
        }:
            raise ValueError("SDE_EXTERNAL_SOURCE_PROVENANCE_REQUIRED")
        if source_provenance.get("source_hashes") != dict(hashes):
            raise ValueError("SDE_EXTERNAL_SOURCE_HASH_BINDING_INVALID")
        if source_provenance.get("schema") == "hes_sde_external_metadata_provenance_v1":
            if source_provenance.get("metadata_only") is not True or source_provenance.get("full_text_ingested") is not False or source_provenance.get("license_status") != "CC0":
                raise ValueError("SDE_EXTERNAL_METADATA_POLICY_INVALID")
    elif source_provenance is not None:
        raise ValueError("SDE_EXTERNAL_PROVENANCE_SOURCE_MISMATCH")
    parent = record.get("parent_hypothesis_sha256")
    if parent is not None and (not isinstance(parent, str) or len(parent) != 64): raise ValueError("SDE_PARENT_HASH_INVALID")
    body = {"schema": SCHEMA, "hypothesis_id": hid, "hypothesis_version": str(record.get("hypothesis_version", "1")),
      "intake_source": source, "source_system": str(record.get("source_system", source)), "adapter_id": adapter,
      "definition": dict(definition), "source_hashes": dict(sorted(hashes.items())),
      "parent_hypothesis_sha256": parent,
      "multiple_testing_family": str(record.get("multiple_testing_family") or hid.split("-")[0]),
      "created_at_utc": record.get("created_at_utc"), **RESEARCH_AUTHORITY}
    if source_provenance is not None:
        body["source_provenance"] = dict(source_provenance)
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
            if key not in VARIANT_PARAMETER_ALLOWLIST.get(parent.get("adapter_id"), frozenset()):
                raise ValueError("SDE_OPTIMIZER_PARAMETER_NOT_CONSUMED_BY_ADAPTER")
            if isinstance(value, bool) or not isinstance(value, (int, float, str)) or (isinstance(value, float) and not math.isfinite(value)):
                raise ValueError("SDE_OPTIMIZER_VALUE_INVALID")
            if key == "regime" and value not in {"RANGE", "NO_TRADE"}:
                raise ValueError("SDE_OPTIMIZER_REGIME_INVALID")
            if key == "feature" and (not isinstance(value, str) or not value or len(value) > 64):
                raise ValueError("SDE_OPTIMIZER_FEATURE_INVALID")
            if key == "bucket" and value not in {"Q1", "Q2", "Q3", "Q4"}:
                raise ValueError("SDE_OPTIMIZER_BUCKET_INVALID")
            if key == "operator" and value not in {"gte", "lte", "gt", "lt", "eq", "between"}:
                raise ValueError("SDE_OPTIMIZER_OPERATOR_INVALID")
            if key == "evaluation_stride_bars" and (
                isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4
            ):
                raise ValueError("SDE_OPTIMIZER_STRIDE_INVALID")
            definition[key] = value
        variants.append(freeze_intake({"hypothesis_id": f"{parent['hypothesis_id']}-V{ordinal+1:03d}",
          "hypothesis_version": f"{parent['hypothesis_version']}.{ordinal+1}", "intake_source": "AUTO_MARKET",
          "source_system": "SDE_BOUNDED_OPTIMIZER", "adapter_id": parent["adapter_id"], "definition": definition,
          "source_hashes": parent["source_hashes"], "parent_hypothesis_sha256": parent["hypothesis_sha256"],
          "multiple_testing_family": parent["multiple_testing_family"]}))
    return variants

class HashChainQueue:
    """Append-only, fsync'd, process-locked JSONL queue with idempotent enqueue."""
    def __init__(self, path: str | Path, *, max_queue_bytes: int = DEFAULT_QUEUE_MAX_BYTES,
                 max_events: int = DEFAULT_QUEUE_MAX_EVENTS,
                 max_event_bytes: int = DEFAULT_QUEUE_MAX_EVENT_BYTES,
                 minimum_free_bytes: int = DEFAULT_QUEUE_MIN_FREE_BYTES):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        if min(max_queue_bytes, max_events, max_event_bytes) <= 0 or minimum_free_bytes < 0:
            raise ValueError("SDE_STORAGE_LIMITS_INVALID")
        self.max_queue_bytes = max_queue_bytes
        self.max_events = max_events
        self.max_event_bytes = max_event_bytes
        self.minimum_free_bytes = minimum_free_bytes
    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists(): return []
        if self.path.stat().st_size > self.max_queue_bytes:
            raise ValueError("SDE_QUEUE_STORAGE_LIMIT_EXCEEDED")
        rows = []
        with self.path.open("r", encoding="utf-8") as source:
            for line in source:
                if len(line.encode("utf-8")) > self.max_event_bytes:
                    raise ValueError("SDE_QUEUE_EVENT_SIZE_LIMIT_EXCEEDED")
                if line.strip():
                    rows.append(json.loads(line))
        previous = "0" * 64
        for seq, row in enumerate(rows):
            digest = row.pop("event_sha256", None)
            if row.get("sequence") != seq or row.get("previous_event_sha256") != previous: raise ValueError("SDE_QUEUE_CHAIN_ORDER_INVALID")
            if digest != canonical_sha256(row): raise ValueError("SDE_QUEUE_EVENT_HASH_INVALID")
            row["event_sha256"] = digest; previous = digest
        return rows
    def append(self, event_type: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        if event_type not in {"HYPOTHESIS_ENQUEUED", "REPLAY_STARTED", "REPLAY_COMPLETED", "RESULT_ROUTED", "HYPOTHESIS_BLOCKED"}:
            raise ValueError("SDE_QUEUE_EVENT_TYPE_INVALID")
        with self.lock_path.open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX); rows = self.read()
            if event_type == "HYPOTHESIS_ENQUEUED":
                digest = payload.get("hypothesis_sha256")
                prior = next((r for r in rows if r["event_type"] == event_type and r["payload"].get("hypothesis_sha256") == digest), None)
                if prior: return prior
                # External metadata retrieval timestamps change on a later fetch.
                # Preserve atomic, process-safe deduplication using stable source
                # identity and exact response provenance, under this queue lock.
                incoming_hypothesis = payload.get("hypothesis")
                incoming_provenance = incoming_hypothesis.get("source_provenance") if isinstance(incoming_hypothesis, Mapping) else None
                if isinstance(incoming_provenance, Mapping) and incoming_provenance.get("schema") == "hes_sde_external_metadata_provenance_v1":
                    identity = (
                        payload.get("hypothesis_id"),
                        incoming_provenance.get("metadata_sha256"),
                        incoming_provenance.get("response_sha256"),
                    )
                    prior = next((
                        row for row in rows
                        if row.get("event_type") == event_type
                        and isinstance(row.get("payload", {}).get("hypothesis"), Mapping)
                        and isinstance(row["payload"]["hypothesis"].get("source_provenance"), Mapping)
                        and (
                            row["payload"].get("hypothesis_id"),
                            row["payload"]["hypothesis"]["source_provenance"].get("metadata_sha256"),
                            row["payload"]["hypothesis"]["source_provenance"].get("response_sha256"),
                        ) == identity
                    ), None)
                    if prior: return prior
            if len(rows) >= self.max_events:
                raise ValueError("SDE_QUEUE_EVENT_COUNT_LIMIT_EXCEEDED")
            if _available_disk_bytes(self.path.parent) < self.minimum_free_bytes:
                raise ValueError("SDE_STORAGE_FREE_SPACE_RESERVE_REACHED")
            body = {"schema": QUEUE_EVENT_SCHEMA, "sequence": len(rows),
              "previous_event_sha256": rows[-1]["event_sha256"] if rows else "0"*64,
              "event_type": event_type, "payload": dict(payload), **RESEARCH_AUTHORITY}
            row = {**body, "event_sha256": canonical_sha256(body)}
            encoded = json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            encoded_bytes = len(encoded.encode("utf-8"))
            current_bytes = self.path.stat().st_size if self.path.exists() else 0
            if encoded_bytes > self.max_event_bytes:
                raise ValueError("SDE_QUEUE_EVENT_SIZE_LIMIT_EXCEEDED")
            if current_bytes + encoded_bytes > self.max_queue_bytes:
                raise ValueError("SDE_QUEUE_STORAGE_LIMIT_EXCEEDED")
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(encoded)
                stream.flush(); os.fsync(stream.fileno())
            return row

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
        if hypothesis.get("definition", {}).get("sde_hypothesis_id") not in sde_wave02_evaluator_v2.HYP:
            raise ValueError("SDE_REPLAY_BRIDGE_HYPOTHESIS_NOT_IN_FROZEN_REGISTRY")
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
    if intake_source == "AUTO_EXTERNAL":
        raise ValueError("SDE_EXTERNAL_REQUIRES_TRUSTED_SOURCE_VALIDATION")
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


def run_queued_hypotheses(queue: HashChainQueue, *, rows: Sequence[Mapping[str, Any]],
                          manifest: Any, splits: Sequence[Any],
                          adapters: Mapping[str, Any], output_dir: str | Path,
                          minimum_free_bytes: int = DEFAULT_REPLAY_MIN_FREE_BYTES,
                          max_output_bytes: int = DEFAULT_REPLAY_OUTPUT_MAX_BYTES,
                          max_events_per_run: int = DEFAULT_REPLAY_MAX_EVENTS) -> list[dict[str, Any]]:
    """Dispatch queued hypotheses through the canonical shared historical replay runner.

    The caller must supply already-authorized rows, manifest, chronological splits and
    adapter callbacks. Completed immutable runs are skipped; a crash after replay but
    before queue completion is safely resumed by the shared runner's idempotent output.
    """
    from research.historical_hypothesis_replay_v1 import run_historical_replay
    events = queue.read()
    enqueued = [row["payload"] for row in events if row["event_type"] == "HYPOTHESIS_ENQUEUED"]
    completed = {row["payload"].get("hypothesis_sha256") for row in events
                 if row["event_type"] == "REPLAY_COMPLETED"}
    reports = []
    output_root = Path(output_dir)
    if minimum_free_bytes < 0 or max_output_bytes <= 0 or max_events_per_run <= 0:
        raise ValueError("SDE_REPLAY_STORAGE_LIMITS_INVALID")
    for payload in enqueued:
        digest = payload.get("hypothesis_sha256")
        if digest in completed:
            continue
        hypothesis = payload.get("hypothesis")
        if not isinstance(hypothesis, Mapping) or hypothesis.get("hypothesis_sha256") != digest:
            raise ValueError("SDE_QUEUE_HYPOTHESIS_PAYLOAD_MISSING_OR_MISMATCHED")
        # Stop before creating another immutable run; never auto-delete evidence.
        disk_check_path = output_root if output_root.exists() else (output_root.parent if output_root.parent.exists() else Path("."))
        if _available_disk_bytes(disk_check_path) < minimum_free_bytes:
            raise ValueError("SDE_STORAGE_FREE_SPACE_RESERVE_REACHED")
        if _tree_size_bytes(output_root) >= max_output_bytes:
            raise ValueError("SDE_REPLAY_OUTPUT_STORAGE_LIMIT_EXCEEDED")
        queue.append("REPLAY_STARTED", {"hypothesis_id": hypothesis["hypothesis_id"],
                     "hypothesis_sha256": digest})
        try:
            frozen = build_shared_replay_hypothesis(hypothesis)
            adapter_id = frozen["adapter_id"]
            if adapter_id not in adapters:
                raise ValueError("SDE_QUEUE_REPLAY_ADAPTER_UNAVAILABLE")
            emitted_events = 0

            def bounded_adapter(selected, frozen_hypothesis, split):
                nonlocal emitted_events
                for event in adapters[adapter_id](selected, frozen_hypothesis, split):
                    emitted_events += 1
                    if emitted_events > max_events_per_run:
                        raise ValueError("SDE_REPLAY_EVENT_COUNT_LIMIT_EXCEEDED")
                    yield event

            report = run_historical_replay(
                frozen_hypothesis=frozen, rows=rows, manifest=manifest, splits=splits,
                adapters={adapter_id: bounded_adapter},
                output_dir=Path(output_dir) / digest,
            )
        except Exception as exc:
            queue.append("HYPOTHESIS_BLOCKED", {
                "hypothesis_id": hypothesis.get("hypothesis_id"),
                "hypothesis_sha256": digest,
                "reason_code": str(exc)[:240] or type(exc).__name__,
            })
            raise
        queue.append("REPLAY_COMPLETED", {
            "hypothesis_id": hypothesis["hypothesis_id"], "hypothesis_sha256": digest,
            "run_id": report["run_id"], "report_sha256": report["report_sha256"],
            "events_sha256": report["events_sha256"], "event_count": report["event_count"],
            "evidence_class": report["evidence_class"],
            "performance_eligible": False, "training_eligible": False,
        })
        reports.append(report)
        completed.add(digest)
        # Preserve and finish this run, then stop before the next one at the cap.
        if _tree_size_bytes(output_root) >= max_output_bytes:
            break
    return reports
