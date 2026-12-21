"""Same-snapshot, independent strategy-family evaluation for Mother v1.

This adapter translates existing Indicator variants and the Range v2 research
engine into the immutable Mother Family Result Contract. It does not arbitrate,
confirm, approve risk, journal, or execute. Range v2 is called directly from
the witnessed candle snapshot; no Observer report is required.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from typing import Any, Mapping

from .universal_indicator_engine_v1 import OHLCVBar, build_snapshot
from .indicator_strategy_family_v1 import (
    FAMILY_ID as INDICATOR_FAMILY_ID,
    FAMILY_VERSION as INDICATOR_FAMILY_VERSION,
    evaluate_indicator_family,
    geometry as indicator_geometry,
)
from .range_strategy_engine_v2 import (
    FAMILY_ID as RANGE_FAMILY_ID,
    FAMILY_VERSION as RANGE_FAMILY_VERSION,
    CostModel,
    evaluate_range_strategy,
)
from .strategy_policy_v2 import POLICY_VERSION as TREND_POLICY_VERSION, evaluate as evaluate_trend_policy
from scripts.analyze_gateio_snapshot_v1 import snapshot as build_trend_policy_snapshot
from .strategy_family_router_v1 import (
    CANONICAL_SOURCE,
    CANONICAL_SYMBOL,
    SETUP_TIMEFRAME,
    TREND_BREAKOUT_V2,
    route_strategy_family,
)
from .mother_family_result_contract_v1 import build_family_result, validate_family_result

ENGINE_ID_INDICATOR = "indicator_strategy"
ENGINE_ID_RANGE = "range_strategy_engine_v2"
ENGINE_ID_TREND = "strategy_policy_v2"
TREND_VARIANT_ID = "mtf_confirmed_breakout"
ADAPTER_VERSION = "hes-mother-family-evaluation-adapter-v1.0.0"
TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
INDICATOR_VARIANTS = ("trend_confirmation", "momentum_breakout")


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                     allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


def _normalize_rows(rows: Any, timeframe: str, observed_at: datetime) -> list[OHLCVBar]:
    if not isinstance(rows, (list, tuple)) or len(rows) < 220:
        raise ValueError("FAMILY_INPUT_INSUFFICIENT_CLOSED_CANDLES:" + timeframe)
    seconds = TIMEFRAME_SECONDS[timeframe]
    bars: list[OHLCVBar] = []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("closed") is not True:
            raise ValueError("FAMILY_INPUT_CLOSED_CANDLES_REQUIRED:" + timeframe)
        try:
            opened = int(row["open_time"])
            closed = int(row["close_time"])
            values = [float(row[key]) for key in ("open", "high", "low", "close", "volume", "quote_volume")]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("FAMILY_INPUT_CANDLE_FIELDS_INVALID:" + timeframe) from exc
        op, high, low, close, volume, quote_volume = values
        if (closed != opened + seconds or not all(math.isfinite(v) for v in values)
                or min(op, high, low, close) <= 0 or volume < 0 or quote_volume < 0
                or high < max(op, close, low) or low > min(op, close, high)):
            raise ValueError("FAMILY_INPUT_CANDLE_OHLC_INVALID:" + timeframe)
        bars.append(OHLCVBar(opened, op, high, low, close, volume, quote_volume, True))
    if any(bars[i + 1].timestamp - bars[i].timestamp != seconds for i in range(len(bars) - 1)):
        raise ValueError("FAMILY_INPUT_GAP_OR_DUPLICATE:" + timeframe)
    if bars[-1].timestamp + seconds > int(observed_at.timestamp()):
        raise ValueError("FAMILY_INPUT_FUTURE_OR_OPEN_CANDLE:" + timeframe)
    if timeframe == SETUP_TIMEFRAME and bars[-1].timestamp + seconds != int(observed_at.timestamp()):
        raise ValueError("FAMILY_INPUT_NOT_BOUND_TO_LATEST_15M_CLOSE")
    return bars


def _regime_label(label: str) -> str:
    return {"BULLISH": "UPTREND", "BEARISH": "DOWNTREND"}.get(label, label)


def _result(*, family_id: str, family_version: str, engine_id: str, engine_version: str,
            variant_id: str, parent_family_id: str | None, observed_at: datetime,
            manifest_sha256: str, regime: str, state: str, direction: str,
            first_failure_gate: str, reason_codes: list[str], evidence: Mapping[str, Any],
            geometry: Mapping[str, Any] | None = None) -> dict[str, Any]:
    result = build_family_result(
        family_id=family_id, family_version=family_version,
        engine_id=engine_id, engine_version=engine_version,
        variant_id=variant_id, parent_family_id=parent_family_id,
        source=CANONICAL_SOURCE, symbol=CANONICAL_SYMBOL, timeframe=SETUP_TIMEFRAME,
        regime=regime, observed_at=observed_at, input_manifest_sha256=manifest_sha256,
        state=state, direction=direction, first_failure_gate=first_failure_gate,
        reason_codes=reason_codes, evidence=evidence, geometry=geometry,
    )
    valid, error = validate_family_result(result)
    if not valid:
        raise ValueError("FAMILY_RESULT_CONTRACT_REJECTED:" + str(error))
    return result


def family_input_manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Return the canonical digest for a previously built family input manifest."""
    if not isinstance(manifest, Mapping):
        raise ValueError("FAMILY_INPUT_MANIFEST_MAPPING_REQUIRED")
    return _canonical_sha256(manifest)


def build_family_input_manifest(
    *, data: Mapping[str, Any], observed_at: datetime,
) -> tuple[dict[str, Any], str, dict[str, list[OHLCVBar]]]:
    """Normalize one canonical closed-candle snapshot and build its shared manifest."""
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("FAMILY_OBSERVED_AT_MUST_BE_TIMEZONE_AWARE")
    observed = observed_at.astimezone(timezone.utc)
    if not isinstance(data, Mapping) or data.get("source") != CANONICAL_SOURCE or data.get("symbol") != CANONICAL_SYMBOL:
        raise ValueError("FAMILY_INPUT_CANONICAL_SCOPE_REQUIRED")
    timeframe_rows = data.get("timeframes")
    if not isinstance(timeframe_rows, Mapping):
        raise ValueError("FAMILY_TIMEFRAME_SNAPSHOT_REQUIRED")
    bars = {
        tf: _normalize_rows(timeframe_rows.get(tf), tf, observed)
        for tf in ("15m", "1h", "4h")
    }
    manifest = {
        "adapter_version": ADAPTER_VERSION,
        "source": CANONICAL_SOURCE,
        "symbol": CANONICAL_SYMBOL,
        "observed_at": observed.isoformat(),
        "timeframes": {
            tf: [{
                "timestamp": b.timestamp, "open": b.open, "high": b.high,
                "low": b.low, "close": b.close, "volume": b.volume,
                "quote_volume": b.quote_volume, "closed": b.closed,
            } for b in rows]
            for tf, rows in bars.items()
        },
    }
    return manifest, _canonical_sha256(manifest), bars


def evaluate_mother_family_results(
    *, data: Mapping[str, Any], observed_at: datetime, structure: Mapping[str, Any],
    cost_model: CostModel,
) -> dict[str, Any]:
    """Evaluate Trend/Indicator variants and Range v2 on one immutable candle set.

    The cost model is explicit and carried into evidence. Unverified cost inputs
    remain unverified and cannot be treated as performance-eligible evidence.
    """
    if not isinstance(structure, Mapping) or not structure:
        raise ValueError("FAMILY_MARKET_STRUCTURE_EVIDENCE_REQUIRED")
    if not isinstance(cost_model, CostModel):
        raise ValueError("FAMILY_COST_MODEL_REQUIRED")
    manifest, manifest_sha, bars = build_family_input_manifest(
        data=data, observed_at=observed_at,
    )
    observed = observed_at.astimezone(timezone.utc)
    timeframe_rows = data["timeframes"]
    snapshots = {
        tf: build_snapshot(
            rows, venue="gateio", market="spot", symbol=CANONICAL_SYMBOL,
            timeframe=tf, volume_semantics_qualified=True,
        )
        for tf, rows in bars.items()
    }
    regimes = {tf: _regime_label(snapshot.regime.label) for tf, snapshot in snapshots.items()}
    regime = regimes["15m"]
    close = bars["15m"][-1].close
    evidence_base = {
        "adapter_version": ADAPTER_VERSION,
        "input_manifest": manifest,
        "market_structure": dict(structure),
        "snapshot_regimes": regimes,
        "snapshot_metadata": {
            tf: {"engine_version": snap.engine_version, "as_of": snap.as_of,
                 "candle_count": snap.candle_count, "data_status": snap.data_status}
            for tf, snap in snapshots.items()
        },
        "authority": {
            "mother_decision_authority": False, "confirmation_approved": False,
            "risk_approved": False, "execution_enabled": False, "orders_placed": False,
        },
    }

    route = route_strategy_family(
        source=CANONICAL_SOURCE, symbol=CANONICAL_SYMBOL,
        timeframe=SETUP_TIMEFRAME, regime=regime,
    )
    if route.family_id != TREND_BREAKOUT_V2.family_id:
        trend_route_reason = "TREND_POLICY_NOT_ROUTABLE_IN_CURRENT_REGIME"
    else:
        trend_route_reason = None

    indicator_candidates = evaluate_indicator_family(
        snapshots["15m"], snapshots["1h"], snapshots["4h"], close=close,
    )
    results: list[dict[str, Any]] = []

    # The canonical Trend Breakout policy is a distinct producing engine.
    # Do not relabel Indicator variants as Trend engine output.
    trend_features = {
        tf: build_trend_policy_snapshot(tf, list(timeframe_rows[tf]))
        for tf in ("15m", "1h", "4h")
    }
    trend_proposal = evaluate_trend_policy(trend_features)
    trend_route = route_strategy_family(
        source=CANONICAL_SOURCE, symbol=CANONICAL_SYMBOL,
        timeframe=SETUP_TIMEFRAME, regime=regime,
    )
    trend_family_id = TREND_BREAKOUT_V2.family_id
    trend_family_version = TREND_BREAKOUT_V2.version
    trend_engine_emitted = trend_proposal.decision in ("LONG", "SHORT") and trend_proposal.direction in ("LONG", "SHORT")
    trend_route_eligible = trend_route.family_id == trend_family_id
    trend_evidence = {
        **evidence_base,
        "producing_engine": {
            "family_id": trend_family_id,
            "family_version": trend_family_version,
            "engine_id": ENGINE_ID_TREND,
            "engine_version": TREND_POLICY_VERSION,
            "variant_id": TREND_VARIANT_ID,
        },
        "strategy_policy_output": trend_proposal.as_dict(),
        "parent_policy_route": trend_route.as_dict(),
        "engine_emitted_candidate": trend_engine_emitted,
        "candidate_generation_authorized": False,
        "research_only": False,
        "cost_model_verified": cost_model.verified,
        "performance_eligible": False,
    }
    trend_direction = trend_proposal.direction
    trend_geometry = None
    if trend_engine_emitted:
        trend_geometry = {
            "entry": trend_proposal.entry,
            "stop_loss": trend_proposal.stop_loss,
            "take_profit": trend_proposal.take_profit,
            "rr": trend_proposal.rr,
        }
    valid_trend_geometry = (
        isinstance(trend_geometry, Mapping)
        and all(isinstance(value, (int, float)) and math.isfinite(float(value))
                for value in trend_geometry.values())
    )
    if trend_engine_emitted and not trend_route_eligible:
        trend_state = "NO_TRADE"
        trend_failure_gate = "REGIME"
        trend_reasons = ["TREND_POLICY_NOT_ROUTABLE_IN_CURRENT_REGIME"]
    elif trend_engine_emitted and valid_trend_geometry:
        trend_state = "CANDIDATE"
        trend_failure_gate = "NONE"
        trend_reasons = list(trend_proposal.reasons) or ["TREND_POLICY_CANDIDATE"]
    else:
        trend_state = "NO_TRADE"
        failed_checks = [name for name, state in trend_proposal.checks.items() if state != "PASS"]
        first_failed = failed_checks[0] if failed_checks else "geometry"
        trend_failure_gate = (
            "DATA_QUALITY" if first_failed == "data"
            else "REGIME" if first_failed == "htf_trend"
            else "SETUP" if first_failed == "closed_breakout"
            else "POLICY"
        )
        trend_reasons = list(trend_proposal.reasons) or ["TREND_POLICY_NO_CANDIDATE"]
    results.append(_result(
        family_id=trend_family_id, family_version=trend_family_version,
        engine_id=ENGINE_ID_TREND, engine_version=TREND_POLICY_VERSION,
        variant_id=TREND_VARIANT_ID, parent_family_id=trend_family_id,
        observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
        state=trend_state,
        direction=trend_direction if trend_state == "CANDIDATE" else "NONE",
        first_failure_gate=trend_failure_gate, reason_codes=trend_reasons,
        evidence=trend_evidence,
        geometry=trend_geometry if trend_state == "CANDIDATE" else None,
    ))

    variant_counts = {variant: sum(1 for item in indicator_candidates if item.variant_id == variant)
                      for variant in INDICATOR_VARIANTS}
    if any(count > 1 for count in variant_counts.values()):
        raise ValueError("DUPLICATE_INDICATOR_VARIANT_OUTPUT")
    for variant in INDICATOR_VARIANTS:
        candidate = next((item for item in indicator_candidates if item.variant_id == variant), None)
        variant_evidence = {
            **evidence_base,
            "producing_engine": {
                "family_id": INDICATOR_FAMILY_ID, "family_version": INDICATOR_FAMILY_VERSION,
                "engine_id": ENGINE_ID_INDICATOR, "variant_id": variant,
            },
            "variant_output_count": variant_counts[variant],
            "parent_policy_route": route.as_dict(),
            "parent_policy_version": route.family_version,
        }
        if candidate is not None and trend_route_reason:
            candidate = None
            variant_evidence["engine_emitted_candidate"] = True
            variant_evidence["candidate_rejected_by_route"] = True
        if candidate is None:
            gate = "REGIME" if regime in ("UNKNOWN", "TRANSITION") or trend_route_reason else "SETUP"
            reason = trend_route_reason or "NO_VARIANT_CANDIDATE_EMITTED"
            results.append(_result(
                family_id=INDICATOR_FAMILY_ID, family_version=INDICATOR_FAMILY_VERSION,
                engine_id=ENGINE_ID_INDICATOR, engine_version=INDICATOR_FAMILY_VERSION,
                variant_id=variant, parent_family_id=TREND_BREAKOUT_V2.family_id,
                observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
                state="NO_TRADE", direction="NONE", first_failure_gate=gate,
                reason_codes=[reason],
                evidence={**variant_evidence,
                          "engine_emitted_candidate": variant_counts[variant] > 0,
                          "candidate_generation_authorized": False},
            ))
            continue
        geometry = indicator_geometry(candidate, close)
        if geometry is None:
            results.append(_result(
                family_id=INDICATOR_FAMILY_ID, family_version=INDICATOR_FAMILY_VERSION,
                engine_id=ENGINE_ID_INDICATOR, engine_version=INDICATOR_FAMILY_VERSION,
                variant_id=variant, parent_family_id=TREND_BREAKOUT_V2.family_id,
                observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
                state="NO_TRADE", direction="NONE", first_failure_gate="POLICY",
                reason_codes=["INDICATOR_CANDIDATE_GEOMETRY_INVALID"],
                evidence={**variant_evidence, "engine_emitted_candidate": True,
                          "candidate_direction": candidate.direction,
                          "feature_snapshot": dict(candidate.feature_snapshot)},
            ))
            continue
        results.append(_result(
            family_id=INDICATOR_FAMILY_ID, family_version=INDICATOR_FAMILY_VERSION,
            engine_id=ENGINE_ID_INDICATOR, engine_version=INDICATOR_FAMILY_VERSION,
            variant_id=variant, parent_family_id=TREND_BREAKOUT_V2.family_id,
            observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
            state="CANDIDATE", direction=candidate.direction, first_failure_gate="NONE",
            reason_codes=list(candidate.reason_codes),
            evidence={**variant_evidence, "engine_emitted_candidate": True,
                      "candidate_observed_at": candidate.observed_at,
                      "feature_snapshot": dict(candidate.feature_snapshot),
                      "research_only": candidate.research_only,
                      "candidate_generation_authorized": candidate.candidate_generation_authorized},
            geometry=geometry,
        ))

    range_candidate = evaluate_range_strategy(
        source=CANONICAL_SOURCE, symbol=CANONICAL_SYMBOL, timeframe=SETUP_TIMEFRAME,
        observed_at=observed, bars_15m=bars["15m"], bars_1h=bars["1h"], bars_4h=bars["4h"],
        cost_model=cost_model,
    )
    range_evidence = {
        **evidence_base,
        "producing_engine": {
            "family_id": RANGE_FAMILY_ID, "family_version": RANGE_FAMILY_VERSION,
            "engine_id": ENGINE_ID_RANGE, "policy_id": range_candidate.policy_id,
            "policy_version": range_candidate.policy_version,
        },
        "range_engine_output": range_candidate.as_dict(),
        "cost_model": {
            "model_id": cost_model.model_id,
            "round_trip_cost_fraction": cost_model.round_trip_cost_fraction,
            "verified": cost_model.verified,
        },
        "performance_eligible": False,
    }
    if range_candidate.state == "RESEARCH_CANDIDATE":
        range_geometry = {
            "entry": range_candidate.entry_reference,
            "stop_loss": range_candidate.stop_loss,
            "take_profit": range_candidate.take_profit,
            "rr": range_candidate.gross_rr,
        }
        results.append(_result(
            family_id=RANGE_FAMILY_ID, family_version=RANGE_FAMILY_VERSION,
            engine_id=ENGINE_ID_RANGE, engine_version=RANGE_FAMILY_VERSION,
            variant_id=range_candidate.policy_id, parent_family_id=RANGE_FAMILY_ID,
            observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
            state="CANDIDATE", direction=range_candidate.direction,
            first_failure_gate="NONE", reason_codes=list(range_candidate.reason_codes),
            evidence={**range_evidence, "research_only": True,
                      "cost_model_verified": range_candidate.cost_model_verified,
                      "candidate_generation_authorized": False},
            geometry=range_geometry,
        ))
    else:
        results.append(_result(
            family_id=RANGE_FAMILY_ID, family_version=RANGE_FAMILY_VERSION,
            engine_id=ENGINE_ID_RANGE, engine_version=RANGE_FAMILY_VERSION,
            variant_id=range_candidate.policy_id, parent_family_id=RANGE_FAMILY_ID,
            observed_at=observed, manifest_sha256=manifest_sha, regime=regime,
            state="NO_TRADE", direction="NONE", first_failure_gate="COST"
            if "COST" in " ".join(range_candidate.reason_codes) else "SETUP",
            reason_codes=list(range_candidate.reason_codes),
            evidence={**range_evidence, "research_only": True,
                      "candidate_generation_authorized": False},
        ))

    return {
        "schema": "hes_mother_family_evaluation_batch_v1",
        "adapter_version": ADAPTER_VERSION,
        "source": CANONICAL_SOURCE, "symbol": CANONICAL_SYMBOL,
        "timeframe": SETUP_TIMEFRAME, "observed_at": observed.isoformat(),
        "input_manifest_sha256": manifest_sha,
        "family_result_count": len(results),
        "family_results": results,
        "excluded_legacy_variants": {
            "indicator_strategy.range_mean_reversion": "NOT_PROMOTED; distinct from Range v2",
        },
        "mother_arbitration_required": True,
        "confirmation_required": True,
        "risk_gate_required": True,
        "execution_enabled": False,
        "orders_placed": False,
    }
