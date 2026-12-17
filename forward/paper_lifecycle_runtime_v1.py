"""Opt-in runtime adapter connecting evaluator candidates to the Paper lifecycle bridge.

No live execution. The adapter reuses the existing candidate journal, ledger,
next-bar fill engine, lifecycle bridge, and RiskGate portfolio check.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import stat
from typing import Any

from core.execution.paper_adapter import PaperExecutionAdapter
from .paper_lifecycle_bridge_v1 import (
    MAX_PAPER_ENTRIES_PER_UTC_DAY,
    MAX_PAPER_MARKET_DATA_AGE_SECONDS,
    PaperLifecycleBridgeV1,
    PaperLifecycleResult,
    build_portfolio_exposure_check,
)
from .paper_next_bar_fill_v1 import PaperNextBarFillEngineV1, paper_candidate_route_error
from .paper_position_ledger_v1 import CLOSED, OPENED, PaperPortfolioSnapshot, PaperPositionLedgerV1
from .risk_gate_v1 import RiskCheck
from .sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_entries, read_jsonl_records


@dataclass(frozen=True)
class PaperLifecycleRuntimeResult:
    status: str
    reason_codes: tuple[str, ...]
    processed_candidate_ids: tuple[str, ...]
    lifecycle_results: tuple[PaperLifecycleResult, ...]
    snapshot: PaperPortfolioSnapshot | None
    portfolio_check: RiskCheck | None
    entries_today: int | None = None
    max_entries_per_utc_day: int | None = None

    def as_dict(self) -> dict[str, Any]:
        check = self.portfolio_check
        snapshot = self.snapshot
        return {
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "processed_candidate_ids": list(self.processed_candidate_ids),
            "entries_today": self.entries_today,
            "max_entries_per_utc_day": self.max_entries_per_utc_day,
            "lifecycle_results": [
                {
                    "status": item.status,
                    "reason_codes": list(item.reason_codes),
                    "candidate_event_id": item.candidate_event_id,
                    "position_id": item.position_id,
                    "fill_price": str(item.fill_price) if item.fill_price is not None else None,
                    "exit_price": str(item.exit_price) if item.exit_price is not None else None,
                    "processed_bars": item.processed_bars,
                }
                for item in self.lifecycle_results
            ],
            "portfolio_check": (
                {
                    "name": check.name,
                    "state": check.state,
                    "evidence_ref": check.evidence_ref,
                    "observed_at": check.observed_at.isoformat(),
                }
                if check is not None else None
            ),
            "snapshot": (
                {
                    "status": snapshot.status,
                    "equity": str(snapshot.equity),
                    "realized_pnl": str(snapshot.realized_pnl),
                    "unrealized_pnl": str(snapshot.unrealized_pnl),
                    "gross_exposure": str(snapshot.gross_exposure),
                    "open_risk_to_stop": str(snapshot.open_risk_to_stop),
                    "open_position_count": len(snapshot.open_positions),
                    "open_positions": [{
                        "position_id": position.position_id,
                        "symbol": position.symbol,
                        "timeframe": position.timeframe,
                        "side": position.side,
                        "quantity": str(position.quantity),
                        "entry_price": str(position.entry_price),
                        "stop_price": str(position.stop_price),
                        "take_profit": str(position.take_profit),
                        "opened_at": position.opened_at,
                        "entry_fee": str(position.entry_fee),
                        "estimated_exit_cost": str(position.estimated_exit_cost),
                        "source_event_id": position.source_event_id,
                    } for position in snapshot.open_positions],
                    "event_count": snapshot.event_count,
                    "reason_codes": list(snapshot.reason_codes),
                }
                if snapshot is not None else None
            ),
            "execution_enabled": False,
            "orders_placed": False,
        }


def _as_datetime(value: datetime | int | float) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("PAPER_RUNTIME_OBSERVED_AT_INVALID")
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(value, timezone.utc)
    raise ValueError("PAPER_RUNTIME_OBSERVED_AT_INVALID")


def _safe_regular_file(path: Path, *, required: bool) -> bool:
    try:
        for parent in (path, *path.parents):
            if parent.is_symlink():
                return False
        if not path.exists():
            return not required
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


def _event_epoch(value: Any) -> int:
    if not isinstance(value, str):
        raise ValueError("PAPER_RUNTIME_LEDGER_EVENT_TIME_INVALID")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("PAPER_RUNTIME_LEDGER_EVENT_TIME_INVALID")
    return int(parsed.timestamp())


def _unknown_check(observed_at: datetime, reason: str) -> RiskCheck:
    safe_reason = "".join(ch for ch in str(reason) if ch.isalnum() or ch in "_:-")[:120]
    return RiskCheck(
        "portfolio_exposure",
        "UNKNOWN",
        "paper-runtime:v1;state=UNKNOWN;detail=" + (safe_reason or "EVIDENCE_INVALID"),
        observed_at,
    )


def _result(
    status: str,
    observed_at: datetime,
    reason_codes: tuple[str, ...] = (),
    *,
    processed: tuple[str, ...] = (),
    lifecycle: tuple[PaperLifecycleResult, ...] = (),
    snapshot: PaperPortfolioSnapshot | None = None,
    check: RiskCheck | None = None,
    entries_today: int | None = None,
    max_entries_per_utc_day: int | None = None,
) -> PaperLifecycleRuntimeResult:
    return PaperLifecycleRuntimeResult(
        status, reason_codes, processed, lifecycle, snapshot, check,
        entries_today, max_entries_per_utc_day,
    )


def run_paper_lifecycle_runtime(
    *,
    candidates_path: str | Path,
    ledger_path: str | Path,
    config_path: str | Path,
    bars: Sequence[Mapping[str, Any]],
    observed_at: datetime | int,
    freshness_reference_at: datetime | int | None = None,
    execution_adapter: PaperExecutionAdapter | None = None,
) -> PaperLifecycleRuntimeResult:
    """Process only immediate next-bar candidates and return current RiskGate evidence.

    Disabled-by-default: no files are created or changed until the operator
    explicitly enables the integration and supplies a positive watermark.
    A missing ledger is never silently initialized or interpreted as empty.
    """
    try:
        observed = _as_datetime(observed_at)
        freshness_reference = (
            _as_datetime(freshness_reference_at)
            if freshness_reference_at is not None else observed
        )
    except (TypeError, ValueError, OverflowError):
        fallback = datetime.now(timezone.utc)
        return _result(
            "BLOCKED", fallback, ("PAPER_RUNTIME_OBSERVED_AT_INVALID",),
            check=_unknown_check(fallback, "OBSERVED_AT_INVALID"),
        )

    try:
        cfg_file = Path(config_path)
        if not _safe_regular_file(cfg_file, required=True):
            return _result(
                "DISABLED", observed, ("PAPER_RUNTIME_CONFIG_UNAVAILABLE",)
            )
        config = json.loads(cfg_file.read_text(encoding="utf-8"))
        if not isinstance(config, Mapping):
            raise ValueError("PAPER_RUNTIME_CONFIG_INVALID")
        bridge_config = config.get("paper_lifecycle_bridge", {})
        if not isinstance(bridge_config, Mapping):
            raise ValueError("PAPER_RUNTIME_CONFIG_INVALID")
        if bridge_config.get("enabled") is not True:
            return _result("DISABLED", observed)

        watermark = bridge_config.get("activation_watermark_epoch")
        if type(watermark) is not int or watermark <= 0:
            return _result(
                "BLOCKED", observed, ("PAPER_ACTIVATION_WATERMARK_INVALID",),
                check=_unknown_check(observed, "ACTIVATION_WATERMARK_INVALID"),
            )

        scope = config.get("scope")
        portfolio = config.get("portfolio_ledger")
        if not isinstance(scope, Mapping) or not isinstance(portfolio, Mapping):
            raise ValueError("PAPER_RUNTIME_SCOPE_OR_PORTFOLIO_INVALID")
        source = scope.get("source")
        symbol = scope.get("symbol")
        timeframe = scope.get("timeframe")
        if not all(isinstance(value, str) and value for value in (source, symbol, timeframe)):
            raise ValueError("PAPER_RUNTIME_SCOPE_INVALID")
        if timeframe != "15m":
            raise ValueError("PAPER_RUNTIME_TIMEFRAME_UNSUPPORTED")

        if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)) or not bars:
            raise ValueError("PAPER_RUNTIME_BARS_MISSING")
        normalized_bars = list(bars)
        latest = normalized_bars[-1]
        if not isinstance(latest, Mapping):
            raise ValueError("PAPER_RUNTIME_LATEST_BAR_INVALID")
        latest_close = latest.get("close_time")
        latest_open = latest.get("open_time")
        if type(latest_close) is not int or type(latest_open) is not int:
            raise ValueError("PAPER_RUNTIME_LATEST_BAR_TIME_INVALID")
        if (
            latest.get("closed") is not True
            or latest.get("source") != source
            or latest.get("symbol") != symbol
            or latest.get("timeframe") != timeframe
            or latest_close - latest_open not in (899, 900)
        ):
            raise ValueError("PAPER_RUNTIME_LATEST_BAR_IDENTITY_INVALID")
        market_observed = datetime.fromtimestamp(latest_close, timezone.utc)
        max_age = bridge_config.get("market_data_max_age_seconds", 900)
        if (
            type(max_age) is not int
            or max_age < 1
            or max_age > MAX_PAPER_MARKET_DATA_AGE_SECONDS
        ):
            raise ValueError("PAPER_RUNTIME_MAX_AGE_INVALID")
        age = (freshness_reference - market_observed).total_seconds()
        if market_observed > observed or age < 0 or age > max_age:
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_MARKET_DATA_STALE_OR_FUTURE",),
                check=_unknown_check(observed, "MARKET_DATA_STALE_OR_FUTURE"),
            )

        ledger_file = Path(ledger_path)
        if not _safe_regular_file(ledger_file, required=True):
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_LEDGER_MISSING_OR_UNSAFE",),
                check=_unknown_check(observed, "LEDGER_MISSING_OR_UNSAFE"),
            )
        candidate_file = Path(candidates_path)
        if not _safe_regular_file(candidate_file, required=False):
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_CANDIDATE_JOURNAL_UNSAFE",),
                check=_unknown_check(observed, "CANDIDATE_JOURNAL_UNSAFE"),
            )

        candidate_read_limit = bridge_config.get("candidate_journal_read_limit", 2048)
        if type(candidate_read_limit) is not int or not 1 <= candidate_read_limit <= 10000:
            raise ValueError("PAPER_RUNTIME_CANDIDATE_READ_LIMIT_INVALID")
        if candidate_file.exists() or has_sealed_segments(candidate_file):
            # Bounded hot-path read: an open position older than this window
            # cannot be reconstructed safely and therefore blocks fail-closed.
            candidate_rows = read_jsonl_records(
                candidate_file, limit=candidate_read_limit
            )
        else:
            candidate_rows = []
        if not isinstance(candidate_rows, list) or any(not isinstance(row, Mapping) for row in candidate_rows):
            raise ValueError("PAPER_RUNTIME_CANDIDATE_JOURNAL_INVALID")

        initial_equity = config.get("initial_simulated_equity_usdt")
        if initial_equity is None:
            raise ValueError("PAPER_RUNTIME_INITIAL_EQUITY_MISSING")
        if execution_adapter is not None and not isinstance(
            execution_adapter, PaperExecutionAdapter
        ):
            raise ValueError("PAPER_RUNTIME_EXECUTION_ADAPTER_INVALID")
        ledger = PaperPositionLedgerV1(ledger_file)
        engine = PaperNextBarFillEngineV1(
            ledger, config, execution_adapter=execution_adapter
        )
        bridge = PaperLifecycleBridgeV1(
            ledger,
            engine,
            initial_equity=initial_equity,
            activation_watermark=watermark,
            max_hold_seconds=bridge_config.get("max_hold_seconds", 86400),
        )
        mark_prices = {symbol: latest.get("close")}
        snapshot = ledger.replay(
            initial_equity=initial_equity,
            mark_prices=mark_prices,
            require_marks=True,
        )
        if snapshot.status != "VERIFIED":
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_LEDGER_REPLAY_BLOCKED",),
                snapshot=snapshot,
                check=_unknown_check(observed, "LEDGER_REPLAY_BLOCKED"),
            )

        by_id: dict[str, Mapping[str, Any]] = {}
        for row in candidate_rows:
            candidate_id = row.get("candidate_event_id") or row.get("event_id")
            if isinstance(candidate_id, str) and candidate_id:
                if candidate_id in by_id:
                    raise ValueError("PAPER_RUNTIME_DUPLICATE_CANDIDATE_ID")
                by_id[candidate_id] = row

        max_positions = portfolio.get("max_open_positions", 1)
        if type(max_positions) is not int or max_positions != 1:
            raise ValueError("PAPER_RUNTIME_OPEN_POSITION_CAPACITY_INVALID")
        if len(snapshot.open_positions) > max_positions:
            raise ValueError("PAPER_RUNTIME_OPEN_POSITION_CAPACITY_INVALID")
        open_ids = {position.source_event_id for position in snapshot.open_positions}
        # Derive whether a Paper position occupied this candle at its open from
        # the existing ledger history. This survives restart even if that
        # position closed later in the same candle; no second candidate may
        # retroactively enter at an already-consumed candle open.
        ledger_rows = [row for row, _raw in read_jsonl_entries(ledger_file)]
        opened_epochs: dict[str, int] = {}
        closed_epochs: dict[str, int] = {}
        for event in ledger_rows:
            position_id = event.get("position_id")
            if event.get("event_type") == OPENED:
                opened_epochs[position_id] = _event_epoch(event.get("opened_at"))
            elif event.get("event_type") == CLOSED:
                closed_epochs[position_id] = _event_epoch(event.get("closed_at"))
        position_occupied_bar_open = any(
            opened_at <= latest_open
            and (position_id not in closed_epochs or closed_epochs[position_id] > latest_open)
            for position_id, opened_at in opened_epochs.items()
        )
        max_daily_entries = bridge_config.get(
            "max_entries_per_utc_day", MAX_PAPER_ENTRIES_PER_UTC_DAY
        )
        if (
            type(max_daily_entries) is not int
            or max_daily_entries < 1
            or max_daily_entries > MAX_PAPER_ENTRIES_PER_UTC_DAY
        ):
            raise ValueError("PAPER_RUNTIME_DAILY_ENTRY_CAP_INVALID")
        current_utc_day = datetime.fromtimestamp(latest_open, timezone.utc).date()
        entries_today = sum(
            1 for opened_at in opened_epochs.values()
            if datetime.fromtimestamp(opened_at, timezone.utc).date() == current_utc_day
        )
        daily_cap_reached = entries_today >= max_daily_entries
        missing_open_ids = open_ids.difference(by_id)
        if missing_open_ids:
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_OPEN_CANDIDATE_IDENTITY_MISSING",),
                snapshot=snapshot,
                check=_unknown_check(observed, "OPEN_CANDIDATE_IDENTITY_MISSING"),
            )

        def eligible(row: Mapping[str, Any]) -> bool:
            candidate_time = row.get("candidate_time")
            return (
                type(candidate_time) is int
                and candidate_time > watermark
                and row.get("preapproval_paper_eligible") is True
                and row.get("execution_enabled") is False
                and row.get("orders_placed") is False
                and row.get("decision_authority") is False
                and row.get("risk_gate_bypass") is False
                and paper_candidate_route_error(row) is None
                and row.get("source") == source
                and row.get("symbol") == symbol
                and row.get("timeframe", "15m") == timeframe
                and row.get("direction") in ("LONG", "SHORT")
            )

        open_candidates = [by_id[candidate_id] for candidate_id in sorted(open_ids)]
        fresh_candidates = [
            row for row in candidate_rows
            if eligible(row)
            and row.get("candidate_time") == latest_close - 900
            and (row.get("candidate_event_id") or row.get("event_id")) not in open_ids
        ]
        # If a position was open at the start of this candle, do not open a
        # second candidate at the same candle's open even if the old position
        # exits later within that candle. If multiple fresh candidates compete
        # for one bar, do not choose arbitrarily; block and require upstream
        # consensus/routing to produce a single eligible candidate.
        if (
            not open_candidates and not position_occupied_bar_open
            and not daily_cap_reached and len(fresh_candidates) > 1
        ):
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_MULTIPLE_CANDIDATES_FOR_BAR",),
                snapshot=snapshot,
                check=_unknown_check(observed, "MULTIPLE_CANDIDATES_FOR_BAR"),
            )
        candidates_to_process = (
            open_candidates
            if open_candidates else
            fresh_candidates[:1]
            if not position_occupied_bar_open and not daily_cap_reached else []
        )
        processed_ids: list[str] = []
        lifecycle_results: list[PaperLifecycleResult] = []
        lifecycle_status = "VERIFIED"
        reasons: list[str] = []

        for candidate in candidates_to_process:
            candidate_id = candidate.get("candidate_event_id") or candidate.get("event_id")
            if not eligible(candidate):
                lifecycle_status = "BLOCKED"
                reasons.append("PAPER_RUNTIME_OPEN_CANDIDATE_NOT_ELIGIBLE")
                break
            candidate_time = candidate.get("candidate_time")
            candidate_bars = [
                bar for bar in normalized_bars
                if isinstance(bar, Mapping)
                and type(bar.get("open_time")) is int
                and bar.get("open_time") >= candidate_time
            ]
            if not candidate_bars:
                lifecycle_status = "BLOCKED"
                reasons.append("PAPER_RUNTIME_CANDIDATE_BARS_MISSING")
                break
            result = bridge.process_candidate(candidate, candidate_bars)
            lifecycle_results.append(result)
            processed_ids.append(str(candidate_id))
            if result.status == "BLOCKED":
                lifecycle_status = "BLOCKED"
                reasons.extend(result.reason_codes or ("PAPER_LIFECYCLE_BLOCKED",))
                break
            snapshot = ledger.replay(
                initial_equity=initial_equity,
                mark_prices=mark_prices,
                require_marks=True,
            )
            if snapshot.status != "VERIFIED":
                lifecycle_status = "BLOCKED"
                reasons.extend(snapshot.reason_codes or ("PAPER_RUNTIME_LEDGER_REPLAY_BLOCKED",))
                break

        if lifecycle_status == "BLOCKED":
            check = _unknown_check(observed, reasons[0] if reasons else "LIFECYCLE_BLOCKED")
            return _result(
                "BLOCKED", tuple(dict.fromkeys(reasons)), processed=tuple(processed_ids),
                lifecycle=tuple(lifecycle_results), snapshot=snapshot, check=check,
            )

        if lifecycle_results:
            status = lifecycle_results[-1].status
        elif daily_cap_reached:
            status = "DAILY_CAP_REACHED"
        elif position_occupied_bar_open:
            status = "BAR_CAPACITY_CONSUMED"
        else:
            status = "VERIFIED"
        # Recount after bridge processing so an entry opened and closed on
        # this same candle still consumes one of the UTC-day Paper entries.
        final_ledger_rows = [row for row, _raw in read_jsonl_entries(ledger_file)]
        if len(final_ledger_rows) != snapshot.event_count:
            return _result(
                "BLOCKED", observed, ("PAPER_RUNTIME_LEDGER_CHANGED_DURING_EVALUATION",),
                processed=tuple(processed_ids), lifecycle=tuple(lifecycle_results),
                snapshot=snapshot,
                check=_unknown_check(observed, "LEDGER_CHANGED_DURING_EVALUATION"),
            )
        final_opened_epochs = {
            row.get("position_id"): _event_epoch(row.get("opened_at"))
            for row in final_ledger_rows if row.get("event_type") == OPENED
        }
        entries_today = sum(
            1 for opened_at in final_opened_epochs.values()
            if datetime.fromtimestamp(opened_at, timezone.utc).date() == current_utc_day
        )
        check = build_portfolio_exposure_check(
            snapshot,
            observed_at=observed,
            market_data_observed_at=market_observed,
            freshness_reference_at=freshness_reference,
            lifecycle_status=lifecycle_status,
            max_age_seconds=max_age,
            max_total_risk_fraction=portfolio.get("max_total_risk_fraction", "0.005"),
            max_gross_exposure_fraction=portfolio.get("max_gross_exposure_fraction", "1"),
            max_open_positions=max_positions,
            entries_today=entries_today,
            max_entries_per_utc_day=max_daily_entries,
        )
        return _result(
            status, observed, tuple(dict.fromkeys(reasons)),
            processed=tuple(processed_ids), lifecycle=tuple(lifecycle_results),
            snapshot=snapshot, check=check,
            entries_today=entries_today, max_entries_per_utc_day=max_daily_entries,
        )
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, OverflowError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "PAPER_RUNTIME_INPUT_INVALID"
        return _result(
            "BLOCKED", observed, (reason,),
            check=_unknown_check(observed, reason),
        )