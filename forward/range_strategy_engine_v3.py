"""Causal, research-only Range v3 failed-auction/re-entry hypothesis.

This module is deliberately isolated from the router, Mother, Confirmation,
Risk Gate, Paper, and execution paths. It emits research observations only.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
from statistics import median
from typing import Mapping, Sequence

from .universal_indicator_engine_v1 import OHLCVBar, normalize_bars

FAMILY_ID = "range_mean_reversion"
FAMILY_VERSION = "hes-range-mean-reversion-v3.0.0-research"
POLICY_ID = "HES_RANGE_FAILED_AUCTION_REENTRY_V3"
POLICY_VERSION = "3.0.0-research"
CANONICAL_SOURCE = "gateio_public_spot"
CANONICAL_SYMBOL = "BTC_USDT"
SETUP_TIMEFRAME = "15m"
BAR_SECONDS = 900
MIN_BARS_15M = 220
PIVOT_LEFT_BARS = 2
PIVOT_RIGHT_BARS = 2
MIN_PIVOTS_PER_SIDE = 2
MIN_PIVOT_SEPARATION_BARS = 8
CONTAINMENT_WINDOW_BARS = 64
MIN_CONTAINMENT_SHARE = 0.70
REENTRY_MAX_BARS = 3
MAX_HOLDING_BARS = 64
COST_GRID_BPS = (5, 10, 15, 30)
GRID_PATH = Path(__file__).resolve().parents[1] / "docs/checkpoints/RANGE_STRATEGY_V3_PARAMETER_GRID_2026-12-06.json"
FROZEN_GRID_SHA256 = "d30aeec5d5a8520e75dddb9596f6230271ad0f6a7ad08999f50079e5d871a1d4"


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


@dataclass(frozen=True)
class RangeV3Config:
    pivot_lookback_bars: int
    pivot_cluster_tolerance_atr: float
    minimum_breach_excursion_atr: float
    stop_buffer_atr: float

    def __post_init__(self) -> None:
        if type(self.pivot_lookback_bars) is not int or self.pivot_lookback_bars not in (64, 96):
            raise ValueError("RANGE_V3_CONFIG_LOOKBACK_OUTSIDE_FROZEN_GRID")
        if not _finite_number(self.pivot_cluster_tolerance_atr) or float(self.pivot_cluster_tolerance_atr) not in (0.25, 0.50):
            raise ValueError("RANGE_V3_CONFIG_CLUSTER_TOLERANCE_OUTSIDE_FROZEN_GRID")
        if not _finite_number(self.minimum_breach_excursion_atr) or float(self.minimum_breach_excursion_atr) not in (0.10, 0.20):
            raise ValueError("RANGE_V3_CONFIG_BREACH_OUTSIDE_FROZEN_GRID")
        if not _finite_number(self.stop_buffer_atr) or float(self.stop_buffer_atr) not in (0.10, 0.20):
            raise ValueError("RANGE_V3_CONFIG_STOP_BUFFER_OUTSIDE_FROZEN_GRID")

    @property
    def config_id(self) -> str:
        payload = asdict(self)
        return "H3FA-" + sha256(_canonical_json(payload)).hexdigest()[:12]


@dataclass(frozen=True)
class CostModel:
    model_id: str
    round_trip_cost_fraction: float
    verified: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.model_id, str) or not self.model_id.strip():
            raise ValueError("RANGE_V3_COST_MODEL_ID_REQUIRED")
        if not _finite_number(self.round_trip_cost_fraction) or self.round_trip_cost_fraction < 0:
            raise ValueError("RANGE_V3_COST_MODEL_INVALID")
        if self.round_trip_cost_fraction == 0:
            raise ValueError("RANGE_V3_ZERO_COST_MODEL_FORBIDDEN")
        if type(self.verified) is not bool:
            raise ValueError("RANGE_V3_COST_MODEL_VERIFIED_FLAG_INVALID")


@dataclass(frozen=True)
class Pivot:
    index: int
    timestamp: int
    price: float
    available_at: int
    kind: str


@dataclass(frozen=True)
class RangeV3Evaluation:
    schema: str
    family_id: str
    family_version: str
    policy_id: str
    policy_version: str
    state: str
    direction: str
    observed_at: str
    evaluation_id: str
    event_id: str | None
    entry_method: str | None
    entry_reference: float | None
    signal_close: float | None
    stop_loss: float | None
    take_profit: float | None
    gross_rr_at_signal: float | None
    cost_model_id: str
    cost_model_verified: bool
    config_id: str
    snapshot_sha256: str
    feature_snapshot: Mapping[str, object]
    reason_codes: tuple[str, ...]
    research_only: bool = True
    candidate_generation_authorized: bool = False
    confirmation_approved: bool = False
    risk_approved: bool = False
    mother_selection_eligible: bool = False
    execution_enabled: bool = False
    orders_placed: bool = False

    def __post_init__(self) -> None:
        if self.research_only is not True or any(
            flag is not False for flag in (
                self.candidate_generation_authorized, self.confirmation_approved,
                self.risk_approved, self.mother_selection_eligible,
                self.execution_enabled, self.orders_placed)):
            raise ValueError("RANGE_V3_AUTHORITY_FLAGS_MUST_REMAIN_DISABLED")

    def as_dict(self) -> dict:
        result = asdict(self)
        result["reason_codes"] = list(self.reason_codes)
        result["feature_snapshot"] = dict(self.feature_snapshot)
        return result


def load_frozen_grid(path: Path = GRID_PATH) -> tuple[RangeV3Config, ...]:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != FROZEN_GRID_SHA256:
        raise ValueError("RANGE_V3_FROZEN_GRID_CHECKSUM_MISMATCH")
    payload = json.loads(raw)
    if payload.get("schema") != "hes_range_v3_parameter_grid_v1":
        raise ValueError("RANGE_V3_GRID_SCHEMA_INVALID")
    if payload.get("family_version") != FAMILY_VERSION or payload.get("hypothesis_id") != "H3-FA":
        raise ValueError("RANGE_V3_GRID_IDENTITY_MISMATCH")
    if payload.get("grid_cardinality") != 16:
        raise ValueError("RANGE_V3_GRID_CARDINALITY_MISMATCH")
    expected_fixed = {
        "breach_to_reentry_max_bars": REENTRY_MAX_BARS,
        "entry": "next_contiguous_15m_open_after_reentry_close",
        "intrabar_ambiguity": "stop_first_unless_complete_1m_sequence_resolves",
        "maximum_holding_bars": MAX_HOLDING_BARS,
        "minimum_confirmed_pivots_per_side": MIN_PIVOTS_PER_SIDE,
        "minimum_pivot_separation_bars": MIN_PIVOT_SEPARATION_BARS,
        "pivot_left_bars": PIVOT_LEFT_BARS,
        "pivot_right_bars": PIVOT_RIGHT_BARS,
        "range_containment_min_share": MIN_CONTAINMENT_SHARE,
        "range_containment_window_bars": CONTAINMENT_WINDOW_BARS,
        "stop": "episode_extreme_plus_configured_atr_buffer",
        "target": "range_midpoint",
    }
    if payload.get("fixed") != expected_fixed or payload.get("cost_sensitivity_bps_round_trip") != list(COST_GRID_BPS):
        raise ValueError("RANGE_V3_GRID_FIXED_CONTRACT_MISMATCH")
    grid = payload.get("grid", {})
    configs = tuple(RangeV3Config(*values) for values in product(
        grid["pivot_lookback_bars"], grid["pivot_cluster_tolerance_atr"],
        grid["minimum_breach_excursion_atr"], grid["stop_buffer_atr"]))
    if len(configs) != 16 or len({c.config_id for c in configs}) != 16:
        raise ValueError("RANGE_V3_GRID_NOT_UNIQUE_OR_INCOMPLETE")
    return configs


def frozen_grid_sha256(path: Path = GRID_PATH) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _no(reason: str, *, observed_at: datetime, evaluation_id: str, snapshot_hash: str,
        config: RangeV3Config, cost_model: CostModel, features: Mapping[str, object] | None = None) -> RangeV3Evaluation:
    return RangeV3Evaluation(
        "hes_range_v3_evaluation_v1", FAMILY_ID, FAMILY_VERSION, POLICY_ID, POLICY_VERSION,
        "NO_CANDIDATE", "NONE", observed_at.isoformat(), evaluation_id, None, None, None,
        None, None, None, None, cost_model.model_id, cost_model.verified, config.config_id,
        snapshot_hash, dict(features or {}), (reason,))


def _atr_before(bars: Sequence[OHLCVBar]) -> float | None:
    """Match the universal indicator engine's Wilder ATR without calculating unrelated indicators."""
    if len(bars) < 16:
        return None
    true_ranges = []
    for i in range(1, len(bars)):
        current, previous = bars[i], bars[i-1]
        true_ranges.append(max(current.high-current.low,
                               abs(current.high-previous.close),
                               abs(current.low-previous.close)))
    period = 14
    if len(true_ranges) < period:
        return None
    atr = sum(true_ranges[:period]) / period
    for value in true_ranges[period:]:
        atr = (atr * (period - 1) + value) / period
    return atr if math.isfinite(atr) and atr > 0 else None


def _confirmed_pivots(bars: Sequence[OHLCVBar], *, kind: str, lookback: int) -> list[Pivot]:
    """Return pivots confirmed by the final bar in bars; no future access."""
    out: list[Pivot] = []
    first = max(PIVOT_LEFT_BARS, len(bars) - lookback)
    stop = len(bars) - PIVOT_RIGHT_BARS
    for i in range(first, stop):
        left = bars[i-PIVOT_LEFT_BARS:i]
        right = bars[i+1:i+PIVOT_RIGHT_BARS+1]
        value = bars[i].high if kind == "HIGH" else bars[i].low
        left_values = [b.high if kind == "HIGH" else b.low for b in left]
        right_values = [b.high if kind == "HIGH" else b.low for b in right]
        # Deterministic plateau rule: equal values are assigned to the latest bar.
        is_pivot = (all(value >= x for x in left_values) and all(value > x for x in right_values)
                    if kind == "HIGH" else
                    all(value <= x for x in left_values) and all(value < x for x in right_values))
        if is_pivot:
            out.append(Pivot(i, bars[i].timestamp, float(value),
                             bars[i+PIVOT_RIGHT_BARS].timestamp + BAR_SECONDS, kind))
    return out


def _latest_separated_pair(pivots: Sequence[Pivot]) -> tuple[Pivot, Pivot] | None:
    """Choose the latest confirmed pivot and its latest predecessor at least 8 bars earlier."""
    if len(pivots) < MIN_PIVOTS_PER_SIDE:
        return None
    right = pivots[-1]
    left = next((pivot for pivot in reversed(pivots[:-1])
                 if right.index - pivot.index >= MIN_PIVOT_SEPARATION_BARS), None)
    return (left, right) if left is not None else None


def _range_boundaries(prior: Sequence[OHLCVBar], config: RangeV3Config, atr: float):
    if len(prior) < max(config.pivot_lookback_bars + PIVOT_RIGHT_BARS + 1, CONTAINMENT_WINDOW_BARS):
        return None, "INSUFFICIENT_PRIOR_RANGE_HISTORY"
    highs = _confirmed_pivots(prior, kind="HIGH", lookback=config.pivot_lookback_bars)
    lows = _confirmed_pivots(prior, kind="LOW", lookback=config.pivot_lookback_bars)
    if len(highs) < MIN_PIVOTS_PER_SIDE or len(lows) < MIN_PIVOTS_PER_SIDE:
        return None, "INSUFFICIENT_CONFIRMED_SWING_PIVOTS"
    hi_pair = _latest_separated_pair(highs)
    lo_pair = _latest_separated_pair(lows)
    if hi_pair is None:
        return None, "UPPER_PIVOT_SEPARATION_TOO_SMALL"
    if lo_pair is None:
        return None, "LOWER_PIVOT_SEPARATION_TOO_SMALL"
    if max(p.price for p in hi_pair) - min(p.price for p in hi_pair) > config.pivot_cluster_tolerance_atr * atr:
        return None, "UPPER_PIVOTS_NOT_CLUSTERED"
    if max(p.price for p in lo_pair) - min(p.price for p in lo_pair) > config.pivot_cluster_tolerance_atr * atr:
        return None, "LOWER_PIVOTS_NOT_CLUSTERED"
    upper, lower = float(median(p.price for p in hi_pair)), float(median(p.price for p in lo_pair))
    if not lower < upper:
        return None, "RANGE_BOUNDARY_ORDER_INVALID"
    window = prior[-CONTAINMENT_WINDOW_BARS:]
    containment = sum(lower <= b.close <= upper for b in window) / len(window)
    if containment < MIN_CONTAINMENT_SHARE:
        return None, "STRUCTURAL_RANGE_CONTAINMENT_NOT_CONFIRMED"
    return {
        "lower": lower, "upper": upper, "midpoint": (lower + upper) / 2.0,
        "containment_share": containment, "upper_pivots": hi_pair,
        "lower_pivots": lo_pair,
    }, None


def _snapshot_hash(bars: Sequence[OHLCVBar]) -> str:
    payload = [{"timestamp": b.timestamp, "open": b.open, "high": b.high, "low": b.low,
                "close": b.close, "volume": b.volume, "quote_volume": b.quote_volume,
                "closed": b.closed} for b in bars]
    return sha256(_canonical_json(payload)).hexdigest()


def evaluate_range_strategy_v3(*, source: str, symbol: str, timeframe: str,
        observed_at: datetime, bars_15m: Sequence[OHLCVBar], cost_model: CostModel,
        config: RangeV3Config) -> RangeV3Evaluation:
    """Evaluate one closed 15m snapshot for H3-FA; never grants trade authority."""
    if source != CANONICAL_SOURCE or symbol != CANONICAL_SYMBOL or timeframe != SETUP_TIMEFRAME:
        raise ValueError("RANGE_V3_SCOPE_MISMATCH")
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("RANGE_V3_OBSERVATION_TIME_NOT_AWARE")
    if not isinstance(cost_model, CostModel):
        raise ValueError("RANGE_V3_COST_MODEL_REQUIRED")
    if not isinstance(config, RangeV3Config):
        raise ValueError("RANGE_V3_CONFIG_REQUIRED")
    observed_at = observed_at.astimezone(timezone.utc)
    try:
        bars = normalize_bars(bars_15m)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("RANGE_V3_INVALID_CANDLE_SERIES") from exc
    if len(bars) < MIN_BARS_15M:
        raise ValueError("RANGE_V3_INSUFFICIENT_CLOSED_CANDLES")
    if len(bars) != len(bars_15m) or any(b.closed is not True for b in bars_15m):
        raise ValueError("RANGE_V3_CLOSED_CANDLE_REQUIRED")
    if any(bars[i+1].timestamp - bars[i].timestamp != BAR_SECONDS for i in range(len(bars)-1)):
        raise ValueError("RANGE_V3_CANDLE_GAP_OR_NONCANONICAL_CADENCE")
    if bars[-1].timestamp + BAR_SECONDS != int(observed_at.timestamp()):
        raise ValueError("RANGE_V3_OBSERVATION_NOT_BOUND_TO_LAST_15M_CLOSE")

    snapshot_hash = _snapshot_hash(bars)
    evaluation_id = "H3FA-EVAL-" + sha256(_canonical_json({
        "observed_at": observed_at.isoformat(), "snapshot_sha256": snapshot_hash,
        "config_id": config.config_id, "family_version": FAMILY_VERSION,
        "cost_model_id": cost_model.model_id,
        "cost_fraction": cost_model.round_trip_cost_fraction,
        "cost_model_verified": cost_model.verified,
    })).hexdigest()[:24]
    last_index = len(bars) - 1
    possible = []
    breach_events = []
    boundary_rejections: dict[str, int] = {}
    geometry_rejections = 0
    first_breach_index = max(MIN_BARS_15M, last_index - REENTRY_MAX_BARS)
    for breach_index in range(first_breach_index, last_index):
        age = last_index - breach_index
        if age < 1 or age > REENTRY_MAX_BARS:
            continue
        prior = bars[:breach_index]
        atr = _atr_before(prior)
        if atr is None:
            continue
        boundaries, boundary_error = _range_boundaries(prior, config, atr)
        if boundary_error:
            boundary_rejections[boundary_error] = boundary_rejections.get(boundary_error, 0) + 1
            continue
        breach = bars[breach_index]
        lower, upper = boundaries["lower"], boundaries["upper"]
        lower_breach = (breach.low <= lower - config.minimum_breach_excursion_atr * atr
                        and breach.close < lower)
        upper_breach = (breach.high >= upper + config.minimum_breach_excursion_atr * atr
                        and breach.close > upper)
        if lower_breach == upper_breach:
            continue
        direction = "LONG" if lower_breach else "SHORT"
        breach_events.append((breach_index, direction, boundaries, atr))
        # A subsequent close back inside is the first re-entry. Same-candle
        # wick/reclaim is deliberately excluded from this v3 hypothesis.
        earlier_reentry = False
        opposite_boundary_invalidation = False
        for k in range(breach_index + 1, last_index):
            if lower < bars[k].close < upper:
                earlier_reentry = True
                break
            if (direction == "LONG" and bars[k].close >= upper) or (direction == "SHORT" and bars[k].close <= lower):
                opposite_boundary_invalidation = True
                break
        if earlier_reentry or opposite_boundary_invalidation:
            continue
        current = bars[last_index]
        if not lower < current.close < upper:
            continue
        if direction == "LONG" and current.close <= lower:
            continue
        if direction == "SHORT" and current.close >= upper:
            continue
        episode = bars[breach_index:last_index+1]
        extreme = min(b.low for b in episode) if direction == "LONG" else max(b.high for b in episode)
        stop = extreme - config.stop_buffer_atr * atr if direction == "LONG" else extreme + config.stop_buffer_atr * atr
        target = boundaries["midpoint"]
        if direction == "LONG" and not stop < current.close < target:
            geometry_rejections += 1
            continue
        if direction == "SHORT" and not target < current.close < stop:
            geometry_rejections += 1
            continue
        possible.append((breach_index, direction, atr, boundaries, stop, target, extreme, age))

    if not possible:
        if geometry_rejections:
            reason = "REENTRY_GEOMETRY_INVALID"
        elif breach_events:
            reason = "BREACH_PENDING_OR_EPISODE_INVALIDATED"
        elif boundary_rejections:
            reason = "STRUCTURAL_RANGE_NOT_CONFIRMED"
        else:
            reason = "NO_BOUNDARY_BREACH_WITHIN_REENTRY_WINDOW"
        diagnostics = {
            "boundary_rejection_counts": boundary_rejections,
            "recent_breach_event_count": len(breach_events),
            "geometry_rejection_count": geometry_rejections,
        }
        return _no(reason, observed_at=observed_at, evaluation_id=evaluation_id,
                   snapshot_hash=snapshot_hash, config=config, cost_model=cost_model,
                   features=diagnostics)
    if len(possible) > 1:
        directions = {item[1] for item in possible}
        if len(directions) != 1:
            return _no("MULTIPLE_BREACH_EPISODES_AMBIGUOUS", observed_at=observed_at,
                       evaluation_id=evaluation_id, snapshot_hash=snapshot_hash,
                       config=config, cost_model=cost_model)
        # Consecutive closes outside the same side are one continuing auction
        # episode. Anchor it to the first breach, never emit one candidate/bar.
        possible.sort(key=lambda item: item[0])
    breach_index, direction, atr, boundaries, stop, target, extreme, age = possible[0]
    breach, current = bars[breach_index], bars[-1]
    hi_pivots, lo_pivots = boundaries["upper_pivots"], boundaries["lower_pivots"]
    boundary_payload = {
        "lower": boundaries["lower"], "upper": boundaries["upper"],
        "upper_pivots": [(p.timestamp, p.price, p.available_at) for p in hi_pivots],
        "lower_pivots": [(p.timestamp, p.price, p.available_at) for p in lo_pivots],
    }
    boundary_hash = sha256(_canonical_json(boundary_payload)).hexdigest()
    event_id = "H3FA-EVENT-" + sha256(_canonical_json({
        "family_version": FAMILY_VERSION, "symbol": symbol,
        "config_id": config.config_id,
        "breach_timestamp": breach.timestamp, "reentry_timestamp": current.timestamp,
        "direction": direction, "boundary_sha256": boundary_hash,
    })).hexdigest()[:24]
    entry_risk = abs(current.close - stop)
    entry_reward = abs(target - current.close)
    gross_rr = entry_reward / entry_risk if entry_risk > 0 else None
    features = {
        "range_lower": boundaries["lower"], "range_upper": boundaries["upper"],
        "range_midpoint": boundaries["midpoint"],
        "range_width_atr": (boundaries["upper"] - boundaries["lower"]) / atr,
        "range_containment_share": boundaries["containment_share"],
        "atr_14_before_breach": atr,
        "breach_timestamp": breach.timestamp, "reentry_timestamp": current.timestamp,
        "breach_to_reentry_bars": age, "breach_extreme": extreme,
        "breach_close": breach.close, "reentry_close": current.close,
        "minimum_breach_excursion_atr": config.minimum_breach_excursion_atr,
        "pivot_cluster_tolerance_atr": config.pivot_cluster_tolerance_atr,
        "pivot_lookback_bars": config.pivot_lookback_bars,
        "stop_buffer_atr": config.stop_buffer_atr,
        "upper_pivot_timestamps": [p.timestamp for p in hi_pivots],
        "upper_pivot_available_at": [p.available_at for p in hi_pivots],
        "lower_pivot_timestamps": [p.timestamp for p in lo_pivots],
        "lower_pivot_available_at": [p.available_at for p in lo_pivots],
        "boundary_sha256": boundary_hash,
        "cost_round_trip_fraction_assumption": cost_model.round_trip_cost_fraction,
        "cost_model_verified": cost_model.verified,
    }
    return RangeV3Evaluation(
        "hes_range_v3_evaluation_v1", FAMILY_ID, FAMILY_VERSION, POLICY_ID, POLICY_VERSION,
        "RESEARCH_CANDIDATE", direction, observed_at.isoformat(), evaluation_id, event_id,
        "NEXT_CONTIGUOUS_15M_OPEN_AFTER_REENTRY_CLOSE", None, current.close, stop, target,
        gross_rr, cost_model.model_id, cost_model.verified, config.config_id, snapshot_hash,
        features, ("CAUSAL_CONFIRMED_SWING_BOUNDARIES", "STRUCTURAL_RANGE_CONTAINMENT",
                   "MULTI_BAR_FAILED_AUCTION", "CLOSED_CANDLE_REENTRY",
                   "NEXT_15M_OPEN_ENTRY_REQUIRED", "RESEARCH_ONLY_NO_AUTHORITY"))
