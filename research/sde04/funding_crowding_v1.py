from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCHEMA = "hes_sde04_funding_crowding_event_v1"
FAMILY = "SDE04_FUNDING_CROWDING_V1"
FUNDING_LOOKBACK = 90
FUNDING_Z_THRESHOLD = 1.50
PRICE_RETURN_THRESHOLD = 0.005
ATR_PERIODS = 14
STOP_ATR_MULTIPLE = 1.0
TARGET_R = 1.0
MAX_HOLD_15M_BARS = 96
EXECUTION_SECONDS = 300
MIN_STOP_PCT = 0.0025

SPLITS = {
    "TRAIN": (pd.Timestamp("2023-02-01T00:00:00Z"), pd.Timestamp("2024-12-31T00:00:00Z")),
    "VALIDATION": (pd.Timestamp("2025-01-02T00:00:00Z"), pd.Timestamp("2025-12-31T00:00:00Z")),
    "OOS": (pd.Timestamp("2026-01-02T00:00:00Z"), pd.Timestamp("2026-12-01T00:00:00Z")),
}

COSTS = {
    "19BPS": {"fee": 0.00075, "slip": 0.00020, "round_trip_bps": 19},
    "32BPS": {"fee": 0.00110, "slip": 0.00050, "round_trip_bps": 32},
    "40BPS": {"fee": 0.00150, "slip": 0.00050, "round_trip_bps": 40},
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def funding_zscore(current: float, previous: list[float] | np.ndarray) -> float | None:
    if len(previous) != FUNDING_LOOKBACK:
        return None
    arr = np.asarray(previous, dtype=float)
    if not np.isfinite(arr).all() or not np.isfinite(current):
        return None
    sigma = float(arr.std(ddof=0))
    if sigma <= 0:
        return None
    return float((current - float(arr.mean())) / sigma)


def contrarian_direction(zscore: float, prior_hour_return: float) -> str | None:
    if zscore >= FUNDING_Z_THRESHOLD and prior_hour_return >= PRICE_RETURN_THRESHOLD:
        return "SHORT"
    if zscore <= -FUNDING_Z_THRESHOLD and prior_hour_return <= -PRICE_RETURN_THRESHOLD:
        return "LONG"
    return None


def event_id(timestamp: int, rate: float, prereg_sha256: str) -> str:
    payload = f"{timestamp}|{rate:.16g}|{prereg_sha256}".encode()
    return hashlib.sha256(payload).hexdigest()[:24]


def validate_funding_cadence(index: pd.DatetimeIndex) -> None:
    deltas = index.to_series().diff().dropna().dt.total_seconds().to_numpy()
    if len(deltas) and not ((deltas >= 28799) & (deltas <= 28802)).all():
        raise ValueError("funding archive must contain one executed event every 8h (±2s timestamp jitter)")


def load_dataset(data_dir: Path):
    futures = pd.read_csv(data_dir / "futures_5m.csv")
    mark = pd.read_csv(data_dir / "mark_5m.csv")
    funding = pd.read_csv(data_dir / "funding_applies.csv")

    for df in (futures, mark):
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
        df.set_index("timestamp", inplace=True)
        df.sort_index(inplace=True)
        if df.index.has_duplicates or not df.index.is_monotonic_increasing:
            raise ValueError("market timestamps must be unique and increasing")
        if any(int(ts.timestamp()) % EXECUTION_SECONDS != 0 for ts in df.index):
            raise ValueError("market timestamps must be aligned to the 5m UTC grid")
        ohlc = df[["open", "high", "low", "close"]].astype(float)
        if not np.isfinite(ohlc.to_numpy()).all() or (ohlc <= 0).any().any():
            raise ValueError("market OHLC must be finite and positive")
        if (ohlc.high < ohlc[["open", "close", "low"]].max(axis=1)).any():
            raise ValueError("invalid market high")
        if (ohlc.low > ohlc[["open", "close", "high"]].min(axis=1)).any():
            raise ValueError("invalid market low")

    funding["timestamp"] = pd.to_datetime(funding["timestamp"], unit="s", utc=True)
    funding.set_index("timestamp", inplace=True)
    funding.sort_index(inplace=True)
    if funding.index.has_duplicates or not funding.index.is_monotonic_increasing:
        raise ValueError("funding timestamps must be unique and increasing")
    validate_funding_cadence(funding.index)
    if not np.isfinite(funding["rate"].astype(float).to_numpy()).all():
        raise ValueError("funding rates must be finite")

    common = futures.index.intersection(mark.index)
    execution = futures.loc[common].copy()
    mark_aligned = mark.loc[common, ["open", "high", "low", "close"]].copy()
    if not execution.index.equals(mark_aligned.index):
        raise ValueError("execution/mark alignment failure")
    if not len(execution):
        raise ValueError("empty common execution/mark data")
    return execution, mark_aligned, funding


def build_signal_bars(execution: pd.DataFrame) -> pd.DataFrame:
    bars = execution.resample("15min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    counts = execution["close"].resample("15min", label="left", closed="left").count()
    bars = bars.loc[counts[counts == 3].index].dropna()
    if bars.index.has_duplicates or not bars.index.is_monotonic_increasing:
        raise ValueError("15m signal bars must be unique and ordered")
    return bars


def build_hourly(signal15: pd.DataFrame) -> pd.DataFrame:
    hourly = signal15.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    )
    counts = signal15["close"].resample("1h", label="left", closed="left").count()
    return hourly.loc[counts[counts == 4].index].dropna()


def _split_for(ts: pd.Timestamp) -> str | None:
    for name, (start, end_exclusive) in SPLITS.items():
        if start <= ts < end_exclusive:
            return name
    return None


def funding_time_alignment(timestamp_seconds: int) -> tuple[pd.Timestamp, pd.Timestamp, int, pd.Timestamp]:
    # Funding archives can carry +/-seconds settlement offsets. Wait 5 minutes
    # for the executed rate, then enter strictly after that information time.
    decision_epoch = int(timestamp_seconds) + 300
    entry_epoch = (decision_epoch // 900 + 1) * 900
    signal_slot_epoch = entry_epoch - 900
    last_hour_open = (int(timestamp_seconds) // 3600) * 3600 - 3600
    return (
        pd.Timestamp(signal_slot_epoch, unit="s", tz="UTC"),
        pd.Timestamp(entry_epoch, unit="s", tz="UTC"),
        last_hour_open,
        pd.Timestamp(decision_epoch, unit="s", tz="UTC"),
    )


def _has_contiguous_horizon(index: pd.DatetimeIndex, start: pd.Timestamp) -> bool:
    expected = pd.date_range(start=start, periods=MAX_HOLD_15M_BARS * 3, freq="5min")
    return expected.isin(index).all()


def generate_decisions(
    signal15: pd.DataFrame,
    execution: pd.DataFrame,
    mark: pd.DataFrame,
    funding: pd.DataFrame,
    prereg_sha256: str,
) -> tuple[list[dict], dict[str, dict[int, dict]]]:
    hourly = build_hourly(signal15)
    hourly_pos = {int(t.timestamp()): i for i, t in enumerate(hourly.index)}
    signal_pos = {int(t.timestamp()): i for i, t in enumerate(signal15.index)}
    funding_rates = funding["rate"].astype(float).to_numpy()
    funding_ts = [int(t.timestamp()) for t in funding.index]
    records: list[dict] = []
    candidates: dict[str, dict[int, dict]] = {k: {} for k in SPLITS}

    for n, (ts, rate) in enumerate(zip(funding_ts, funding_rates)):
        event_ts = pd.Timestamp(ts, unit="s", tz="UTC")
        split = _split_for(event_ts)
        rec = {
            "schema": SCHEMA, "event_id": event_id(ts, float(rate), prereg_sha256),
            "funding_timestamp": event_ts.isoformat(), "funding_rate": float(rate),
            "split": split, "status": "NO_TRADE", "reason": None,
            "funding_lookback_n": min(n, FUNDING_LOOKBACK),
            "funding_zscore": None, "prior_1h_return": None, "atr14_1h": None,
            "direction": None, "signal_time": None, "signal_slot_time": None, "decision_time": None, "entry_time": None,
            "candidate_id": None, "outcome": None,
        }
        if split is None:
            rec["status"], rec["reason"] = "OUTSIDE_EVALUATION", "OUTSIDE_FROZEN_SPLITS"
            records.append(rec); continue
        if n < FUNDING_LOOKBACK:
            rec["reason"] = "FUNDING_LOOKBACK_WARMUP"
            records.append(rec); continue
        z = funding_zscore(float(rate), funding_rates[n-FUNDING_LOOKBACK:n].tolist())
        if z is None:
            rec["reason"] = "FUNDING_STD_ZERO_OR_INVALID"
            records.append(rec); continue
        rec["funding_zscore"] = z

        signal_slot_ts, aligned_entry_ts, last_hour_open, decision_ts = funding_time_alignment(ts)
        j = hourly_pos.get(last_hour_open)
        if j is None or j < ATR_PERIODS:
            rec["reason"] = "HOURLY_ATR_WARMUP_OR_MISSING"
            records.append(rec); continue
        recent_hour_starts = [int(x.timestamp()) for x in hourly.index[j-ATR_PERIODS:j+1]]
        if any(b-a != 3600 for a,b in zip(recent_hour_starts, recent_hour_starts[1:])):
            rec["reason"] = "HOURLY_DATA_GAP"
            records.append(rec); continue
        previous_close = float(hourly.close.iloc[j-1])
        current_close = float(hourly.close.iloc[j])
        prior_return = current_close / previous_close - 1.0
        rec["prior_1h_return"] = prior_return

        true_ranges = []
        for k in range(j-ATR_PERIODS+1, j+1):
            high = float(hourly.high.iloc[k]); low = float(hourly.low.iloc[k])
            prev_close = float(hourly.close.iloc[k-1])
            true_ranges.append(max(high-low, abs(high-prev_close), abs(low-prev_close)))
        atr = float(np.mean(true_ranges))
        rec["atr14_1h"] = atr

        direction = contrarian_direction(z, prior_return)
        if direction is None:
            if abs(z) < FUNDING_Z_THRESHOLD:
                rec["reason"] = "FUNDING_NOT_EXTREME"
            elif abs(prior_return) < PRICE_RETURN_THRESHOLD:
                rec["reason"] = "PRICE_MOVE_BELOW_THRESHOLD"
            else:
                rec["reason"] = "FUNDING_PRICE_DIRECTION_MISMATCH"
            records.append(rec); continue

        sig_idx = signal_pos.get(int(signal_slot_ts.timestamp()))
        if sig_idx is None:
            rec["reason"] = "NO_COMPLETE_SIGNAL_BAR_AT_FUNDING_TIME"
            records.append(rec); continue
        entry_idx = sig_idx + 1
        if entry_idx >= len(signal15):
            rec["status"], rec["reason"] = "CENSORED", "NO_NEXT_15M_ENTRY_BAR"
            records.append(rec); continue
        entry_ts = signal15.index[entry_idx]
        if entry_ts != aligned_entry_ts or entry_ts <= event_ts:
            rec["status"], rec["reason"] = "CENSORED", "NONCONTIGUOUS_NEXT_15M_ENTRY"
            records.append(rec); continue

        split_start, split_end = SPLITS[split]
        if entry_ts + pd.Timedelta(hours=24) > split_end:
            rec["status"], rec["reason"] = "CENSORED", "SPLIT_BOUNDARY_WITHIN_MAX_HOLD"
            records.append(rec); continue
        if not _has_contiguous_horizon(execution.index, entry_ts) or not _has_contiguous_horizon(mark.index, entry_ts):
            rec["status"], rec["reason"] = "CENSORED", "DATA_GAP_WITHIN_24H_OUTCOME_HORIZON"
            records.append(rec); continue

        entry_price = float(signal15.open.iloc[entry_idx])
        stop_distance = STOP_ATR_MULTIPLE * atr
        stop_pct = stop_distance / entry_price
        if stop_pct < MIN_STOP_PCT:
            rec["status"], rec["reason"] = "RISK_REJECTED", "STOP_DISTANCE_BELOW_0_25_PERCENT"
            records.append(rec); continue
        side = 1 if direction == "LONG" else -1
        stop = entry_price - side * stop_distance
        target = entry_price + side * stop_distance * TARGET_R
        cid = rec["event_id"]
        rec.update({
            "status": "CANDIDATE", "reason": "FUNDING_CROWDING_AND_MOMENTUM_CONFIRMED",
            "direction": direction, "signal_time": decision_ts.isoformat(),
            "signal_slot_time": signal_slot_ts.isoformat(),
            "decision_time": decision_ts.isoformat(),
            "entry_time": entry_ts.isoformat(), "candidate_id": cid,
        })
        candidates[split][sig_idx] = {
            "direction": direction, "stop": stop, "target": target,
            "regime": "funding_crowding_reversal", "family": FAMILY,
            "candidate_id": cid, "signal_time": decision_ts.isoformat(),
            "signal_slot_time": signal_slot_ts.isoformat(),
            "decision_time": decision_ts.isoformat(),
            "entry_time": entry_ts.isoformat(), "funding_timestamp": event_ts.isoformat(),
        }
        records.append(rec)
    return records, candidates


def contiguous_signal_segments(signal15: pd.DataFrame) -> list[pd.DatetimeIndex]:
    idx = signal15.index
    if not len(idx):
        return []
    breaks = [0]
    for i in range(1, len(idx)):
        if (idx[i] - idx[i-1]).total_seconds() != 900:
            breaks.append(i)
    breaks.append(len(idx))
    return [idx[breaks[i]:breaks[i+1]] for i in range(len(breaks)-1)]


def run_split(
    split: str,
    signal15: pd.DataFrame,
    execution: pd.DataFrame,
    mark: pd.DataFrame,
    funding: pd.DataFrame,
    candidate_map: dict[int, dict],
    cfg,
    simulator,
) -> tuple[list[dict], list[dict]]:
    trades_all: list[dict] = []
    segment_curves = []
    candidate_by_id = {v["candidate_id"]: (k, v) for k, v in candidate_map.items()}
    warmup_ids: set[str] = set()
    for segment in contiguous_signal_segments(signal15):
        if len(segment) < 251:
            for _, candidate in candidate_by_id.values():
                if pd.Timestamp(candidate["signal_slot_time"]) in segment:
                    warmup_ids.add(candidate["candidate_id"])
            continue
        seg15 = signal15.loc[segment].copy()
        seg_exec = execution.loc[execution.index.floor("15min").isin(segment)].copy()
        seg_mark = mark.loc[seg_exec.index].copy()
        if len(seg_exec) != len(seg_mark) or not seg_exec.index.equals(seg_mark.index):
            raise ValueError("segment execution/mark timestamps do not match")
        bucket_counts = seg_exec["close"].resample("15min", label="left", closed="left").count()
        if not (bucket_counts == 3).all():
            raise ValueError("segment contains incomplete 15m execution bucket")
        local_map = {}
        for global_idx, candidate in candidate_map.items():
            signal_time = pd.Timestamp(candidate["signal_slot_time"])
            if signal_time in seg15.index:
                local_idx = int(seg15.index.get_loc(signal_time))
                if local_idx >= 249:
                    local_map[local_idx] = candidate
                else:
                    warmup_ids.add(candidate["candidate_id"])
        if not local_map:
            continue
        tr, curve = simulator.backtest(
            seg15, cfg, mark_df=seg_mark, funding_df=funding,
            execution_df=seg_exec, candidate_map=local_map,
        )
        if len(tr):
            trades_all.extend(tr.to_dict("records"))
        if len(curve):
            segment_curves.append(curve)
    executed_ids = {str(t.get("candidate_id")) for t in trades_all}
    if len(executed_ids) != len(trades_all) or "None" in executed_ids:
        raise ValueError("simulator outcome candidate identity is missing or duplicated")
    outcomes = []
    for cid, (sig_idx, candidate) in candidate_by_id.items():
        if cid in executed_ids:
            continue
        entry_time = pd.Timestamp(candidate["entry_time"])
        overlap = False
        for trade in trades_all:
            t_entry = pd.Timestamp(trade["entry_time"])
            t_exit = pd.Timestamp(trade["t"])
            if t_entry <= entry_time <= t_exit:
                overlap = True
                break
        if cid in warmup_ids:
            status, reason = "ENGINE_WARMUP", "INSUFFICIENT_CONTIGUOUS_15M_WARMUP"
        elif overlap:
            status, reason = "OVERLAP_EXCLUDED", "POSITION_ALREADY_OPEN"
        else:
            status, reason = "SIMULATOR_NOT_FILLED", "UNEXPLAINED_SIMULATOR_NONFILL"
        outcomes.append({
            "candidate_id": cid, "status": status, "reason": reason,
            "signal_time": candidate["signal_time"], "signal_slot_time": candidate["signal_slot_time"],
            "entry_time": entry_time.isoformat(),
        })
    return trades_all, outcomes


def summarize_trades(trades: list[dict], split: str, cost_name: str, bootstrap_seed: int = 20261221) -> dict:
    if not trades:
        return {"split": split, "cost": cost_name, "trades": 0, "win_rate": None,
                "mean_net_R": None, "total_net_R": 0.0, "profit_factor": None,
                "bootstrap_mean_net_R_95ci": None, "bootstrap_status": "INSUFFICIENT_EVIDENCE"}
    pnl = np.asarray([float(t["pnl"]) for t in trades], dtype=float)
    Rs = np.asarray([float(t["R"]) for t in trades], dtype=float)
    wins = pnl > 0
    gross_win = float(pnl[wins].sum())
    gross_loss = float(abs(pnl[~wins].sum()))
    months: dict[str, list[float]] = {}
    for t in trades:
        entry = pd.Timestamp(t["entry_time"])
        key = entry.strftime("%Y-%m")
        months.setdefault(key, []).append(float(t["R"]))
    ci = None
    boot_status = "INSUFFICIENT_EVIDENCE"
    if len(trades) >= 30 and len(months) >= 6:
        keys = sorted(months)
        rng = np.random.default_rng(bootstrap_seed)
        samples = []
        for _ in range(5000):
            chosen = rng.choice(keys, size=len(keys), replace=True)
            values = [x for key in chosen for x in months[str(key)]]
            samples.append(float(np.mean(values)))
        ci = [float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))]
        boot_status = "COMPUTED"
    return {
        "split": split, "cost": cost_name, "trades": len(trades),
        "win_count": int(wins.sum()), "loss_or_zero_count": int((~wins).sum()),
        "win_rate": float(wins.mean()), "mean_net_R": float(Rs.mean()),
        "total_net_R": float(Rs.sum()),
        "profit_factor": (gross_win / gross_loss if gross_loss > 0 else ("INF" if gross_win > 0 else None)),
        "gross_positive_pnl": gross_win, "gross_negative_pnl_abs": gross_loss,
        "distinct_entry_months": len(months), "bootstrap_mean_net_R_95ci": ci,
        "bootstrap_status": boot_status,
        "exit_reasons": dict(pd.Series([str(t["reason"]) for t in trades]).value_counts()),
        "funding_pnl_total": float(sum(float(t.get("funding_pnl", 0.0)) for t in trades)),
    }


def hash_chain(records: list[dict]) -> list[dict]:
    prev = "0" * 64
    out = []
    for raw in records:
        rec = dict(raw)
        rec["previous_event_hash"] = prev
        digest = hashlib.sha256(canonical_json(rec).encode("utf-8")).hexdigest()
        rec["event_hash"] = digest
        out.append(rec)
        prev = digest
    return out


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, (np.integer, np.floating, np.bool_)):
        return value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value
