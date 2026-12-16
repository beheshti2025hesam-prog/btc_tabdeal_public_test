"""Validated, non-authorizing adapter for the Range v2 research shadow report."""
from __future__ import annotations

from collections.abc import Sequence

from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any, Mapping

REPORT_NAME = "range_strategy_v2_forward_shadow_latest.json"
REPORT_SCHEMA = "hes_range_strategy_v2_forward_shadow_report"
OBSERVATION_SCHEMA = "hes_range_research_observation_v1"
FAMILY_ID = "range_mean_reversion"
FAMILY_VERSION = "hes-range-mean-reversion-v2.0.0-research"
POLICY_VERSION = "2.0.0-research"
SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
TIMEFRAME = "15m"
REQUIRED_INPUT_TIMEFRAMES = ("15m", "1h", "4h")
MAX_REPORT_AGE_SECONDS = 1800
MAX_REPORT_BYTES = 1_000_000


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def build_range_observation_id(
    *,
    policy_version: str,
    observed_at: str,
    input_window_sha256: Mapping[str, str],
) -> str:
    """Stable identity for one policy evaluation over exact causal candle windows."""
    identity = {
        "schema": OBSERVATION_SCHEMA,
        "family_version": FAMILY_VERSION,
        "policy_version": policy_version,
        "source": SOURCE,
        "symbol": SYMBOL,
        "timeframe": TIMEFRAME,
        "observed_at": observed_at,
        "input_window_sha256": {
            timeframe: input_window_sha256[timeframe]
            for timeframe in REQUIRED_INPUT_TIMEFRAMES
        },
    }
    raw = json.dumps(
        identity, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")
    return "hes-range-observation-" + sha256(raw).hexdigest()


def _range_bar_value(bar: Any, row_key: str, attribute: str) -> Any:
    if isinstance(bar, Mapping):
        return bar.get(row_key)
    return getattr(bar, attribute, None)


def range_input_window_sha256(bars: Sequence[Any]) -> str:
    """Hash one causal candle window identically from raw rows or normalized bars."""
    if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)) or not bars:
        raise ValueError("RANGE_INPUT_WINDOW_EMPTY_OR_INVALID")
    payload = []
    for bar in bars:
        timestamp = _range_bar_value(bar, "open_time", "timestamp")
        if isinstance(timestamp, bool) or not isinstance(timestamp, int):
            raise ValueError("RANGE_INPUT_WINDOW_TIMESTAMP_INVALID")
        values = []
        for row_key, attribute in (
            ("open", "open"), ("high", "high"), ("low", "low"),
            ("close", "close"), ("volume", "volume"),
            ("quote_volume", "quote_volume"),
        ):
            value = _range_bar_value(bar, row_key, attribute)
            if isinstance(value, bool):
                raise ValueError("RANGE_INPUT_WINDOW_VALUE_INVALID")
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("RANGE_INPUT_WINDOW_VALUE_INVALID") from exc
            if not math.isfinite(number):
                raise ValueError("RANGE_INPUT_WINDOW_VALUE_INVALID")
            values.append(number)
        if _range_bar_value(bar, "closed", "closed") is not True:
            raise ValueError("RANGE_INPUT_WINDOW_OPEN_CANDLE")
        payload.append([timestamp, *values, True])
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")
    return sha256(raw).hexdigest()


def build_range_input_window_provenance(
    timeframes: Mapping[str, Sequence[Any]],
    *,
    expected_close_time: int,
) -> dict[str, dict[str, Any]]:
    """Build expected 15m/1h/4h hashes from Mother's own closed market snapshot."""
    if isinstance(expected_close_time, bool) or not isinstance(expected_close_time, int):
        raise ValueError("RANGE_EXPECTED_CLOSE_TIME_INVALID")
    if not isinstance(timeframes, Mapping):
        raise ValueError("RANGE_EXPECTED_TIMEFRAMES_INVALID")
    specs = (("15m", 900), ("1h", 3600), ("4h", 14400))
    hashes: dict[str, str] = {}
    counts: dict[str, int] = {}
    for timeframe, seconds in specs:
        rows = timeframes.get(timeframe)
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            raise ValueError("RANGE_EXPECTED_TIMEFRAME_MISSING:" + timeframe)
        causal = []
        for row in rows:
            open_time = _range_bar_value(row, "open_time", "timestamp")
            close_time = (
                row.get("close_time") if isinstance(row, Mapping)
                else (open_time + seconds if isinstance(open_time, int) and not isinstance(open_time, bool) else None)
            )
            if (
                isinstance(open_time, bool) or not isinstance(open_time, int)
                or isinstance(close_time, bool) or not isinstance(close_time, int)
                or close_time != open_time + seconds
            ):
                raise ValueError("RANGE_EXPECTED_CANDLE_TIME_INVALID:" + timeframe)
            if close_time <= expected_close_time:
                causal.append(row)
        window = causal[-240:]
        if len(window) < 220:
            raise ValueError("RANGE_EXPECTED_INPUT_WINDOW_INCOMPLETE:" + timeframe)
        if timeframe == "15m":
            last_close = (
                window[-1].get("close_time") if isinstance(window[-1], Mapping)
                else window[-1].timestamp + seconds
            )
            if last_close != expected_close_time:
                raise ValueError("RANGE_EXPECTED_15M_CLOSE_MISMATCH")
        hashes[timeframe] = range_input_window_sha256(window)
        counts[timeframe] = len(window)
    return {
        "input_window_sha256": hashes,
        "input_window_candles": counts,
    }


def _blocked(reason: str) -> dict[str, Any]:
    return {
        "schema": OBSERVATION_SCHEMA,
        "observer_status": "BLOCKED",
        "reason_codes": [reason],
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def validate_range_shadow_report(
    report: Any,
    *,
    expected_close_time: int,
    expected_input_window_sha256: Mapping[str, str],
    expected_input_window_candles: Mapping[str, int],
    now: datetime,
) -> dict[str, Any]:
    """Validate freshness and bind report hashes/counts to Mother's exact candle windows."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return _blocked("RANGE_OBSERVER_CLOCK_INVALID")
    if isinstance(expected_close_time, bool) or not isinstance(expected_close_time, int):
        return _blocked("RANGE_OBSERVER_EXPECTED_CLOSE_INVALID")
    if (
        not isinstance(expected_input_window_sha256, Mapping)
        or set(expected_input_window_sha256) != set(REQUIRED_INPUT_TIMEFRAMES)
        or not all(_is_sha256(expected_input_window_sha256.get(tf)) for tf in REQUIRED_INPUT_TIMEFRAMES)
    ):
        return _blocked("RANGE_OBSERVER_EXPECTED_INPUT_HASHES_INVALID")
    if (
        not isinstance(expected_input_window_candles, Mapping)
        or set(expected_input_window_candles) != set(REQUIRED_INPUT_TIMEFRAMES)
        or any(
            isinstance(expected_input_window_candles.get(tf), bool)
            or not isinstance(expected_input_window_candles.get(tf), int)
            or expected_input_window_candles.get(tf) < 220
            for tf in REQUIRED_INPUT_TIMEFRAMES
        )
    ):
        return _blocked("RANGE_OBSERVER_EXPECTED_INPUT_COUNTS_INVALID")
    if not isinstance(report, Mapping) or report.get("schema") != REPORT_SCHEMA:
        return _blocked("RANGE_SHADOW_REPORT_SCHEMA_INVALID")
    if report.get("status") != "RESEARCH_ONLY_NOT_ACTIVE":
        return _blocked("RANGE_SHADOW_REPORT_NOT_RESEARCH_ONLY")
    if report.get("execution_enabled") is not False or report.get("orders_placed") is not False:
        return _blocked("RANGE_SHADOW_REPORT_AUTHORITY_VIOLATION")
    if report.get("policy_version") != POLICY_VERSION:
        return _blocked("RANGE_SHADOW_POLICY_VERSION_MISMATCH")
    if (
        report.get("source") != SOURCE
        or report.get("symbol") != SYMBOL
        or report.get("timeframe") != TIMEFRAME
    ):
        return _blocked("RANGE_SHADOW_REPORT_SCOPE_MISMATCH")

    updated_at = _parse_utc(report.get("updated_at"))
    if updated_at is None:
        return _blocked("RANGE_SHADOW_REPORT_TIMESTAMP_INVALID")
    age = (now.astimezone(timezone.utc) - updated_at).total_seconds()
    if age < -30:
        return _blocked("RANGE_SHADOW_REPORT_TIMESTAMP_IN_FUTURE")
    if age > MAX_REPORT_AGE_SECONDS:
        return _blocked("RANGE_SHADOW_REPORT_STALE")

    observation = report.get("latest_observation")
    if not isinstance(observation, Mapping) or observation.get("schema") != OBSERVATION_SCHEMA:
        return _blocked("RANGE_LATEST_OBSERVATION_MISSING")
    for key, expected in (
        ("family_id", FAMILY_ID),
        ("family_version", FAMILY_VERSION),
        ("policy_id", "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2"),
        ("policy_version", POLICY_VERSION),
        ("source", SOURCE),
        ("symbol", SYMBOL),
        ("timeframe", TIMEFRAME),
    ):
        if observation.get(key) != expected:
            return _blocked("RANGE_OBSERVATION_SCOPE_OR_VERSION_MISMATCH")

    observed_at = _parse_utc(observation.get("observed_at"))
    if observed_at is None or int(observed_at.timestamp()) != expected_close_time:
        return _blocked("RANGE_OBSERVATION_NOT_BOUND_TO_CURRENT_15M_CLOSE")
    if observation.get("last_closed_15m_close_time") != expected_close_time:
        return _blocked("RANGE_OBSERVATION_CLOSE_TIME_MISMATCH")
    if observation.get("last_closed_15m_open_time") != expected_close_time - 900:
        return _blocked("RANGE_OBSERVATION_OPEN_TIME_MISMATCH")

    hashes = observation.get("input_window_sha256")
    counts = observation.get("input_window_candles")
    if not isinstance(hashes, Mapping) or set(hashes) != set(REQUIRED_INPUT_TIMEFRAMES):
        return _blocked("RANGE_OBSERVATION_INPUT_HASHES_INCOMPLETE")
    if not all(_is_sha256(hashes.get(tf)) for tf in REQUIRED_INPUT_TIMEFRAMES):
        return _blocked("RANGE_OBSERVATION_INPUT_HASH_INVALID")
    if not isinstance(counts, Mapping) or any(
        isinstance(counts.get(tf), bool)
        or not isinstance(counts.get(tf), int)
        or counts.get(tf) < 220
        for tf in REQUIRED_INPUT_TIMEFRAMES
    ):
        return _blocked("RANGE_OBSERVATION_INPUT_WINDOW_INCOMPLETE")
    expected_id = build_range_observation_id(
        policy_version=POLICY_VERSION,
        observed_at=observed_at.isoformat(),
        input_window_sha256=hashes,
    )
    if observation.get("observation_id") != expected_id:
        return _blocked("RANGE_OBSERVATION_ID_MISMATCH")
    for timeframe in REQUIRED_INPUT_TIMEFRAMES:
        if hashes[timeframe] != expected_input_window_sha256[timeframe]:
            return _blocked("RANGE_OBSERVATION_INPUT_WINDOW_HASH_MISMATCH:" + timeframe)
        if counts[timeframe] != expected_input_window_candles[timeframe]:
            return _blocked("RANGE_OBSERVATION_INPUT_WINDOW_COUNT_MISMATCH:" + timeframe)

    state = observation.get("state")
    direction = observation.get("direction")
    if state not in {"NO_CANDIDATE", "RESEARCH_CANDIDATE"}:
        return _blocked("RANGE_OBSERVATION_STATE_INVALID")
    if (state == "RESEARCH_CANDIDATE" and direction not in {"LONG", "SHORT"}) or (
        state == "NO_CANDIDATE" and direction != "NONE"
    ):
        return _blocked("RANGE_OBSERVATION_DIRECTION_INVALID")
    reasons = observation.get("reason_codes")
    if not isinstance(reasons, list) or not reasons or not all(
        isinstance(item, str) and item for item in reasons
    ):
        return _blocked("RANGE_OBSERVATION_REASONS_INVALID")
    features = observation.get("feature_snapshot")
    if not isinstance(features, Mapping):
        return _blocked("RANGE_OBSERVATION_FEATURES_INVALID")
    for value in features.values():
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return _blocked("RANGE_OBSERVATION_FEATURE_VALUE_INVALID")
        if isinstance(value, float) and not math.isfinite(value):
            return _blocked("RANGE_OBSERVATION_FEATURE_VALUE_INVALID")

    if observation.get("research_only") is not True:
        return _blocked("RANGE_OBSERVATION_RESEARCH_FLAG_INVALID")
    if observation.get("cost_model_verified") is not False:
        return _blocked("RANGE_OBSERVATION_COST_MODEL_MUST_REMAIN_UNVERIFIED")
    for key in (
        "candidate_generation_authorized", "confirmation_approved",
        "risk_approved", "execution_enabled", "orders_placed",
    ):
        if observation.get(key) is not False:
            return _blocked("RANGE_OBSERVATION_AUTHORITY_VIOLATION:" + key)

    return {
        "schema": OBSERVATION_SCHEMA,
        "observer_status": "VERIFIED",
        "observation_id": expected_id,
        "family_id": FAMILY_ID,
        "family_version": FAMILY_VERSION,
        "policy_id": observation["policy_id"],
        "policy_version": POLICY_VERSION,
        "source": SOURCE,
        "symbol": SYMBOL,
        "timeframe": TIMEFRAME,
        "observed_at": observed_at.isoformat(),
        "last_closed_15m_open_time": expected_close_time - 900,
        "last_closed_15m_close_time": expected_close_time,
        "input_window_sha256": dict(hashes),
        "input_window_candles": dict(counts),
        "state": state,
        "direction": direction,
        "reason_codes": list(reasons),
        "feature_snapshot": dict(features),
        "entry_reference": observation.get("entry_reference"),
        "stop_loss": observation.get("stop_loss"),
        "take_profit": observation.get("take_profit"),
        "gross_rr": observation.get("gross_rr"),
        "net_rr_estimate": observation.get("net_rr_estimate"),
        "cost_model_id": observation.get("cost_model_id"),
        "cost_model_verified": False,
        "report_updated_at": updated_at.isoformat(),
        "report_age_seconds": max(0, int(age)),
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
        "precision_entry_1m": {
            "status": "NOT_EVALUATED_FOR_CAUSAL_OBSERVATION",
            "direction_authority": False,
        },
    }


def read_range_research_observation(
    *,
    data_root: str | Path,
    now: datetime,
    expected_close_time: int,
    expected_input_window_sha256: Mapping[str, str],
    expected_input_window_candles: Mapping[str, int],
) -> dict[str, Any]:
    """Read one bounded local report; missing/stale/corrupt reports fail closed."""
    path = Path(data_root).expanduser().resolve() / "data/forward" / REPORT_NAME
    if path.is_symlink() or not path.is_file():
        return _blocked("RANGE_SHADOW_REPORT_MISSING_OR_SYMLINK")
    try:
        if path.stat().st_size > MAX_REPORT_BYTES:
            return _blocked("RANGE_SHADOW_REPORT_TOO_LARGE")
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return _blocked("RANGE_SHADOW_REPORT_UNREADABLE")
    return validate_range_shadow_report(
        report,
        expected_close_time=expected_close_time,
        expected_input_window_sha256=expected_input_window_sha256,
        expected_input_window_candles=expected_input_window_candles,
        now=now,
    )
