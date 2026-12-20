"""CER-01 isolated causal research detector. No Mother or execution authority."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import math
import json
from pathlib import Path
from typing import Iterable, Sequence

from forward.universal_indicator_engine_v1 import (
    OHLCVBar, calculate_atr_series, normalize_bars,
)

ENGINE_VERSION = "cer-01.1.0"
TIMEFRAME_SECONDS = 900
TIMEFRAME_MILLISECONDS = 900_000
AUTHORITY = {
    "candidate_generation_authorized": False,
    "mother_selection_eligible": False,
    "execution_enabled": False,
    "orders_placed": False,
}


@dataclass(frozen=True)
class ResearchEvent:
    schema: str
    engine_version: str
    episode_start_ts: int
    expansion_ts: int
    retest_ts: int
    entry_ts: int
    direction: str
    boundary: float
    entry: float
    stop: float
    target: float
    risk: float
    status: str = "ENTRY_DEFINED"
    authority: dict = None

    def to_record(self) -> dict:
        row = asdict(self)
        row["record_type"] = "CANDIDATE"
        row["record_id"] = _record_id(
            "CANDIDATE", self.episode_start_ts,
            f"{self.expansion_ts}:{self.direction}",
        )
        row["authority"] = dict(AUTHORITY)
        return row


@dataclass(frozen=True)
class DetectionResult:
    events: tuple[ResearchEvent, ...]
    invalidations: tuple[dict, ...]
    authority: dict


def _record_id(record_type: str, episode_start_ts: int, discriminator: str) -> str:
    payload = f"cer-01.1.0|{record_type}|{episode_start_ts}|{discriminator}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _atr_before(atr_series: Sequence[float | None], end: int) -> float | None:
    if end <= 0 or end - 1 >= len(atr_series):
        return None
    return atr_series[end - 1]


def _compression_ratio_at(bars: Sequence[OHLCVBar], atr_series: Sequence[float | None], index: int) -> float | None:
    if index < 20:
        return None
    atr = _atr_before(atr_series, index)
    if atr is None or atr <= 0:
        return None
    prior = bars[index - 20:index]
    return (max(x.high for x in prior) - min(x.low for x in prior)) / atr


def _end_of_compression_episode(bars: Sequence[OHLCVBar], atr_series: Sequence[float | None], start: int) -> int:
    last = start
    while last + 1 < len(bars):
        ratio = _compression_ratio_at(bars, atr_series, last + 1)
        if ratio is None or ratio > 3.0:
            break
        last += 1
    return last


def detect_events(rows: Iterable[OHLCVBar | dict]) -> DetectionResult:
    """Evaluate closed 15m candles only; reject gaps rather than bridge them."""
    bars = normalize_bars(rows)
    if len(bars) > 1:
        step = bars[1].timestamp - bars[0].timestamp
        if step not in (TIMEFRAME_SECONDS, TIMEFRAME_MILLISECONDS):
            raise ValueError("unsupported_15m_timestamp_unit")
        for i in range(1, len(bars)):
            if bars[i].timestamp - bars[i - 1].timestamp != step:
                raise ValueError("candle_gap_detected")
    atr_series = calculate_atr_series(bars, 14)
    events: list[ResearchEvent] = []
    invalidations: list[dict] = []
    claimed_expansions: set[int] = set()
    i = 20
    while i < len(bars):
        ratio = _compression_ratio_at(bars, atr_series, i)
        if ratio is None or ratio > 3.0:
            i += 1
            continue
        # A compressed observation following another compressed observation
        # belongs to the existing episode and cannot seed a second trial.
        previous_ratio = _compression_ratio_at(bars, atr_series, i - 1) if i > 20 else None
        # The first available compressed observation may be left-censored:
        # without a known prior non-compressed state, it cannot seed an episode.
        if previous_ratio is None or previous_ratio <= 3.0:
            i += 1
            continue

        start = i
        episode_end = _end_of_compression_episode(bars, atr_series, start)
        expansion_idx = None
        direction = None
        boundary = None
        expansion_atr = None
        # First qualifying expansion within the next eight closed candles.
        for j in range(start + 1, min(start + 9, len(bars))):
            a = _atr_before(atr_series, j)
            if a is None or a <= 0:
                continue
            window = bars[j - 20:j]
            upper, lower = max(x.high for x in window), min(x.low for x in window)
            if bars[j].close >= upper + 0.10 * a:
                expansion_idx, direction, boundary, expansion_atr = j, "LONG", upper, a
                break
            if bars[j].close <= lower - 0.10 * a:
                expansion_idx, direction, boundary, expansion_atr = j, "SHORT", lower, a
                break
        if expansion_idx is None:
            # Do not call a truncated forward window a failed hypothesis.
            complete_window = len(bars) - 1 >= start + 8
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": "NO_EXPANSION_WITHIN_8_BARS" if complete_window else "EXPANSION_WINDOW_INCOMPLETE",
                "status": "INVALIDATED" if complete_window else "CENSORED",
            })
            i = episode_end + 1
            continue

        # A breakout candle belongs to one underlying event, even when two
        # distinct compression episodes have overlapping forward windows.
        if expansion_idx in claimed_expansions:
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": "DUPLICATE_UNDERLYING_BREAKOUT_EPISODE",
                "status": "INVALIDATED",
            })
            i = episode_end + 1
            continue
        claimed_expansions.add(expansion_idx)

        retest_idx = None
        invalid = None
        for k in range(expansion_idx + 1, min(expansion_idx + 6, len(bars))):
            b = bars[k]
            if direction == "LONG":
                if b.close < boundary:
                    invalid = "CLOSE_BACK_THROUGH_BOUNDARY"
                    break
                touched = (boundary - 0.25 * expansion_atr) <= b.low <= (boundary + 0.25 * expansion_atr)
                held = b.close >= boundary
            else:
                if b.close > boundary:
                    invalid = "CLOSE_BACK_THROUGH_BOUNDARY"
                    break
                touched = (boundary - 0.25 * expansion_atr) <= b.high <= (boundary + 0.25 * expansion_atr)
                held = b.close <= boundary
            if touched and held:
                retest_idx = k
                break
        if retest_idx is None:
            complete_window = len(bars) - 1 >= expansion_idx + 5
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": invalid or ("NO_RETEST_WITHIN_5_BARS" if complete_window else "RETEST_WINDOW_INCOMPLETE"),
                "status": "INVALIDATED" if invalid is not None or complete_window else "CENSORED",
            })
            i = episode_end + 1
            continue

        if retest_idx + 1 >= len(bars):
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": "ENTRY_CANDLE_UNAVAILABLE",
                "status": "CENSORED",
            })
            i = episode_end + 1
            continue
        entry_bar = bars[retest_idx + 1]
        a = _atr_before(atr_series, retest_idx)
        if a is None or a <= 0:
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": "ATR_UNAVAILABLE_AT_RETEST",
                "status": "INVALIDATED",
            })
            i = episode_end + 1
            continue
        retest = bars[retest_idx]
        stop = retest.low - 0.5 * a if direction == "LONG" else retest.high + 0.5 * a
        entry = entry_bar.open
        risk = entry - stop if direction == "LONG" else stop - entry
        if risk <= 0:
            invalidations.append({
                "episode_start_ts": bars[start].timestamp,
                "reason": "INVALID_RISK_GEOMETRY",
                "status": "INVALIDATED",
            })
            i = episode_end + 1
            continue
        target = entry + 2.0 * risk if direction == "LONG" else entry - 2.0 * risk
        events.append(ResearchEvent(
            schema="hes.cer01.research_event.v1",
            engine_version=ENGINE_VERSION,
            episode_start_ts=bars[start].timestamp,
            expansion_ts=bars[expansion_idx].timestamp,
            retest_ts=retest.timestamp,
            entry_ts=entry_bar.timestamp,
            direction=direction,
            boundary=float(boundary),
            entry=float(entry),
            stop=float(stop),
            target=float(target),
            risk=float(risk),
        ))
        # Consume this compression/breakout episode; no repeated event labels.
        i = episode_end + 1

    return DetectionResult(tuple(events), tuple(invalidations), dict(AUTHORITY))


def resolve_bar(direction: str, stop: float, target: float, bar: OHLCVBar) -> dict | None:
    """Conservative OHLC resolution: stop-first on same-bar ambiguity; adverse stop gaps."""
    if direction not in ("LONG", "SHORT"):
        raise ValueError("invalid_direction")
    if direction == "LONG":
        stop_hit, target_hit = bar.low <= stop, bar.high >= target
        if stop_hit:
            return {"outcome": "STOP", "fill": min(bar.open, stop)}
        if target_hit:
            return {"outcome": "TARGET", "fill": target}
    else:
        stop_hit, target_hit = bar.high >= stop, bar.low <= target
        if stop_hit:
            return {"outcome": "STOP", "fill": max(bar.open, stop)}
        if target_hit:
            return {"outcome": "TARGET", "fill": target}
    return None


def jsonl_record(event: ResearchEvent | dict) -> str:
    row = event.to_record() if isinstance(event, ResearchEvent) else dict(event)
    row["authority"] = dict(AUTHORITY)
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)


def append_research_journal(path: str | Path, records: Iterable[ResearchEvent | dict]) -> int:
    """Append deterministic records only to an explicitly supplied research path."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [jsonl_record(x) for x in records]
    with target.open("a", encoding="utf-8", newline="\\n") as handle:
        for line in lines:
            handle.write(line + "\\n")
    return len(lines)


def detection_journal_records(result: DetectionResult) -> tuple[dict, ...]:
    """Serialize every detected Candidate and every episode invalidation/censoring."""
    rows: list[dict] = []
    for event in result.events:
        rows.append(event.to_record())
    for item in result.invalidations:
        row = dict(item)
        episode_start = row.get("episode_start_ts")
        reason = row.get("reason")
        if not isinstance(episode_start, int) or not isinstance(reason, str) or not reason:
            raise ValueError("invalid_invalidation_record")
        status = row.get("status", "INVALIDATED")
        if status not in ("INVALIDATED", "CENSORED"):
            raise ValueError("invalid_invalidation_status")
        row.update({
            "schema": "hes.cer01.research_invalidation.v1",
            "engine_version": ENGINE_VERSION,
            "record_type": "INVALIDATION",
            "record_id": _record_id("INVALIDATION", episode_start, reason),
            "status": status,
            "authority": dict(AUTHORITY),
        })
        rows.append(row)
    rows.sort(key=lambda x: (x.get("episode_start_ts", 0), x["record_type"], x["record_id"]))
    return tuple(rows)


def append_detection_journal(path: str | Path, result: DetectionResult) -> int:
    """Idempotently append all Candidates and invalidations to a research-only JSONL."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing_ids: set[str] = set()
    if target.exists():
        with target.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"journal_corrupt_line:{line_number}") from exc
                record_id = record.get("record_id") if isinstance(record, dict) else None
                if not isinstance(record_id, str) or not record_id:
                    raise ValueError(f"journal_record_id_missing:{line_number}")
                existing_ids.add(record_id)
    pending = [row for row in detection_journal_records(result) if row["record_id"] not in existing_ids]
    lines = [json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) for row in pending]
    if lines:
        with target.open("a", encoding="utf-8", newline="\\n") as handle:
            for line in lines:
                handle.write(line + "\\n")
    return len(lines)


def resolve_event(event: ResearchEvent, future_bars: Sequence[OHLCVBar], max_bars: int = 32) -> dict:
    """Resolve at most 32 post-entry closed bars; preserve unresolved events as censored."""
    if max_bars != 32:
        raise ValueError("cer01_max_horizon_is_frozen")
    if event.direction not in ("LONG", "SHORT") or not all(
        isinstance(x, (int, float)) and math.isfinite(float(x))
        for x in (event.entry, event.stop, event.target, event.risk)
    ):
        raise ValueError("invalid_event_geometry")
    if event.risk <= 0:
        raise ValueError("invalid_event_geometry")
    if event.direction == "LONG" and not (event.stop < event.entry < event.target):
        raise ValueError("invalid_event_geometry")
    if event.direction == "SHORT" and not (event.target < event.entry < event.stop):
        raise ValueError("invalid_event_geometry")

    ordered = normalize_bars(future_bars[:32])
    if not ordered or ordered[0].timestamp != event.entry_ts:
        return {"outcome": "CENSORED", "reason": "ENTRY_BAR_MISSING"}
    step = None
    for index, bar in enumerate(ordered, start=1):
        if index == 1:
            if bar.timestamp != event.entry_ts:
                return {"outcome": "CENSORED", "reason": "ENTRY_BAR_MISSING"}
        else:
            delta = bar.timestamp - ordered[index - 2].timestamp
            if step is None:
                step = delta
                if step not in (TIMEFRAME_SECONDS, TIMEFRAME_MILLISECONDS):
                    raise ValueError("unsupported_15m_timestamp_unit")
            elif delta != step:
                return {"outcome": "CENSORED", "reason": "CANDLE_GAP"}
        resolved = resolve_bar(event.direction, event.stop, event.target, bar)
        if resolved is not None:
            move = (resolved["fill"] - event.entry) if event.direction == "LONG" else (event.entry - resolved["fill"])
            return {
                "outcome": resolved["outcome"],
                "fill": resolved["fill"],
                "gross_r": move / event.risk,
                "bars_held": index,
                "censored": False,
            }
    return {"outcome": "CENSORED", "reason": "MAX_HOLD_OR_INSUFFICIENT_FUTURE_BARS",
            "bars_observed": len(ordered), "censored": True}
