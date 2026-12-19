"""Live, read-only Mother dashboard backed by the seven runtime specialists and a same-snapshot consensus resolver.

Unlike the legacy report projection, this path loads the current validated
Gate.io candle ledger and invokes the existing HES evaluators on every request.
It never uses a pre-generated Strategy V2 report as a specialist result.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hashlib
import json
import math
import os

from core.orchestration.mother_v1 import MotherOrchestratorV1
from core.orchestration.mother_runtime_specialists_v1 import (
    LiveMarketContextV1,
    live_specialists_v1,
    specialist_registry_v1,
)
from core.orchestration.witness_v1 import MotherAuditWitnessV1
from core.market_intelligence.news_education_v1 import build_news_item_interpretation_v1

SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"


class MotherRuntimeDashboardError(ValueError):
    """The live Mother runtime could not produce a verifiable observation."""


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    ).hexdigest()


def _news_canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _load_news_context(*, observed_at: datetime) -> dict[str, Any]:
    """Load digest-verified item interpretations for Mother; never infer from stale news."""
    path = Path(os.environ.get("HES_NEWS_MONITOR_SNAPSHOT", "/var/lib/hes-news-monitor/news_brief_latest.json"))
    try:
        raw = path.read_bytes()
        if len(raw) > 2_000_000:
            raise ValueError("NEWS_SNAPSHOT_TOO_LARGE")
        snapshot = json.loads(raw.decode("utf-8"))
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != "hes.news_monitor_snapshot.v1":
            raise ValueError("NEWS_SNAPSHOT_SCHEMA_INVALID")
        unsigned = dict(snapshot)
        snapshot_digest = unsigned.pop("snapshot_sha256", None)
        actual_snapshot_digest = hashlib.sha256(_news_canonical_bytes(unsigned)).hexdigest()
        if not isinstance(snapshot_digest, str) or snapshot_digest != actual_snapshot_digest:
            raise ValueError("NEWS_SNAPSHOT_DIGEST_MISMATCH")
        monitor = snapshot.get("monitor")
        brief = snapshot.get("brief")
        brief_digest = snapshot.get("brief_sha256")
        if not isinstance(monitor, dict) or monitor.get("status") not in {"OK", "DEGRADED"}:
            raise ValueError("NEWS_MONITOR_NOT_READY")
        if not isinstance(brief, dict) or brief.get("schema_version") != "hes.news_brief.v1":
            raise ValueError("NEWS_BRIEF_INVALID")
        if not isinstance(brief_digest, str) or hashlib.sha256(_news_canonical_bytes(brief)).hexdigest() != brief_digest:
            raise ValueError("NEWS_BRIEF_DIGEST_MISMATCH")
        stamp = datetime.fromisoformat(str(monitor.get("last_poll_at", "")).replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("NEWS_TIMESTAMP_INVALID")
        age_seconds = (observed_at - stamp.astimezone(timezone.utc)).total_seconds()
        max_age = max(600, int(os.environ.get("HES_NEWS_MONITOR_INTERVAL_SECONDS", "300")) * 3)
        if age_seconds < -30 or age_seconds > max_age:
            raise ValueError("NEWS_SNAPSHOT_STALE_OR_FUTURE")
        findings = brief.get("findings", [])
        if not isinstance(findings, list):
            raise ValueError("NEWS_FINDINGS_INVALID")
        provenance = brief.get("provenance")
        if not isinstance(provenance, dict):
            raise ValueError("NEWS_PROVENANCE_INVALID")
        assignments = provenance.get("event_cluster_assignments", [])
        if not isinstance(assignments, list):
            raise ValueError("NEWS_EVENT_CLUSTER_ASSIGNMENTS_INVALID")
        cluster_by_item: dict[str, str] = {}
        for row in assignments:
            if not isinstance(row, dict):
                raise ValueError("NEWS_EVENT_CLUSTER_ASSIGNMENT_INVALID")
            assigned_item = row.get("item_id")
            cluster_id = row.get("event_cluster_id")
            if not isinstance(assigned_item, str) or not assigned_item.strip() or not isinstance(cluster_id, str) or not cluster_id.strip():
                raise ValueError("NEWS_EVENT_CLUSTER_ASSIGNMENT_INVALID")
            if assigned_item in cluster_by_item:
                raise ValueError("NEWS_EVENT_CLUSTER_ASSIGNMENT_DUPLICATED")
            cluster_by_item[assigned_item] = cluster_id
        clusters = provenance.get("high_impact_event_clusters", [])
        if not isinstance(clusters, list):
            raise ValueError("NEWS_EVENT_CLUSTERS_INVALID")
        cluster_details: dict[str, dict[str, Any]] = {}
        for cluster in clusters:
            if not isinstance(cluster, dict):
                raise ValueError("NEWS_EVENT_CLUSTER_INVALID")
            event_id = cluster.get("event_id")
            item_count = cluster.get("item_count")
            source_count = cluster.get("source_count")
            if (
                not isinstance(event_id, str) or not event_id.strip()
                or isinstance(item_count, bool) or not isinstance(item_count, int) or item_count < 1
                or isinstance(source_count, bool) or not isinstance(source_count, int) or source_count < 1
            ):
                raise ValueError("NEWS_EVENT_CLUSTER_INVALID")
            if event_id in cluster_details:
                raise ValueError("NEWS_EVENT_CLUSTER_DUPLICATED")
            cluster_details[event_id] = {
                "event_id": event_id,
                "item_count": item_count,
                "source_count": source_count,
            }
        selected = []
        seen_item_ids: set[str] = set()
        for item in findings[:5]:
            if not isinstance(item, dict):
                raise ValueError("NEWS_FINDING_INVALID")
            item_id = item.get("item_id")
            if not isinstance(item_id, str) or not item_id.strip() or item_id in seen_item_ids:
                raise ValueError("NEWS_FINDING_ID_INVALID_OR_DUPLICATED")
            seen_item_ids.add(item_id)
            if not isinstance(item.get("title"), str) or not item["title"].strip():
                raise ValueError("NEWS_FINDING_TITLE_INVALID")
            if not isinstance(item.get("source"), str) or not item["source"].strip():
                raise ValueError("NEWS_FINDING_SOURCE_INVALID")
            if item.get("freshness") not in {"fresh", "aging", "recent", "unknown", "future_timestamp"}:
                raise ValueError("NEWS_FINDING_FRESHNESS_INVALID")
            categories = item.get("categories", [])
            if not isinstance(categories, list) or any(not isinstance(value, str) or not value for value in categories):
                raise ValueError("NEWS_FINDING_CATEGORIES_INVALID")
            for score_key in ("impact", "relevance"):
                score = item.get(score_key)
                if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(float(score)) or not 0 <= score <= 1:
                    raise ValueError("NEWS_FINDING_SCORE_INVALID:" + score_key)
            interpretation = item.get("interpretation")
            interpretation_origin = "snapshot"
            if interpretation is None:
                # Legacy monitor snapshots predate the education field. The
                # source item, scores, categories and provenance are already
                # covered by the verified brief/snapshot digests above. Build
                # only deterministic educational context from those exact
                # fields; never infer price direction or trade authority.
                confidence = item.get("confidence")
                if (
                    isinstance(confidence, bool)
                    or not isinstance(confidence, (int, float))
                    or not math.isfinite(float(confidence))
                    or not 0 <= float(confidence) <= 1
                ):
                    raise ValueError("NEWS_INTERPRETATION_MISSING")
                context_material = brief.get("context")
                if not isinstance(context_material, dict):
                    context_material = snapshot.get("context")
                if not isinstance(context_material, dict):
                    raise ValueError("NEWS_INTERPRETATION_MISSING")
                caveats = item.get("caveats", [])
                reasons = item.get("reasons", [])
                if (
                    not isinstance(caveats, list)
                    or any(not isinstance(value, str) for value in caveats)
                    or not isinstance(reasons, list)
                    or any(not isinstance(value, str) for value in reasons)
                ):
                    raise ValueError("NEWS_INTERPRETATION_MISSING")
                interpretation = build_news_item_interpretation_v1(
                    title=item["title"],
                    context={key: str(context_material.get(key) or "") for key in ("market", "symbol", "venue", "timeframe")},
                    categories=categories,
                    directional_bias=str(item.get("directional_bias") or "mixed_or_unknown"),
                    impact=float(item["impact"]),
                    confidence=float(confidence),
                    freshness=item["freshness"],
                    caveats=caveats,
                    reasons=reasons,
                )
                interpretation_origin = "deterministic_derived_from_verified_snapshot"
            if not isinstance(interpretation, dict) or interpretation.get("schema_version") != "hes.news_item_interpretation.v1":
                raise ValueError("NEWS_INTERPRETATION_MISSING")
            localized = interpretation.get("localized")
            required_localized_fields = {
                "what_happened", "why_it_matters", "affected_market",
                "relevance_scope", "potential_effect", "transmission_channel",
                "time_horizon", "what_to_monitor", "educational_concept",
                "uncertainty", "disclaimer",
            }
            if not isinstance(localized, dict) or not {"fa", "en", "de", "fr"}.issubset(localized):
                raise ValueError("NEWS_INTERPRETATION_LOCALES_INCOMPLETE")
            required_labels = {
                "title", "what", "why", "market", "scope", "effect", "channel",
                "horizon", "monitor", "education", "uncertainty", "disclaimer",
            }
            for locale in ("fa", "en", "de", "fr"):
                rendered = localized.get(locale)
                if not isinstance(rendered, dict) or any(
                    not isinstance(rendered.get(field), str) or not rendered[field].strip()
                    for field in required_localized_fields
                ):
                    raise ValueError("NEWS_INTERPRETATION_CONTENT_INCOMPLETE:" + locale)
                labels = rendered.get("labels")
                if not isinstance(labels, dict) or any(
                    not isinstance(labels.get(key), str) or not labels[key].strip()
                    for key in required_labels
                ):
                    raise ValueError("NEWS_INTERPRETATION_LABELS_INCOMPLETE:" + locale)
            if interpretation.get("potential_effect") not in {"positive", "negative", "mixed_or_unknown"}:
                raise ValueError("NEWS_INTERPRETATION_EFFECT_INVALID")
            if interpretation.get("relevance_scope") not in {
                "direct_symbol_or_explicit_tag", "market_or_category_level", "unconfirmed_relevance",
            }:
                raise ValueError("NEWS_INTERPRETATION_RELEVANCE_SCOPE_INVALID")
            if interpretation.get("impact_level") not in {"low", "medium", "high"}:
                raise ValueError("NEWS_INTERPRETATION_IMPACT_LEVEL_INVALID")
            for score_key in ("impact_score", "confidence_score"):
                score = interpretation.get(score_key)
                if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(float(score)) or not 0 <= score <= 1:
                    raise ValueError("NEWS_INTERPRETATION_SCORE_INVALID:" + score_key)
            source_facts = interpretation.get("source_facts")
            if not isinstance(source_facts, dict) or source_facts.get("headline") != item.get("title"):
                raise ValueError("NEWS_INTERPRETATION_SOURCE_FACTS_INVALID")
            if interpretation.get("scores_are_probabilities") is not False:
                raise ValueError("NEWS_INTERPRETATION_SCORE_SEMANTICS_INVALID")
            mother_use = interpretation.get("mother_use")
            if (
                not isinstance(mother_use, dict)
                or mother_use.get("role") != "context_and_confirmation_only"
                or mother_use.get("news_alone_can_authorize_trade") is not False
                or mother_use.get("requires_independent_market_confirmation") is not True
            ):
                raise ValueError("NEWS_INTERPRETATION_AUTHORITY_INVALID")
            event_cluster_id = cluster_by_item.get(item_id)
            cluster_detail = cluster_details.get(event_cluster_id, {}) if event_cluster_id else {}
            selected.append({
                "item_id": item_id,
                "event_cluster_id": event_cluster_id,
                "corroboration_item_count": cluster_detail.get("item_count"),
                "corroboration_source_count": cluster_detail.get("source_count"),
                "title": item.get("title"),
                "source": item.get("source"),
                "published_at": item.get("published_at"),
                "freshness": item.get("freshness"),
                "impact": item.get("impact"),
                "relevance": item.get("relevance"),
                "directional_bias": item.get("directional_bias"),
                "categories": item.get("categories", []),
                "interpretation": interpretation,
                "interpretation_origin": interpretation_origin,
            })
        context = {
            "status": "READY",
            "coverage_status": str(monitor.get("source_profile_status") or "UNKNOWN"),
            "monitor_status": str(monitor.get("status")),
            "snapshot_sha256": snapshot_digest,
            "brief_sha256": brief_digest,
            "observed_at": stamp.astimezone(timezone.utc).isoformat(),
            "age_seconds": round(age_seconds, 1),
            "veto_flags": list(brief.get("veto_flags", [])) if isinstance(brief.get("veto_flags"), list) else [],
            "high_impact_event_clusters": list(cluster_details.values()),
            "findings": selected,
            "news_alone_can_authorize_trade": False,
        }
        context["context_sha256"] = _canonical_hash(context)
        return context
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError) as exc:
        return {
            "status": "BLOCKED",
            "reason_code": str(exc) if isinstance(exc, ValueError) and str(exc).startswith("NEWS_") else "NEWS_CONTEXT_UNAVAILABLE_OR_INVALID",
            "findings": [],
            "veto_flags": [],
            "news_alone_can_authorize_trade": False,
        }


def _read_paper_lifecycle_runtime_summary(
    *, data_root: str | Path, observed_at: datetime,
) -> dict[str, Any]:
    """Read the evaluator's existing Paper runtime report; never touch its ledger."""
    report_path = Path(data_root) / "data" / "forward" / "strategy_policy_v2_eval_report.json"
    try:
        for parent in (report_path, *report_path.parents):
            if parent.is_symlink():
                raise ValueError("PAPER_RUNTIME_REPORT_PATH_UNSAFE")
        if not report_path.exists() or not report_path.is_file():
            raise ValueError("PAPER_RUNTIME_REPORT_UNAVAILABLE")
        if report_path.stat().st_size > 2_000_000:
            raise ValueError("PAPER_RUNTIME_REPORT_TOO_LARGE")
        raw = report_path.read_bytes()
        if len(raw) > 2_000_000:
            raise ValueError("PAPER_RUNTIME_REPORT_TOO_LARGE")
        report = json.loads(raw.decode("utf-8"))
        if not isinstance(report, dict):
            raise ValueError("PAPER_RUNTIME_REPORT_INVALID")
        if report.get("schema") != "hes_strategy_policy_v2_forward_evaluation":
            raise ValueError("PAPER_RUNTIME_REPORT_SCHEMA_INVALID")
        if report.get("source") != SOURCE or report.get("symbol") != SYMBOL:
            raise ValueError("PAPER_RUNTIME_REPORT_SCOPE_MISMATCH")
        updated = datetime.fromisoformat(str(report.get("updated_at", "")).replace("Z", "+00:00"))
        if updated.tzinfo is None or updated.utcoffset() is None:
            raise ValueError("PAPER_RUNTIME_REPORT_TIMESTAMP_INVALID")
        age = (observed_at - updated.astimezone(timezone.utc)).total_seconds()
        if age < -30:
            raise ValueError("PAPER_RUNTIME_REPORT_FUTURE_DATED")
        runtime = report.get("paper_lifecycle_runtime")
        if not isinstance(runtime, dict):
            raise ValueError("PAPER_RUNTIME_EVIDENCE_MISSING")
        result_status = str(runtime.get("status") or "UNKNOWN")
        if runtime.get("execution_enabled") is not False or runtime.get("orders_placed") is not False:
            raise ValueError("PAPER_RUNTIME_SAFETY_FLAGS_INVALID")
        snapshot = runtime.get("snapshot")
        check = runtime.get("portfolio_check")
        if snapshot is not None and (
            not isinstance(snapshot, dict)
            or snapshot.get("status") not in ("VERIFIED", "BLOCKED")
        ):
            raise ValueError("PAPER_RUNTIME_SNAPSHOT_INVALID")
        if check is not None and (
            not isinstance(check, dict)
            or check.get("name") != "portfolio_exposure"
            or check.get("state") not in ("PASS", "FAIL", "UNKNOWN")
        ):
            raise ValueError("PAPER_RUNTIME_RISK_CHECK_INVALID")
        if check is not None:
            check_time = datetime.fromisoformat(str(check.get("observed_at", "")).replace("Z", "+00:00"))
            if check_time.tzinfo is None or check_time.utcoffset() is None:
                raise ValueError("PAPER_RUNTIME_RISK_CHECK_TIMESTAMP_INVALID")
            check_age = (observed_at - check_time.astimezone(timezone.utc)).total_seconds()
            if check_age < -30 or check_age > 900:
                raise ValueError("PAPER_RUNTIME_RISK_CHECK_STALE_OR_FUTURE")
        if result_status == "DISABLED" and (snapshot is not None or check is not None):
            raise ValueError("PAPER_RUNTIME_DISABLED_STATE_INCONSISTENT")
        if result_status in (
            "VERIFIED", "TRACKING", "PAPER_POSITION_OPENED",
            "PAPER_POSITION_CLOSED", "DAILY_CAP_REACHED", "BAR_CAPACITY_CONSUMED",
        ) and (not isinstance(snapshot, dict) or snapshot.get("status") != "VERIFIED"):
            raise ValueError("PAPER_RUNTIME_STATUS_SNAPSHOT_INCONSISTENT")
        positions = snapshot.get("open_positions", []) if isinstance(snapshot, dict) and snapshot.get("status") == "VERIFIED" else []
        if not isinstance(positions, list) or any(not isinstance(row, dict) for row in positions):
            raise ValueError("PAPER_RUNTIME_OPEN_POSITIONS_INVALID")
        if isinstance(snapshot, dict) and snapshot.get("status") == "VERIFIED" and snapshot.get("open_position_count") != len(positions):
            raise ValueError("PAPER_RUNTIME_OPEN_POSITION_COUNT_MISMATCH")
        if isinstance(snapshot, dict) and snapshot.get("status") != "VERIFIED":
            snapshot = None
        freshness = "STALE" if age > 900 else "FRESH"
        status = result_status if freshness == "FRESH" else "STALE"
        if result_status == "VERIFIED" and (check is None or check.get("state") != "PASS"):
            status = "UNKNOWN"
        return {
            "status": status,
            "runtime_status": result_status,
            "freshness_status": freshness,
            "age_seconds": round(age, 1),
            "updated_at": updated.astimezone(timezone.utc).isoformat(),
            "report_sha256": hashlib.sha256(raw).hexdigest(),
            "reason_codes": list(runtime.get("reason_codes", [])) if isinstance(runtime.get("reason_codes"), list) else [],
            "portfolio_check": check,
            "snapshot": snapshot,
            "entries_today": runtime.get("entries_today"),
            "max_entries_per_utc_day": runtime.get("max_entries_per_utc_day"),
            "lifecycle_results": list(runtime.get("lifecycle_results", []))[-5:]
                if isinstance(runtime.get("lifecycle_results"), list) else [],
            "execution_enabled": False,
            "orders_placed": False,
            "source": SOURCE,
            "symbol": SYMBOL,
            "timeframe": "15m",
        }
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("PAPER_") else "PAPER_RUNTIME_REPORT_UNAVAILABLE_OR_INVALID"
        return {
            "status": "UNKNOWN", "runtime_status": "UNKNOWN",
            "freshness_status": "UNVERIFIED", "reason_codes": [reason],
            "portfolio_check": None, "snapshot": None,
            "entries_today": None, "max_entries_per_utc_day": None,
            "lifecycle_results": [], "execution_enabled": False, "orders_placed": False,
        }


def read_mother_runtime_dashboard(
    *,
    data_root: str | Path = "/opt/hes-trade-agent",
    journal_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    observed = now or datetime.now(timezone.utc)
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise MotherRuntimeDashboardError("MOTHER_RUNTIME_CLOCK_NOT_TIMEZONE_AWARE")
    observed = observed.astimezone(timezone.utc)
    market = LiveMarketContextV1(data_root=data_root, observed_at=observed, journal_path=journal_path)

    # Load the canonical persisted market input once. Every specialist below
    # shares this memoized snapshot; no specialist makes a second REST request.
    try:
        market.load()
    except Exception:
        # The data-quality specialist will re-surface the failure as a blocked
        # stage; hashes remain valid so the independent witness can verify it.
        pass

    snapshot_sha = market.snapshot_sha256 or _canonical_hash({
        "source": SOURCE, "symbol": SYMBOL, "observed_at": observed.isoformat(),
    })
    registry = specialist_registry_v1()
    news_context = _load_news_context(observed_at=observed)
    evidence_sha = _canonical_hash({
        "snapshot_sha256": snapshot_sha,
        "news_context_sha256": news_context.get("context_sha256"),
        "news_snapshot_sha256": news_context.get("snapshot_sha256"),
        "news_brief_sha256": news_context.get("brief_sha256"),
        "specialist_registry": registry,
        "runtime_mode": "LIVE_DATA_RUNTIME_SPECIALISTS",
    })
    request_id = "hes-mother-live-" + observed.strftime("%Y%m%dT%H%M%S") + "-" + snapshot_sha[:16]
    context = {
        "scope": {"venue": "gateio", "product": "spot", "symbol": SYMBOL, "timeframe": "15m"},
        "observed_at": observed.isoformat(),
        "snapshot_sha256": snapshot_sha,
        "evidence_sha256": evidence_sha,
        "request_id": request_id,
        "news_context": news_context,
    }
    result = MotherOrchestratorV1(live_specialists_v1(market)).run(context)
    envelope = result.as_dict()
    witness = MotherAuditWitnessV1().verify(envelope)
    if not witness.verified:
        raise MotherRuntimeDashboardError("MOTHER_RUNTIME_WITNESS_REJECTED:" + "|".join(witness.reason_codes))

    summary = market.summary()
    stages = envelope["stages"]
    return {
        "schema": "hes.mother_runtime_dashboard.v1",
        "runtime_mode": "LIVE_DATA_RUNTIME_SPECIALISTS",
        "status": result.status,
        "decision": result.decision,
        "reason_codes": list(result.reason_codes),
        "trace_id": result.trace_id,
        "audit_sha256": result.audit_sha256,
        "source": SOURCE,
        "symbol": SYMBOL,
        "timeframe": "15m",
        "observed_at": observed.isoformat(),
        "request_id": request_id,
        "snapshot_sha256": snapshot_sha,
        "market_data_provenance": summary.get("market_data_provenance"),
        "market_regime": summary.get("market_regime", "UNKNOWN"),
        "strategy_proposal": summary.get("strategy_proposal"),
        "strategy_family_paper_lane": summary.get("strategy_family_paper_lane"),
        "mother_family_evaluation": summary.get("mother_family_evaluation"),
        "mother_family_arbitration": summary.get("mother_family_arbitration"),
        "precision_entry": summary.get("precision_entry"),
        "recovery_evidence": summary.get("recovery_evidence"),
        "paper_execution_gate": summary.get("paper_execution_gate"),
        "paper_lifecycle_runtime": _read_paper_lifecycle_runtime_summary(
            data_root=data_root, observed_at=observed,
        ),
        "sequence_validation": summary.get("sequence_validation"),
        "registered_specialists": registry,
        "executed_specialists": [row["agent"] for row in stages],
        "registered_count": len(registry),
        "executed_count": len(stages),
        "stages": stages,
        "consensus": result.consensus,
        "news_context": {
            "status": news_context.get("status"),
            "coverage_status": news_context.get("coverage_status", "UNKNOWN"),
            "context_sha256": news_context.get("context_sha256"),
            "snapshot_sha256": news_context.get("snapshot_sha256"),
            "brief_sha256": news_context.get("brief_sha256"),
            "age_seconds": news_context.get("age_seconds"),
            "veto_flags": list(news_context.get("veto_flags", [])),
            "finding_count": len(news_context.get("findings", [])),
            "reason_code": news_context.get("reason_code"),
            "news_alone_can_authorize_trade": False,
        },
        "witness": witness.as_dict(),
        "execution_authorized": False,
        "execution_enabled": False,
        "orders_placed": False,
        "journal_write": False,
        "outcomes_inferred": False,
        "external_llm_used": False,
    }
