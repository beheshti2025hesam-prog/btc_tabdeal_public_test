"""Forward-only strategy-family shadow lane. Paper candidates only; never authorizes orders."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from datetime import datetime, timezone
from typing import Any, Mapping

from .global_market_data_reader_v1 import MarketDataRejected
from .universal_indicator_engine_v1 import build_snapshot
from .indicator_strategy_family_v1 import evaluate_indicator_family, geometry
from .strategy_gate_pipeline_v1 import evaluate_confirmation_evidence, evaluate_risk_evidence
from .strategy_family_router_v1 import route_strategy_family
from .range_research_observer_v1 import build_range_observation_id

LANE_VERSION = "hes-strategy-family-paper-lane-v1.1.0"
SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
TIMEFRAMES = ("15m", "1h", "4h")
_NEWS_VETOES = {
    "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION", "NEWS_TIMESTAMP_SUSPECT",
    "NEWS_TIMESTAMP_INVALID", "NEWS_TIMESTAMP_UNVERIFIED", "NEWS_SOURCE_UNVERIFIED",
    "NEWS_SOURCE_COVERAGE_INCOMPLETE", "NEWS_CONTEXT_NOT_READY",
}


@dataclass(frozen=True)
class _FamilyProposal:
    policy_version: str
    decision: str
    direction: str
    quality_score: float | None
    entry: float
    stop_loss: float
    take_profit: float
    rr: float
    reasons: tuple[str, ...]
    checks: Mapping[str, str]
    execution_enabled: bool = False
    orders_placed: bool = False

    def as_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["reasons"] = list(self.reasons)
        return value


def _hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
    return sha256(raw).hexdigest()


def _normalized_rows(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("closed") is not True:
            raise MarketDataRejected("FAMILY_LANE_REQUIRES_CLOSED_CANDLES")
        try:
            item = {
                "timestamp": int(row["open_time"]),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row["volume"]), "quote_volume": float(row["quote_volume"]),
                "closed": True,
            }
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise MarketDataRejected("FAMILY_LANE_INVALID_CANDLE_FIELDS") from exc
        if not all(v > 0 for k, v in item.items() if k in ("open", "high", "low", "close")):
            raise MarketDataRejected("FAMILY_LANE_INVALID_OHLC")
        if item["volume"] < 0 or item["quote_volume"] < 0:
            raise MarketDataRejected("FAMILY_LANE_INVALID_VOLUME")
        out.append(item)
    if len(out) < 220:
        raise MarketDataRejected("FAMILY_LANE_INSUFFICIENT_CLOSED_CANDLES")
    return out


def _regime_consensus(indicator_regimes: Mapping[str, str], structure: Mapping[str, Any], direction: str) -> dict[str, Any]:
    expected_indicator = "BULLISH" if direction == "LONG" else "BEARISH" if direction == "SHORT" else None
    expected_structure = "UPTREND" if direction == "LONG" else "DOWNTREND" if direction == "SHORT" else None
    if expected_indicator is None:
        return {"status": "UNKNOWN", "direction": direction, "indicator_regimes": dict(indicator_regimes),
                "structure_regime": structure.get("regime"), "reason_codes": ["DIRECTION_NOT_RESOLVED"]}
    if structure.get("status") != "OBSERVED" or structure.get("regime") in (None, "UNKNOWN"):
        return {"status": "UNKNOWN", "direction": direction, "indicator_regimes": dict(indicator_regimes),
                "structure_regime": structure.get("regime"), "reason_codes": ["MARKET_STRUCTURE_REGIME_UNAVAILABLE"]}
    if any(indicator_regimes.get(tf) != expected_indicator for tf in TIMEFRAMES):
        return {"status": "CONFLICT", "direction": direction, "indicator_regimes": dict(indicator_regimes),
                "structure_regime": structure.get("regime"), "reason_codes": ["MULTI_TIMEFRAME_REGIME_DISAGREEMENT"]}
    if structure.get("regime") != expected_structure:
        return {"status": "CONFLICT", "direction": direction, "indicator_regimes": dict(indicator_regimes),
                "structure_regime": structure.get("regime"), "reason_codes": ["STRUCTURE_INDICATOR_REGIME_DISAGREEMENT"]}
    return {"status": "ALIGNED", "direction": direction, "indicator_regimes": dict(indicator_regimes),
            "structure_regime": structure.get("regime"), "reason_codes": []}


def _no_candidate_diagnostics(
    indicator_regimes: Mapping[str, str], structure: Mapping[str, Any],
) -> list[str]:
    """Explain an empty Trend lane without inventing a direction or authority."""
    regime_15m = indicator_regimes.get("15m", "UNKNOWN")
    regime_1h = indicator_regimes.get("1h", "UNKNOWN")
    regime_4h = indicator_regimes.get("4h", "UNKNOWN")
    directional = {"BULLISH", "BEARISH"}
    reasons: list[str] = []
    if regime_15m == "RANGE":
        reasons.append("RANGE_FAMILY_RESEARCH_ONLY_NOT_PROMOTED")
    elif regime_15m not in directional:
        reasons.append("15M_REGIME_NOT_DIRECTIONAL")
    if regime_1h != regime_15m or regime_4h != regime_15m:
        reasons.append("MULTI_TIMEFRAME_REGIME_DISAGREEMENT")
    structure_regime = structure.get("regime")
    if structure.get("status") != "OBSERVED":
        reasons.append("MARKET_STRUCTURE_REGIME_UNAVAILABLE")
    elif structure_regime in (None, "UNKNOWN"):
        reasons.append("MARKET_STRUCTURE_REGIME_UNCLASSIFIED")
        evidence = structure.get("regime_evidence")
        policy_reasons = evidence.get("reason_codes", []) if isinstance(evidence, Mapping) else []
        reasons.extend(code for code in policy_reasons if isinstance(code, str) and code)
        if not policy_reasons:
            reasons.append("MARKET_STRUCTURE_REGIME_UNKNOWN")
    elif regime_15m in directional:
        expected_structure = {"BULLISH": "UPTREND", "BEARISH": "DOWNTREND"}[regime_15m]
        if structure_regime != expected_structure:
            reasons.append("STRUCTURE_INDICATOR_REGIME_DISAGREEMENT")
    elif regime_15m == "RANGE" and structure_regime != "RANGE":
        reasons.append("STRUCTURE_INDICATOR_REGIME_DISAGREEMENT")
    if not reasons:
        reasons.append("NO_TREND_FAMILY_SETUP")
    return list(dict.fromkeys(reasons))


def evaluate_strategy_family_paper_lane(
    *, data: Mapping[str, Any], structure: Mapping[str, Any], observed_at: datetime,
    precision_entry_1m: Mapping[str, Any], news_context: Mapping[str, Any] | None = None,
    range_research_observation: Mapping[str, Any] | None = None,
    input_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Generate and independently gate shadow candidates from the canonical market snapshot."""
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("FAMILY_LANE_OBSERVED_AT_MUST_BE_TIMEZONE_AWARE")
    observed_at = observed_at.astimezone(timezone.utc)
    if input_manifest_sha256 is not None and (
        not isinstance(input_manifest_sha256, str) or len(input_manifest_sha256) != 64
        or any(char not in "0123456789abcdef" for char in input_manifest_sha256)
    ):
        return _blocked("FAMILY_LANE_INPUT_MANIFEST_INVALID")
    if data.get("source") != SOURCE or data.get("symbol") != SYMBOL:
        return _blocked("NON_CANONICAL_MARKET_IDENTITY")
    rows_by_tf = data.get("timeframes")
    if not isinstance(rows_by_tf, Mapping) or any(tf not in rows_by_tf for tf in TIMEFRAMES):
        return _blocked("REQUIRED_TIMEFRAMES_MISSING")

    try:
        snapshots = {
            tf: build_snapshot(
                _normalized_rows(list(rows_by_tf[tf])), venue="gateio", market="spot",
                symbol=SYMBOL, timeframe=tf, volume_semantics_qualified=True,
            )
            for tf in TIMEFRAMES
        }
    except (MarketDataRejected, TypeError, ValueError) as exc:
        return _blocked(str(exc)[:128])

    indicator_regimes = {tf: snapshots[tf].regime.label for tf in TIMEFRAMES}
    last_close = float(rows_by_tf["15m"][-1]["close"])
    indicator_candidates = evaluate_indicator_family(
        snapshots["15m"], snapshots["1h"], snapshots["4h"], close=last_close,
    )
    # The legacy indicator-family range variant is not the accepted Range v2
    # contract. Never promote it into the Mother candidate path.
    candidates = [c for c in indicator_candidates if c.variant_id in ("trend_confirmation", "momentum_breakout")]
    observation = (
        dict(range_research_observation)
        if isinstance(range_research_observation, Mapping) else {}
    )
    observation_verified = False
    try:
        observation_time = datetime.fromisoformat(
            str(observation.get("observed_at", "")).replace("Z", "+00:00")
        )
        expected_close = int(rows_by_tf["15m"][-1]["close_time"])
        input_hashes = observation.get("input_window_sha256")
        input_counts = observation.get("input_window_candles")
        expected_observation_id = build_range_observation_id(
            policy_version=str(observation.get("policy_version", "")),
            observed_at=observation_time.astimezone(timezone.utc).isoformat(),
            input_window_sha256=input_hashes,
        ) if isinstance(input_hashes, Mapping) else None
        observation_verified = (
            observation.get("schema") == "hes_range_research_observation_v1"
            and observation.get("observer_status") == "VERIFIED"
            and observation.get("observation_id") == expected_observation_id
            and observation.get("family_id") == "range_mean_reversion"
            and observation.get("family_version") == "hes-range-mean-reversion-v2.0.0-research"
            and observation.get("policy_id") == "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2"
            and observation.get("policy_version") == "2.0.0-research"
            and observation.get("source") == SOURCE
            and observation.get("symbol") == SYMBOL
            and observation.get("timeframe") == "15m"
            and observation_time.tzinfo is not None
            and observation_time.utcoffset() is not None
            and int(observation_time.timestamp()) == expected_close
            and isinstance(input_hashes, Mapping)
            and set(input_hashes) == {"15m", "1h", "4h"}
            and all(
                isinstance(input_hashes.get(tf), str)
                and len(input_hashes[tf]) == 64
                and all(char in "0123456789abcdef" for char in input_hashes[tf])
                for tf in ("15m", "1h", "4h")
            )
            and observation.get("state") in ("NO_CANDIDATE", "RESEARCH_CANDIDATE")
            and (
                (observation.get("state") == "NO_CANDIDATE" and observation.get("direction") == "NONE")
                or (observation.get("state") == "RESEARCH_CANDIDATE" and observation.get("direction") in ("LONG", "SHORT"))
            )
            and isinstance(observation.get("reason_codes"), list)
            and bool(observation.get("reason_codes"))
            and all(isinstance(code, str) and code for code in observation.get("reason_codes", []))
            and isinstance(observation.get("feature_snapshot"), Mapping)
            and all(
                not isinstance(value, bool)
                and isinstance(value, (str, int, float))
                and (not isinstance(value, float) or math.isfinite(value))
                for value in observation.get("feature_snapshot", {}).values()
            )
            and isinstance(input_counts, Mapping)
            and all(
                isinstance(input_counts.get(tf), int)
                and not isinstance(input_counts.get(tf), bool)
                and input_counts.get(tf) >= 220
                for tf in ("15m", "1h", "4h")
            )
            and observation.get("research_only") is True
            and observation.get("cost_model_verified") is False
            and all(observation.get(key) is False for key in (
                "candidate_generation_authorized", "confirmation_approved",
                "risk_approved", "execution_enabled", "orders_placed",
            ))
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        observation_verified = False
    if observation_verified:
        observation_state = observation.get("state")
        range_status = (
            "RESEARCH_CANDIDATE_OBSERVED"
            if observation_state == "RESEARCH_CANDIDATE"
            else "NO_SETUP_ON_LATEST_WINDOW"
        )
        range_reasons = list(observation.get("reason_codes", []))
    else:
        range_status = "OBSERVER_UNAVAILABLE"
        range_reasons = list(observation.get("reason_codes", []))
        if not range_reasons:
            range_reasons = ["RANGE_RESEARCH_OBSERVER_UNAVAILABLE"]
    range_research = {
        "status": range_status,
        "reason_codes": range_reasons,
        "legacy_indicator_variant_observed": any(c.variant_id == "range_mean_reversion" for c in indicator_candidates),
        "observation": observation if observation_verified else {
            "schema": "hes_range_research_observation_v1",
            "observer_status": "BLOCKED",
            "reason_codes": range_reasons,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        },
        "candidate_generation_authorized": False,
        "paper_candidate_generation_authorized": False,
        "decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    news = news_context if isinstance(news_context, Mapping) else {}
    news_status = str(news.get("status") or "BLOCKED")
    supplied_vetoes = news.get("veto_flags", [])
    vetoes = sorted(set(x for x in supplied_vetoes if isinstance(x, str) and x in _NEWS_VETOES)) if isinstance(supplied_vetoes, (list, tuple)) else []
    if news_status != "READY":
        vetoes = sorted(set((*vetoes, "NEWS_CONTEXT_NOT_READY")))

    rows = []
    consensus_blocks: list[str] = []
    router_blocks: list[str] = []
    for candidate in candidates:
        risk_geometry = geometry(candidate, last_close)
        if risk_geometry is None:
            continue
        route_regime = {"BULLISH": "UPTREND", "BEARISH": "DOWNTREND"}.get(candidate.regime, candidate.regime)
        parent_family = (
            "range_mean_reversion" if candidate.variant_id == "range_mean_reversion"
            else "trend_breakout"
        )
        route_result = route_strategy_family(
            source=SOURCE, symbol=SYMBOL, timeframe="15m", regime=route_regime,
            purpose="PAPER_SHADOW",
        )
        route = route_result.as_dict()
        if (route_result.family_id != parent_family
                or route_result.paper_candidate_generation_authorized is not True
                or route_result.candidate_generation_authorized is not False):
            router_blocks.extend(route_result.reason_codes or ("PAPER_ROUTER_AUTHORITY_MISSING",))
            continue
        consensus = _regime_consensus(indicator_regimes, structure, candidate.direction)
        if consensus["status"] != "ALIGNED":
            consensus_blocks.extend(consensus["reason_codes"])
            continue
        proposal = _FamilyProposal(
            policy_version=candidate.family_version,
            decision=candidate.direction, direction=candidate.direction,
            # No calibrated family-lane quality model exists; do not fabricate a score.
            quality_score=None, entry=risk_geometry["entry"],
            stop_loss=risk_geometry["stop_loss"], take_profit=risk_geometry["take_profit"],
            rr=risk_geometry["rr"], reasons=tuple(candidate.reason_codes),
            checks={"indicator_family": "PASS", "htf_alignment": "PASS", "closed_candles": "PASS"},
        )
        confirmation_bundle = evaluate_confirmation_evidence(
            proposal=proposal, structure=structure, source=SOURCE, symbol=SYMBOL,
            observed_at=observed_at,
        )
        base_confirmation = confirmation_bundle["confirmation"]
        confirmation_state = base_confirmation.state
        confirmation_reasons = list(base_confirmation.reason_codes)
        if vetoes:
            confirmation_state = "UNCONFIRMED"
            confirmation_reasons = list(dict.fromkeys((*confirmation_reasons, *vetoes)))
        # Risk is evaluated with the news-vetoed confirmation, never the pre-veto state.
        risk_confirmation = type("RiskConfirmation", (), {
            "state": confirmation_state,
            "reason_codes": tuple(confirmation_reasons),
        })()
        risk_bundle = evaluate_risk_evidence(
            proposal=proposal, confirmation=risk_confirmation, observed_at=observed_at,
        )
        precision_ready = precision_entry_1m.get("status") == "READY"
        if vetoes:
            status = "BLOCKED_NEWS_VETO"
        elif confirmation_state not in ("CONFIRMED_LONG", "CONFIRMED_SHORT"):
            status = "BLOCKED_CONFIRMATION"
        elif risk_bundle["risk"].state != "RISK_APPROVED":
            status = "BLOCKED_RISK"
        elif not precision_ready:
            status = "WAITING_FOR_1M_PRECISION"
        else:
            status = "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
        event_id = "family-paper:" + _hash({
            "source": SOURCE, "symbol": SYMBOL, "timeframe": "15m",
            "observed_at": candidate.observed_at, "variant": candidate.variant_id,
            "direction": candidate.direction, "version": candidate.family_version,
            "router_version": route.get("router_version"), "regime_consensus": consensus,
        })[:32]
        rows.append({
            "schema": "hes_strategy_family_paper_candidate_v1",
            "event_id": event_id,
            "lane_version": LANE_VERSION,
            "status": status,
            "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
            "live_activation_state": route.get("activation_state"),
            "family_id": candidate.family_id,
            "family_version": candidate.family_version,
            "source_engine_research_only": bool(getattr(candidate, "research_only", False)),
            "source_engine_candidate_generation_authorized": bool(
                getattr(candidate, "candidate_generation_authorized", False)
            ),
            "parent_family_id": parent_family,
            "variant_id": candidate.variant_id,
            "direction": candidate.direction,
            "market_regime": candidate.regime,
            "indicator_regimes": indicator_regimes,
            "source": SOURCE, "symbol": SYMBOL, "setup_timeframe": "15m",
            "precision_timeframe": "1m", "observed_at": observed_at.isoformat(),
            "candidate_observed_at": candidate.observed_at,
            "reference_price": risk_geometry["entry"],
            "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
            "stop_loss": risk_geometry["stop_loss"],
            "take_profit": risk_geometry["take_profit"], "rr": risk_geometry["rr"],
            "reason_codes": list(candidate.reason_codes),
            "strategy_family_route": route,
            "regime_consensus": consensus,
            "confirmation": {
                "state": confirmation_state, "reason_codes": confirmation_reasons,
                "passed_count": base_confirmation.passed_count,
                "required_count": base_confirmation.required_count,
                "checks": [
                    {"name": c.name, "state": c.state, "evidence_ref": c.evidence_ref}
                    for c in base_confirmation.checks
                ],
            },
            "risk": {
                "state": risk_bundle["risk"].state,
                "reason_codes": list(risk_bundle["risk"].reason_codes),
                "checks": [
                    {"name": c.name, "state": c.state, "evidence_ref": c.evidence_ref}
                    for c in risk_bundle["risk"].checks
                ],
                "simulation_only": True,
                "sizing": ({"approved": risk_bundle["sizing"].approved,
                            "quantity": risk_bundle["sizing"].quantity,
                            "notional_usdt": risk_bundle["sizing"].notional,
                            "risk_budget_usdt": risk_bundle["sizing"].risk_budget}
                           if risk_bundle["sizing"] else None),
            },
            "news_context_status": news_status, "news_veto_flags": vetoes,
            "precision_entry_1m_ready": precision_ready,
            **({"input_manifest_sha256": input_manifest_sha256} if input_manifest_sha256 is not None else {}),
            "paper_candidate_generation_authorized": True,
            "decision_authority": False, "risk_gate_bypass": False,
            "execution_enabled": False, "orders_placed": False,
            "capital_mutated": False, "venue_adapter_called": False,
            "position_created": False, "future_outcomes_used": False,
        })

    if not rows:
        blocked_reasons = sorted(set(consensus_blocks))
        router_reasons = sorted(set(router_blocks))
        diagnostic_reasons = _no_candidate_diagnostics(indicator_regimes, structure) if not candidates else []
        if candidates and not blocked_reasons and not router_reasons:
            diagnostic_reasons = ["NO_VALID_TREND_FAMILY_GEOMETRY"]
        regime_reasons = sorted(set((*blocked_reasons, *diagnostic_reasons)))
        all_reasons = sorted(set((*regime_reasons, *router_reasons)))
        regime_blockers = {
            "15M_REGIME_NOT_DIRECTIONAL",
            "MULTI_TIMEFRAME_REGIME_DISAGREEMENT",
            "MARKET_STRUCTURE_REGIME_UNAVAILABLE",
            "MARKET_STRUCTURE_REGIME_UNCLASSIFIED",
            "STRUCTURE_INDICATOR_REGIME_DISAGREEMENT",
        }
        regime_blocked = bool(blocked_reasons or regime_blockers.intersection(diagnostic_reasons))
        status = (
            "BLOCKED_REGIME_CONSENSUS" if regime_blocked else
            "BLOCKED_ROUTER_AUTHORITY" if router_reasons else "NO_CANDIDATE"
        )
        consensus_status = (
            "CONFLICT" if regime_blocked else
            "ALIGNED" if "NO_TREND_FAMILY_SETUP" in diagnostic_reasons else "NOT_EVALUATED"
        )
        reasons = list(dict.fromkeys((*all_reasons, "NO_TREND_FAMILY_CANDIDATE")))
        return {
            "schema": "hes_strategy_family_paper_lane_v1", "lane_version": LANE_VERSION,
            "status": status,
            "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
            "reason_codes": reasons,
            "candidate_count": 0, "eligible_candidate_count": 0,
            "candidates": [], "selected_candidate": None, "selected_candidate_id": None,
            "selection_policy": "NONE", "selection_reason_codes": reasons,
            "indicator_regimes": indicator_regimes,
            "regime_consensus": {"status": consensus_status,
                                 "indicator_regimes": indicator_regimes,
                                 "structure_regime": structure.get("regime"),
                                 "reason_codes": regime_reasons},
            "research_families": {"range_mean_reversion": range_research},
            **({"input_manifest_sha256": input_manifest_sha256} if input_manifest_sha256 is not None else {}),
            "paper_candidate_generation_authorized": True, "decision_authority": False,
            "execution_enabled": False, "orders_placed": False,
        }
    # Mother may select a candidate only when exactly one candidate has
    # passed every existing lane gate. Do not rank two eligible candidates by
    # variant name, list order, or an uncalibrated quality score.
    eligible_rows = [
        row for row in rows
        if row.get("status") == "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
        and row.get("confirmation", {}).get("state") in ("CONFIRMED_LONG", "CONFIRMED_SHORT")
        and row.get("risk", {}).get("state") == "RISK_APPROVED"
        and row.get("precision_entry_1m_ready") is True
        and not row.get("news_veto_flags")
        and row.get("paper_candidate_generation_authorized") is True
        and row.get("decision_authority") is False
        and row.get("execution_enabled") is False
        and row.get("orders_placed") is False
    ]
    if len(eligible_rows) == 1:
        selected = eligible_rows[0]
        selection_policy = "UNIQUE_FULLY_GATED_CANDIDATE"
        selection_reasons = ["ONLY_ONE_CANDIDATE_PASSED_ALL_GATES"]
        lane_status = selected["status"]
    elif len(eligible_rows) > 1:
        selected = None
        selection_policy = "AMBIGUOUS_MULTIPLE_FULLY_GATED_CANDIDATES"
        selection_reasons = ["MULTIPLE_ELIGIBLE_CANDIDATES_REVIEW_REQUIRED"]
        lane_status = "MULTIPLE_ELIGIBLE_CANDIDATES_REVIEW_REQUIRED"
    elif len(rows) == 1:
        # Keep the row for diagnostics, but never expose it as a selected
        # Mother candidate unless every existing lane gate passed.
        selected = None
        selection_policy = "SINGLE_CANDIDATE_DIAGNOSTIC_ONLY"
        selection_reasons = ["SINGLE_CANDIDATE_NOT_FULLY_APPROVED"]
        lane_status = rows[0]["status"]
    else:
        selected = None
        selection_policy = "NO_UNIQUE_FULLY_GATED_CANDIDATE"
        selection_reasons = ["NO_UNIQUE_FULLY_GATED_CANDIDATE"]
        lane_status = "MULTIPLE_CANDIDATES_REVIEW_REQUIRED"
    return {
        "schema": "hes_strategy_family_paper_lane_v1", "lane_version": LANE_VERSION,
        "status": lane_status, "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
        "reason_codes": (
            list(selected["reason_codes"]) if selected
            else list(rows[0]["reason_codes"]) if len(rows) == 1
            else selection_reasons
        ),
        "candidate_count": len(rows), "eligible_candidate_count": len(eligible_rows),
        "candidates": rows, "selected_candidate": selected,
        "selected_candidate_id": selected["event_id"] if selected else None,
        "selection_policy": selection_policy, "selection_reason_codes": selection_reasons,
        **({"input_manifest_sha256": input_manifest_sha256} if input_manifest_sha256 is not None else {}),
        "indicator_regimes": indicator_regimes,
        "regime_consensus": selected["regime_consensus"] if selected else {"status": "AMBIGUOUS_OR_UNRESOLVED"},
        "research_families": {"range_mean_reversion": range_research},
        "paper_candidate_generation_authorized": True, "decision_authority": False,
        "execution_enabled": False, "orders_placed": False,
    }


def _blocked(reason: str) -> dict[str, Any]:
    return {
        "schema": "hes_strategy_family_paper_lane_v1", "lane_version": LANE_VERSION,
        "status": "BLOCKED", "reason_codes": [reason], "candidate_count": 0,
        "eligible_candidate_count": 0, "candidates": [], "selected_candidate": None,
        "selected_candidate_id": None, "selection_policy": "NONE",
        "selection_reason_codes": [reason],
        "paper_candidate_generation_authorized": False, "decision_authority": False,
        "execution_enabled": False, "orders_placed": False,
    }
