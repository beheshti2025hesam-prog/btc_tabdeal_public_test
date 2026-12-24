"""Gate.io public order-book cost evidence collector.

Research-only: public GET endpoints, immutable raw response hashes, and an
append-only hash-linked journal. No credentials, private account calls, orders,
or strategy-policy integration are provided by this module.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA = "hes_gateio_cost_observation_v1"
MANIFEST_SCHEMA = "hes_gateio_cost_evidence_manifest_v1"
CADENCE_SECONDS = 60
DURATION_SECONDS = 28 * 24 * 60 * 60
MAX_EXCHANGE_CLOCK_LAG_MS = 10_000
MAX_EXCHANGE_CLOCK_FUTURE_MS = 5_000
SWEEP_NOTIONALS_USDT = (100, 500, 1000, 1500)
DEFAULT_ROOT = Path("/opt/hes-trade-agent/data/research/gateio_cost_evidence_v1")
DEFAULT_REGIME_REPORT_PATH = Path("/opt/hes-trade-agent/data/forward/strategy_policy_v2_eval_report.json")

PRODUCTS = {
    "spot": {
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "endpoint": "https://api.gateio.ws/api/v4/spot/order_book",
        "params": {"currency_pair": "BTC_USDT", "limit": "100", "with_id": "true"},
        "timestamp_unit": "milliseconds",
    },
    "perpetual_futures": {
        "venue": "gateio",
        "product": "perpetual_futures",
        "symbol": "BTC_USDT",
        "endpoint": "https://api.gateio.ws/api/v4/futures/usdt/order_book",
        "params": {"contract": "BTC_USDT", "limit": "100", "with_id": "true"},
        "timestamp_unit": "seconds",
    },
}


class CostEvidenceError(ValueError):
    """A source payload cannot be accepted as a valid cost observation."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp_must_be_timezone_aware")
    return value.astimezone(timezone.utc).isoformat()


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _positive_decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool):
        raise CostEvidenceError(f"{field}_INVALID")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise CostEvidenceError(f"{field}_INVALID") from None
    if not parsed.is_finite() or parsed <= 0:
        raise CostEvidenceError(f"{field}_INVALID")
    return parsed


def _parse_levels(
    payload: Mapping[str, Any], product: str, side: str
) -> tuple[tuple[Decimal, Decimal], ...]:
    raw = payload.get(side)
    if not isinstance(raw, list) or not raw:
        raise CostEvidenceError(f"{side.upper()}_MISSING_OR_EMPTY")
    levels: list[tuple[Decimal, Decimal]] = []
    for index, row in enumerate(raw):
        try:
            if product == "spot":
                if not isinstance(row, (list, tuple)) or len(row) != 2:
                    raise CostEvidenceError(f"{side.upper()}_LEVEL_{index}_SHAPE_INVALID")
                price, size = row
            else:
                if not isinstance(row, Mapping):
                    raise CostEvidenceError(f"{side.upper()}_LEVEL_{index}_SHAPE_INVALID")
                price, size = row.get("p"), row.get("s")
            levels.append((
                _positive_decimal(price, f"{side}_{index}_PRICE"),
                _positive_decimal(size, f"{side}_{index}_SIZE"),
            ))
        except CostEvidenceError:
            raise
    prices = [price for price, _ in levels]
    if len(set(prices)) != len(prices):
        raise CostEvidenceError(f"{side.upper()}_DUPLICATE_PRICE_LEVEL")
    expected = sorted(prices, reverse=(side == "bids"))
    if prices != expected:
        raise CostEvidenceError(f"{side.upper()}_PRICE_ORDER_INVALID")
    return tuple(levels)


def _sweep_quote_notional(
    levels: Sequence[tuple[Decimal, Decimal]],
    notional: Decimal,
    mid: Decimal,
    *,
    buy: bool,
) -> dict[str, str | int]:
    remaining = notional
    filled_base = Decimal("0")
    filled_quote = Decimal("0")
    consumed = 0
    for price, base_size in levels:
        available_quote = price * base_size
        used_quote = min(remaining, available_quote)
        filled_base += used_quote / price
        filled_quote += used_quote
        remaining -= used_quote
        consumed += 1
        if remaining <= 0:
            break
    if remaining > 0 or filled_base <= 0:
        return {
            "status": "INSUFFICIENT_VISIBLE_DEPTH",
            "unfilled_quote_usdt": str(remaining),
            "levels_consumed": consumed,
        }
    vwap = filled_quote / filled_base
    impact = ((vwap - mid) if buy else (mid - vwap)) / mid * Decimal("10000")
    if impact < 0:
        raise CostEvidenceError("BOOK_SWEEP_IMPROVES_THROUGH_MID_INVALID")
    return {
        "status": "ESTIMATED_SNAPSHOT_ONLY_NOT_REALIZED_SLIPPAGE",
        "vwap_price": str(vwap),
        "impact_bps_vs_mid": str(impact),
        "levels_consumed": consumed,
    }


def parse_order_book(
    raw_payload: bytes | str,
    *,
    product: str,
    received_at: datetime,
) -> dict[str, Any]:
    """Validate one exact product schema and return non-authoritative snapshot metrics."""
    if product not in PRODUCTS:
        raise CostEvidenceError("PRODUCT_UNSUPPORTED")
    if received_at.tzinfo is None or received_at.utcoffset() is None:
        raise CostEvidenceError("RECEIVE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    raw = raw_payload.encode("utf-8") if isinstance(raw_payload, str) else raw_payload
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CostEvidenceError("ORDER_BOOK_INVALID_JSON") from None
    if not isinstance(payload, Mapping):
        raise CostEvidenceError("ORDER_BOOK_PAYLOAD_NOT_OBJECT")

    bids = _parse_levels(payload, product, "bids")
    asks = _parse_levels(payload, product, "asks")
    best_bid, best_ask = bids[0][0], asks[0][0]
    if best_bid >= best_ask:
        raise CostEvidenceError("ORDER_BOOK_CROSSED_OR_LOCKED")
    mid = (best_bid + best_ask) / Decimal("2")
    spread = (best_ask - best_bid) / mid * Decimal("10000")

    current = payload.get("current")
    update = payload.get("update")
    try:
        current_d = Decimal(str(current))
        update_d = Decimal(str(update))
    except (InvalidOperation, ValueError, TypeError):
        raise CostEvidenceError("EXCHANGE_TIMESTAMP_INVALID") from None
    if not current_d.is_finite() or not update_d.is_finite() or current_d <= 0 or update_d <= 0:
        raise CostEvidenceError("EXCHANGE_TIMESTAMP_INVALID")

    divisor = Decimal("1000") if product == "spot" else Decimal("1")
    exchange_current = float(current_d / divisor)
    exchange_update = float(update_d / divisor)
    lag_ms = (received_at.timestamp() - exchange_current) * 1000.0
    if lag_ms < -MAX_EXCHANGE_CLOCK_FUTURE_MS:
        timestamp_status = "EXCHANGE_TIMESTAMP_IN_FUTURE"
    elif lag_ms > MAX_EXCHANGE_CLOCK_LAG_MS:
        timestamp_status = "EXCHANGE_TIMESTAMP_STALE"
    else:
        timestamp_status = "WITHIN_CLOCK_TOLERANCE"

    result: dict[str, Any] = {
        "best_bid": str(best_bid),
        "best_ask": str(best_ask),
        "mid": str(mid),
        "spread_bps": str(spread),
        "exchange_current_raw": str(current),
        "exchange_update_raw": str(update),
        "exchange_timestamp_unit": PRODUCTS[product]["timestamp_unit"],
        "exchange_current_utc": datetime.fromtimestamp(
            exchange_current, timezone.utc
        ).isoformat(),
        "exchange_update_utc": datetime.fromtimestamp(
            exchange_update, timezone.utc
        ).isoformat(),
        "exchange_current_lag_ms": round(lag_ms, 3),
        "exchange_timestamp_status": timestamp_status,
        "book_id_opaque": payload.get("id"),
    }

    if product == "spot":
        result["sweeps_quote_usdt"] = {
            str(notional): {
                "buy": _sweep_quote_notional(
                    asks, Decimal(notional), mid, buy=True
                ),
                "sell": _sweep_quote_notional(
                    bids, Decimal(notional), mid, buy=False
                ),
            }
            for notional in SWEEP_NOTIONALS_USDT
        }
    else:
        result["depth_sweep_status"] = "NOT_COMPUTED_CONTRACT_MULTIPLIER_REVIEW_REQUIRED"
        result["depth_sweep_reason"] = (
            "Futures sizes are contracts; the exact contract multiplier and "
            "quote-notional conversion must be independently validated first."
        )
    return result


def _fetch_public_book(
    product: str,
    *,
    opener=urllib.request.urlopen,
    timeout: float = 10.0,
) -> tuple[int | None, bytes, datetime, datetime, str | None]:
    spec = PRODUCTS[product]
    query = urllib.parse.urlencode(spec["params"])
    url = spec["endpoint"] + "?" + query
    request_started = _utc_now()
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "HES-Gateio-Cost-Evidence/1.0",
        },
        method="GET",
    )
    status: int | None = None
    raw = b""
    error: str | None = None
    try:
        with opener(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            raw = exc.read()
        except OSError:
            raw = b""
        error = "HTTP_ERROR"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        error = type(exc).__name__
    received_at = _utc_now()
    return status, raw, request_started, received_at, error


def _load_seen_slots(journal: Path) -> tuple[set[str], int]:
    seen: set[str] = set()
    count = 0
    if not journal.exists():
        return seen, count
    with journal.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            event = json.loads(line)
            count += 1
            slot_id = event.get("slot_id")
            if isinstance(slot_id, str):
                seen.add(slot_id)
    return seen, count


def _append_event(journal: Path, event: dict[str, Any]) -> dict[str, Any]:
    journal.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with journal.open("a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0, os.SEEK_END)
        end = handle.tell()
        previous_hash = None
        if end:
            position = end
            handle.seek(end - 1)
            if handle.read(1) == b"\n":
                position -= 1
            tail = b""
            last_line = b""
            while position > 0:
                start = max(0, position - 4096)
                handle.seek(start)
                chunk = handle.read(position - start)
                tail = chunk + tail
                if b"\n" in chunk or start == 0:
                    last_line = tail.split(b"\n")[-1]
                    break
                position = start
            if not last_line:
                raise CostEvidenceError("JOURNAL_LAST_LINE_UNAVAILABLE")
            previous_hash = json.loads(last_line.decode("utf-8")).get("event_sha256")
        event["previous_event_sha256"] = previous_hash
        event["event_sha256"] = _sha256(_canonical_bytes(event))
        encoded = (
            json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        handle.seek(0, os.SEEK_END)
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    os.chmod(journal, 0o600)
    return event

def _capture_one(
    product: str,
    *,
    root: Path,
    slot_epoch: int | None,
    capture_mode: str,
    opener=urllib.request.urlopen,
) -> dict[str, Any]:
    spec = PRODUCTS[product]
    status, raw, request_started, received_at, fetch_error = _fetch_public_book(
        product, opener=opener
    )
    raw_hash = _sha256(raw) if raw else None
    raw_path: str | None = None
    if raw:
        raw_dir = root / "raw" / product
        raw_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = received_at.strftime("%Y%m%dT%H%M%S%fZ")
        filename = f"{stamp}_{raw_hash[:16]}.json"
        destination = raw_dir / filename
        temporary = destination.with_suffix(".tmp")
        with temporary.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, destination)
        raw_path = str(destination.relative_to(root))

    metrics: dict[str, Any] = {}
    parse_error: str | None = None
    if status == 200 and raw:
        try:
            metrics = parse_order_book(
                raw, product=product, received_at=received_at
            )
        except CostEvidenceError as exc:
            parse_error = str(exc)
    if status != 200 or not raw:
        observation_status = "FETCH_FAILED"
    elif parse_error:
        observation_status = "INVALID_SOURCE_PAYLOAD"
    else:
        observation_status = "OBSERVED_PUBLIC_BOOK_SNAPSHOT"

    slot_text = (
        datetime.fromtimestamp(slot_epoch, timezone.utc).isoformat()
        if slot_epoch is not None else None
    )
    slot_id = (
        _sha256(f"{product}|BTC_USDT|{slot_epoch}".encode())
        if slot_epoch is not None else None
    )
    event: dict[str, Any] = {
        "schema": SCHEMA,
        "event_type": "PUBLIC_ORDER_BOOK_OBSERVATION",
        "capture_mode": capture_mode,
        "slot_id": slot_id,
        "scheduled_slot_utc": slot_text,
        "venue": spec["venue"],
        "product": spec["product"],
        "symbol": spec["symbol"],
        "source_endpoint": spec["endpoint"],
        "http_method": "GET",
        "authenticated": False,
        "http_status": status,
        "request_started_at_utc": _iso(request_started),
        "response_received_at_utc": _iso(received_at),
        "raw_response_bytes": len(raw),
        "raw_response_sha256": raw_hash,
        "raw_response_path": raw_path,
        "observation_status": observation_status,
        "fetch_error_class": fetch_error,
        "parse_error": parse_error,
        "metrics": metrics,
        "execution_enabled": False,
        "orders_placed": False,
    }
    return _attach_regime_source(event, root=root)



def _attach_regime_source(
    event: dict[str, Any],
    *,
    root: Path,
    report_path: Path = DEFAULT_REGIME_REPORT_PATH,
) -> dict[str, Any]:
    """Attach a hash-verified, prior closed 15m HES regime report when available."""
    if event.get("product") != "spot":
        event["regime_source_status"] = "ANALYSIS_SCOPE_MISMATCH"
        return event
    if event.get("observation_status") != "OBSERVED_PUBLIC_BOOK_SNAPSHOT":
        event["regime_source_status"] = "COST_OBSERVATION_NOT_VALID"
        return event
    try:
        raw = report_path.read_bytes()
    except OSError:
        event["regime_source_status"] = "REGIME_REPORT_UNAVAILABLE"
        return event

    report_hash = _sha256(raw)
    archive_dir = root / "raw" / "regime_source"
    archive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive_path = archive_dir / f"{report_hash}.json"
    if archive_path.exists():
        if _sha256(archive_path.read_bytes()) != report_hash:
            event["regime_source_status"] = "REGIME_REPORT_ARCHIVE_HASH_CONFLICT"
            return event
    else:
        temporary = archive_path.with_suffix(".tmp")
        with temporary.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, archive_path)
    event["regime_source_report_path"] = str(archive_path.relative_to(root))
    event["regime_source_report_sha256"] = report_hash

    try:
        report = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        event["regime_source_status"] = "REGIME_REPORT_INVALID_JSON"
        return event
    if not isinstance(report, Mapping):
        event["regime_source_status"] = "REGIME_REPORT_INVALID_SHAPE"
        return event

    metrics = event.get("metrics")
    metrics = metrics if isinstance(metrics, Mapping) else {}
    try:
        cost_at = datetime.fromisoformat(
            str(metrics.get("exchange_current_utc")).replace("Z", "+00:00")
        )
        report_at = datetime.fromisoformat(
            str(report.get("updated_at")).replace("Z", "+00:00")
        )
        if cost_at.tzinfo is None or report_at.tzinfo is None:
            raise ValueError("timezone_required")
        cost_at = cost_at.astimezone(timezone.utc)
        report_at = report_at.astimezone(timezone.utc)
        closed_epoch = int(report["closed_15m_candle_time"])
        closed_at = datetime.fromtimestamp(closed_epoch, timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError):
        event["regime_source_status"] = "REGIME_REPORT_TIMESTAMP_INVALID"
        return event

    if report_at > cost_at or closed_at > cost_at:
        event["regime_source_status"] = "LOOKAHEAD_REPORT_NOT_ALLOWED"
        return event
    if (cost_at - report_at).total_seconds() > 900:
        event["regime_source_status"] = "REGIME_REPORT_TOO_OLD"
        return event
    if (cost_at - closed_at).total_seconds() > 900:
        event["regime_source_status"] = "REGIME_SNAPSHOT_TOO_OLD"
        return event
    if (
        report.get("source") != "gateio_public_spot"
        or report.get("symbol") != "BTC_USDT"
        or report.get("execution_enabled") is not False
        or report.get("orders_placed") is not False
    ):
        event["regime_source_status"] = "REGIME_REPORT_SCOPE_OR_SAFETY_INVALID"
        return event

    latest = report.get("latest_gate_evidence")
    latest = latest if isinstance(latest, Mapping) else {}
    route = latest.get("strategy_family_route")
    route = route if isinstance(route, Mapping) else {}
    provenance = report.get("market_data_provenance")
    provenance = provenance if isinstance(provenance, Mapping) else {}
    timeframes = provenance.get("timeframes")
    timeframes = timeframes if isinstance(timeframes, Mapping) else {}
    fifteen = timeframes.get("15m")
    fifteen = fifteen if isinstance(fifteen, Mapping) else {}
    input_hash = fifteen.get("input_batch_sha256")
    run_hash = report.get("run_manifest_sha256")
    strategy_hash = report.get("strategy_source_sha256")
    regime = route.get("regime")
    hashes_valid = all(
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.lower())
        for value in (input_hash, run_hash, strategy_hash)
    )
    try:
        provenance_close_matches = int(fifteen.get("last_closed_candle_time", -1)) == closed_epoch
    except (TypeError, ValueError):
        provenance_close_matches = False
    if (
        latest.get("execution_enabled") is not False
        or latest.get("orders_placed") is not False
        or regime not in {"UPTREND", "DOWNTREND", "RANGE"}
        or not provenance_close_matches
        or not hashes_valid
    ):
        event["regime_source_status"] = "REGIME_REPORT_EVIDENCE_INVALID"
        return event

    event["regime_source_status"] = "PRIOR_CLOSED_15M_REPORT_CAPTURED"
    event["regime_snapshot"] = {
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "closed": True,
        "regime": regime,
        "observed_at_utc": closed_at.isoformat(),
        "report_updated_at_utc": report_at.isoformat(),
        "closed_15m_candle_time": closed_epoch,
        "evidence_sha256": report_hash,
        "input_batch_sha256": input_hash,
        "run_manifest_sha256": run_hash,
        "strategy_source_sha256": strategy_hash,
    }
    return event


def _write_manifest(root: Path, manifest: dict[str, Any]) -> None:
    path = root / "scheduled_run_manifest.json"
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    os.chmod(path, 0o600)


def collect_once(root: Path = DEFAULT_ROOT) -> list[dict[str, Any]]:
    """Take one unscheduled public snapshot per product; never qualifies coverage."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    journal = root / "scheduled_journal.jsonl"
    events = []
    for product in PRODUCTS:
        event = _capture_one(
            product, root=root, slot_epoch=None, capture_mode="MANUAL_SMOKE"
        )
        events.append(_append_event(journal, event))
    return events


def run_scheduled_collection(
    root: Path = DEFAULT_ROOT,
    *,
    duration_seconds: int = DURATION_SECONDS,
) -> None:
    """Run one bounded collector instance; reject concurrent scheduled runs."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    lock_path = root / "collector.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another scheduled Gate.io cost collector is already running") from None
        os.chmod(lock_path, 0o600)
        try:
            _run_scheduled_collection_locked(
                root, duration_seconds=duration_seconds
            )
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def _run_scheduled_collection_locked(
    root: Path = DEFAULT_ROOT,
    *,
    duration_seconds: int = DURATION_SECONDS,
) -> None:
    """Run UTC-aligned 60-second observations for a fixed bounded window.

    This is an explicit foreground command. No service, timer, or daemon is
    installed or enabled by this module.
    """
    if duration_seconds <= 0 or duration_seconds % CADENCE_SECONDS:
        raise ValueError("duration_must_be_positive_multiple_of_cadence")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    journal = root / "scheduled_journal.jsonl"
    manifest_path = root / "scheduled_run_manifest.json"
    seen, _ = _load_seen_slots(journal)
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema") != MANIFEST_SCHEMA:
            raise ValueError("scheduled_run_manifest_schema_mismatch")
        if int(manifest.get("cadence_seconds", 0)) != CADENCE_SECONDS:
            raise ValueError("scheduled_run_manifest_cadence_mismatch")
        start_epoch = int(manifest["start_epoch"])
        end_epoch = int(manifest["end_epoch"])
        expected_slots = int(manifest.get("scheduled_slots_per_product", 0))
        if end_epoch <= start_epoch or end_epoch - start_epoch != expected_slots * CADENCE_SECONDS:
            raise ValueError("scheduled_run_manifest_window_mismatch")
    else:
        start_epoch = int(math.ceil(time.time() / CADENCE_SECONDS) * CADENCE_SECONDS)
        end_epoch = start_epoch + duration_seconds
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "run_id": _sha256(f"gateio-btc-usdt|{start_epoch}|{end_epoch}".encode()),
            "start_epoch": start_epoch,
            "start_utc": datetime.fromtimestamp(start_epoch, timezone.utc).isoformat(),
            "end_epoch": end_epoch,
            "end_utc": datetime.fromtimestamp(end_epoch, timezone.utc).isoformat(),
            "cadence_seconds": CADENCE_SECONDS,
            "scheduled_slots_per_product": duration_seconds // CADENCE_SECONDS,
            "required_overall_valid_coverage_fraction": 0.95,
            "required_per_product_valid_coverage_fraction": 0.90,
            "collection_state": "RUNNING",
            "execution_enabled": False,
            "orders_placed": False,
        }
        _write_manifest(root, manifest)

    slot = start_epoch
    while slot < end_epoch:
        slot_id_by_product = {
            product: _sha256(f"{product}|BTC_USDT|{slot}".encode())
            for product in PRODUCTS
        }
        missing_products = [
            product for product in PRODUCTS
            if slot_id_by_product[product] not in seen
        ]
        if not missing_products:
            slot += CADENCE_SECONDS
            continue
        now = time.time()
        if now < slot:
            time.sleep(min(slot - now, 1.0))
            continue
        if now - slot > 30:
            for product in missing_products:
                spec = PRODUCTS[product]
                event = {
                    "schema": SCHEMA,
                    "event_type": "MISSED_SCHEDULED_SLOT",
                    "capture_mode": "SCHEDULED_60S",
                    "slot_id": slot_id_by_product[product],
                    "scheduled_slot_utc": datetime.fromtimestamp(
                        slot, timezone.utc
                    ).isoformat(),
                    "venue": spec["venue"],
                    "product": spec["product"],
                    "symbol": spec["symbol"],
                    "observation_status": "MISSED_PROCESS_GAP_NOT_BACKFILLED",
                    "execution_enabled": False,
                    "orders_placed": False,
                }
                _append_event(journal, event)
                seen.add(slot_id_by_product[product])
        else:
            for product in missing_products:
                event = _capture_one(
                    product,
                    root=root,
                    slot_epoch=slot,
                    capture_mode="SCHEDULED_60S",
                )
                _append_event(journal, event)
                seen.add(slot_id_by_product[product])
        slot += CADENCE_SECONDS

    manifest["collection_state"] = "RUN_COMPLETED"
    manifest["completed_at_utc"] = _iso(_utc_now())
    _write_manifest(root, manifest)


def audit_journal(root: Path = DEFAULT_ROOT) -> dict[str, Any]:
    """Verify hash integrity and independently report scheduled time coverage."""
    journal = root / "scheduled_journal.jsonl"
    if not journal.exists():
        return {
            "status": "MISSING",
            "coverage_status": "NOT_STARTED",
            "events": 0,
            "errors": ["JOURNAL_MISSING"],
        }

    previous: str | None = None
    errors: list[str] = []
    count = 0
    seen_slots: dict[str, set[str]] = {
        product: set() for product in PRODUCTS
    }
    quality: dict[str, dict[str, int]] = {
        product: {
            "valid_timestamped_observations": 0,
            "observed_but_stale_timestamp": 0,
            "observed_but_future_timestamp": 0,
            "fetch_failed": 0,
            "invalid_source_payload": 0,
            "missed_slots": 0,
        }
        for product in PRODUCTS
    }

    lock_handle = journal.open("r", encoding="utf-8")
    fcntl.flock(lock_handle.fileno(), fcntl.LOCK_SH)
    try:
        journal_bytes = journal.read_bytes()
        for line_number, line in enumerate(journal_bytes.decode("utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            count += 1
            try:
                event = json.loads(line)
                stored_hash = event.get("event_sha256")
                stored_previous = event.get("previous_event_sha256")
                body = dict(event)
                body.pop("event_sha256", None)
                if stored_previous != previous:
                    errors.append(f"LINE_{line_number}_CHAIN_PREDECESSOR_MISMATCH")
                if stored_hash != _sha256(_canonical_bytes(body)):
                    errors.append(f"LINE_{line_number}_EVENT_HASH_MISMATCH")
                if event.get("execution_enabled") is not False:
                    errors.append(f"LINE_{line_number}_EXECUTION_FLAG_NOT_FALSE")
                if event.get("orders_placed") is not False:
                    errors.append(f"LINE_{line_number}_ORDER_FLAG_NOT_FALSE")

                product = event.get("product")
                if product in PRODUCTS:
                    slot_id = event.get("slot_id")
                    capture_mode = event.get("capture_mode")
                    if capture_mode == "SCHEDULED_60S":
                        if not isinstance(slot_id, str):
                            errors.append(f"LINE_{line_number}_SCHEDULED_SLOT_ID_MISSING")
                        else:
                            if slot_id in seen_slots[product]:
                                errors.append(f"LINE_{line_number}_DUPLICATE_SLOT")
                            seen_slots[product].add(slot_id)
                        status = event.get("observation_status")
                        metrics = event.get("metrics")
                        metrics = metrics if isinstance(metrics, Mapping) else {}
                        if status == "OBSERVED_PUBLIC_BOOK_SNAPSHOT":
                            timestamp_status = metrics.get("exchange_timestamp_status")
                            if timestamp_status == "WITHIN_CLOCK_TOLERANCE":
                                quality[product]["valid_timestamped_observations"] += 1
                            elif timestamp_status == "EXCHANGE_TIMESTAMP_STALE":
                                quality[product]["observed_but_stale_timestamp"] += 1
                            elif timestamp_status == "EXCHANGE_TIMESTAMP_IN_FUTURE":
                                quality[product]["observed_but_future_timestamp"] += 1
                        elif status == "FETCH_FAILED":
                            quality[product]["fetch_failed"] += 1
                        elif status == "INVALID_SOURCE_PAYLOAD":
                            quality[product]["invalid_source_payload"] += 1
                        elif status == "MISSED_PROCESS_GAP_NOT_BACKFILLED":
                            quality[product]["missed_slots"] += 1
                    elif slot_id is not None:
                        errors.append(f"LINE_{line_number}_UNSCHEDULED_EVENT_HAS_SLOT_ID")
                elif event.get("slot_id") is not None:
                    errors.append(f"LINE_{line_number}_PRODUCT_SCOPE_INVALID")

                raw_path = event.get("raw_response_path")
                raw_hash = event.get("raw_response_sha256")
                if raw_path:
                    target = (root / raw_path).resolve()
                    try:
                        target.relative_to(root.resolve())
                    except ValueError:
                        errors.append(f"LINE_{line_number}_RAW_PATH_ESCAPES_ROOT")
                    else:
                        if not target.is_file() or _sha256(target.read_bytes()) != raw_hash:
                            errors.append(f"LINE_{line_number}_RAW_HASH_MISMATCH")
                regime_path = event.get("regime_source_report_path")
                regime_hash = event.get("regime_source_report_sha256")
                if bool(regime_path) != bool(regime_hash):
                    errors.append(f"LINE_{line_number}_REGIME_REPORT_REFERENCE_INCOMPLETE")
                elif regime_path:
                    target = (root / regime_path).resolve()
                    try:
                        target.relative_to(root.resolve())
                    except ValueError:
                        errors.append(f"LINE_{line_number}_REGIME_REPORT_PATH_ESCAPES_ROOT")
                    else:
                        if not target.is_file() or _sha256(target.read_bytes()) != regime_hash:
                            errors.append(f"LINE_{line_number}_REGIME_REPORT_HASH_MISMATCH")
                previous = stored_hash
            except Exception:
                errors.append(f"LINE_{line_number}_UNREADABLE")
        journal_sha256 = _sha256(journal_bytes)
    finally:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        lock_handle.close()

    coverage_status = "NOT_STARTED"
    coverage: dict[str, Any] = {}
    run_manifest_path = root / "scheduled_run_manifest.json"
    if run_manifest_path.exists():
        try:
            run_manifest = json.loads(run_manifest_path.read_text(encoding="utf-8"))
            start_epoch = int(run_manifest["start_epoch"])
            end_epoch = int(run_manifest["end_epoch"])
            if end_epoch <= start_epoch or (end_epoch - start_epoch) % CADENCE_SECONDS:
                raise ValueError("invalid_scheduled_window")
            expected_per_product = (end_epoch - start_epoch) // CADENCE_SECONDS
            total_expected = expected_per_product * len(PRODUCTS)
            total_valid = 0
            total_recorded = 0
            all_recorded = True
            all_product_coverage_met = True
            for product in PRODUCTS:
                expected_ids = {
                    _sha256(f"{product}|BTC_USDT|{slot}".encode())
                    for slot in range(start_epoch, end_epoch, CADENCE_SECONDS)
                }
                recorded_ids = seen_slots[product] & expected_ids
                missing = expected_per_product - len(recorded_ids)
                valid = quality[product]["valid_timestamped_observations"]
                valid_fraction = valid / expected_per_product if expected_per_product else 0.0
                schedule_fraction = len(recorded_ids) / expected_per_product if expected_per_product else 0.0
                total_valid += valid
                total_recorded += len(recorded_ids)
                all_recorded = all_recorded and missing == 0
                all_product_coverage_met = all_product_coverage_met and valid_fraction >= 0.90
                coverage[product] = {
                    **quality[product],
                    "expected_slots": expected_per_product,
                    "recorded_slots": len(recorded_ids),
                    "missing_slots": missing,
                    "scheduled_slot_coverage_fraction": round(schedule_fraction, 6),
                    "valid_observation_coverage_fraction": round(valid_fraction, 6),
                }
            overall_valid_fraction = total_valid / total_expected if total_expected else 0.0
            overall_schedule_fraction = total_recorded / total_expected if total_expected else 0.0
            if run_manifest.get("collection_state") == "RUN_COMPLETED":
                coverage_status = (
                    "COMPLETE"
                    if all_recorded and overall_valid_fraction >= 0.95 and all_product_coverage_met
                    else "INSUFFICIENT"
                )
            else:
                coverage_status = "IN_PROGRESS"
            coverage["_overall"] = {
                "expected_slots": total_expected,
                "recorded_slots": total_recorded,
                "valid_timestamped_observations": total_valid,
                "scheduled_slot_coverage_fraction": round(overall_schedule_fraction, 6),
                "valid_observation_coverage_fraction": round(overall_valid_fraction, 6),
                "required_overall_valid_coverage_fraction": 0.95,
                "required_per_product_valid_coverage_fraction": 0.90,
                "collection_state": run_manifest.get("collection_state"),
            }
        except Exception:
            errors.append("RUN_MANIFEST_INVALID")
            coverage_status = "INVALID_MANIFEST"

    return {
        "status": "PASS" if not errors else "FAIL",
        "coverage_status": coverage_status,
        "events": count,
        "last_event_sha256": previous,
        "journal_sha256": journal_sha256,
        "coverage": coverage,
        "errors": errors,
    }


def _atomic_json_write(path: Path, payload: Mapping[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    os.chmod(path, 0o600)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def write_audit_snapshot(root: Path, audit: Mapping[str, Any]) -> dict[str, Any]:
    """Persist a point-in-time audit and synchronize the evidence inventory."""
    manifest_path = root / "manifest.json"
    run_manifest_path = root / "scheduled_run_manifest.json"
    if not manifest_path.is_file() or not run_manifest_path.is_file():
        raise ValueError("evidence_or_scheduled_manifest_missing")
    run_manifest = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    if run_manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("scheduled_manifest_schema_mismatch")

    generated_at = _iso(_utc_now())
    snapshot: dict[str, Any] = {
        "schema": "hes_gateio_cost_evidence_scheduled_audit_v1",
        "generated_at_utc": generated_at,
        "run_id": run_manifest.get("run_id"),
        "scheduled_journal_sha256": audit.get("journal_sha256"),
        "scheduled_run_manifest_sha256": _sha256(run_manifest_path.read_bytes()),
        "audit": dict(audit),
    }
    snapshot_hash = _sha256(_canonical_bytes(snapshot))
    snapshot["snapshot_sha256"] = snapshot_hash
    snapshot_path = root / "scheduled_audit_latest.json"
    _atomic_json_write(snapshot_path, snapshot)

    coverage = audit.get("coverage", {})
    recorded: dict[str, int] = {}
    valid: dict[str, int] = {}
    missed: dict[str, int] = {}
    for product in PRODUCTS:
        product_coverage = coverage.get(product, {})
        recorded[product] = int(product_coverage.get("recorded_slots", 0))
        valid[product] = int(product_coverage.get("valid_timestamped_observations", 0))
        missed[product] = int(product_coverage.get("missed_slots", 0))
    manifest_lock_path = root / "evidence_manifest.lock"
    with manifest_lock_path.open("a+", encoding="utf-8") as manifest_lock:
        os.chmod(manifest_lock_path, 0o600)
        fcntl.flock(manifest_lock.fileno(), fcntl.LOCK_EX)
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("schema") != MANIFEST_SCHEMA:
                raise ValueError("evidence_manifest_schema_mismatch")
            manifest["scheduled_slots_recorded_per_product"] = recorded
            manifest["scheduled_valid_observations_per_product"] = valid
            manifest["scheduled_missed_slots_per_product"] = missed
            manifest["scheduled_public_book_observations"] = valid
            manifest["last_audit_at_utc"] = generated_at
            manifest["latest_scheduled_audit"] = {
                "path": snapshot_path.name,
                "sha256": snapshot_hash,
                "status": audit.get("status"),
                "coverage_status": audit.get("coverage_status"),
                "events": audit.get("events"),
                "scheduled_journal_sha256": audit.get("journal_sha256"),
            }
            _atomic_json_write(manifest_path, manifest)
        finally:
            fcntl.flock(manifest_lock.fileno(), fcntl.LOCK_UN)
    return snapshot

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--once", action="store_true", help="one unscheduled smoke capture")
    group.add_argument("--run-28d", action="store_true", help="run the bounded 28-day collector")
    group.add_argument("--audit", action="store_true", help="verify journal and raw hashes")
    parser.add_argument("--audit-snapshot", action="store_true", help="atomically persist audit and refresh evidence-manifest counters")
    args = parser.parse_args(argv)
    if args.audit_snapshot and not args.audit:
        parser.error("--audit-snapshot requires --audit")
    if args.once:
        result = collect_once(args.root)
    elif args.run_28d:
        run_scheduled_collection(args.root)
        result = {"collection_state": "RUN_COMPLETED"}
    else:
        result = audit_journal(args.root)
        if args.audit_snapshot:
            result = write_audit_snapshot(args.root, result)
    print(json.dumps(result, sort_keys=True, default=str))
    return 0 if (not isinstance(result, dict) or result.get("status") != "FAIL") else 2


if __name__ == "__main__":
    raise SystemExit(main())
