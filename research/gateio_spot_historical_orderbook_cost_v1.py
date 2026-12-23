"""Research-only Gate.io Spot historical order-book cost evidence.

This module reads bounded public historical archives. It never authenticates, places
orders, persists raw archives, or opens data at/after the 2025 boundary.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from types import MappingProxyType
from typing import Callable, Mapping, Sequence
from urllib.parse import urlparse

MODEL_ID = "gateio_spot_historical_orderbook_100ms_v1"
ARCHIVE_BASE = "https://download.gatedata.org"
ALLOWED_SYMBOL = "BTC_USDT"
MIN_ORDERBOOK_TIMESTAMP = 1_627_776_000  # 2021-08-01T00:00:00Z
PROHIBITED_2025_TIMESTAMP = 1_735_689_600  # 2025-01-01T00:00:00Z
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_HOUR_TAIL_SPILL_SECONDS = Decimal("1")


class CostEvidenceError(ValueError):
    """Stable, machine-readable failure code for cost-evidence validation."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class BookSnapshot:
    target_timestamp: int
    hour_start: int
    bids: Mapping[Decimal, Decimal]
    asks: Mapping[Decimal, Decimal]
    archive_url: str
    archive_sha256: str
    archive_bytes: int
    row_count: int
    snapshot_levels: int
    update_count: int
    snapshot_update_id: int
    first_update_id: int | None
    last_update_id: int | None
    parser_model_id: str = MODEL_ID

    @property
    def best_bid(self) -> Decimal:
        if not self.bids:
            raise CostEvidenceError("ORDERBOOK_CROSSED_OR_EMPTY")
        return max(self.bids)

    @property
    def best_ask(self) -> Decimal:
        if not self.asks:
            raise CostEvidenceError("ORDERBOOK_CROSSED_OR_EMPTY")
        return min(self.asks)

    @property
    def mid(self) -> Decimal:
        return (self.best_bid + self.best_ask) / Decimal("2")

    @property
    def spread_bps(self) -> Decimal:
        mid = self.mid
        if mid <= 0 or self.best_bid >= self.best_ask:
            raise CostEvidenceError("ORDERBOOK_CROSSED_OR_EMPTY")
        return (self.best_ask - self.best_bid) / mid * Decimal("10000")


@dataclass(frozen=True)
class SweepResult:
    side: str
    base_quantity: Decimal
    quote_value: Decimal
    vwap: Decimal
    mid: Decimal
    slippage_bps: Decimal
    levels_consumed: int


def _decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def _validate_timestamp(timestamp: int) -> None:
    if isinstance(timestamp, bool) or not isinstance(timestamp, int):
        raise CostEvidenceError("ORDERBOOK_TIMESTAMP_INVALID")
    if timestamp >= PROHIBITED_2025_TIMESTAMP:
        raise CostEvidenceError("ORDERBOOK_2025_ACCESS_PROHIBITED")
    if timestamp < MIN_ORDERBOOK_TIMESTAMP:
        raise CostEvidenceError("BOOK_DATA_UNAVAILABLE")


def build_gateio_orderbook_archive_url(
    timestamp: int, *, symbol: str = ALLOWED_SYMBOL
) -> str:
    """Build the official UTC hourly Spot order-book archive URL."""
    _validate_timestamp(timestamp)
    if symbol != ALLOWED_SYMBOL:
        raise CostEvidenceError("ORDERBOOK_SYMBOL_NOT_ALLOWLISTED")
    hour = datetime.fromtimestamp(timestamp, tz=timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    month = hour.strftime("%Y%m")
    hour_key = hour.strftime("%Y%m%d%H")
    return (
        f"{ARCHIVE_BASE}/spot/orderbooks/{month}/"
        f"{symbol}-{hour_key}.csv.gz"
    )


def download_gateio_orderbook_archive(
    url: str, *, timeout: float = 30.0
) -> bytes:
    """GET one public hourly archive into bounded memory; no disk cache."""
    if not isinstance(url, str):
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_URL_NOT_ALLOWLISTED")
    parsed = urlparse(url)
    match = re.fullmatch(
        r"/spot/orderbooks/(\d{6})/BTC_USDT-(\d{10})\.csv\.gz",
        parsed.path,
    )
    if parsed.scheme != "https" or parsed.netloc != "download.gatedata.org" or parsed.query or parsed.fragment or match is None:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_URL_NOT_ALLOWLISTED")
    try:
        archive_hour = datetime.strptime(match.group(2), "%Y%m%d%H").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_URL_NOT_ALLOWLISTED") from exc
    archive_timestamp = int(archive_hour.timestamp())
    _validate_timestamp(archive_timestamp)
    if archive_hour.strftime("%Y%m") != match.group(1):
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_URL_NOT_ALLOWLISTED")
    request = urllib.request.Request(
        url, headers={"User-Agent": f"HES-SDE-CostEvidence/{MODEL_ID}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise CostEvidenceError("ORDERBOOK_ARCHIVE_HTTP_ERROR")
            expected_length = response.headers.get("Content-Length")
            chunks = []
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES:
                    raise CostEvidenceError("ORDERBOOK_ARCHIVE_TOO_LARGE")
                chunks.append(chunk)
            raw = b"".join(chunks)
            if expected_length is not None:
                try:
                    expected_bytes = int(expected_length)
                except (TypeError, ValueError) as exc:
                    raise CostEvidenceError("ORDERBOOK_ARCHIVE_CONTENT_LENGTH_INVALID") from exc
                if len(raw) != expected_bytes:
                    raise CostEvidenceError("ORDERBOOK_ARCHIVE_TRUNCATED")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise CostEvidenceError("ORDERBOOK_ARCHIVE_NOT_FOUND") from exc
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_HTTP_ERROR") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_DOWNLOAD_FAILED") from exc
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_TOO_LARGE")
    if not raw.startswith(b"\x1f\x8b"):
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_GZIP_INVALID")
    return raw


def _as_decimal(value: str, code: str) -> Decimal:
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CostEvidenceError(code) from exc
    if not result.is_finite():
        raise CostEvidenceError(code)
    return result


def _snapshot_from_book(
    *,
    target: int,
    hour_start: int,
    book: dict[str, dict[Decimal, Decimal]],
    archive_url: str,
    archive_sha256: str,
    archive_bytes: int,
    row_count: int,
    snapshot_levels: int,
    update_count: int,
    snapshot_update_id: int,
    first_update_id: int | None,
    last_update_id: int | None,
) -> BookSnapshot:
    bids = dict(book["2"])
    asks = dict(book["1"])
    if not bids or not asks:
        raise CostEvidenceError("ORDERBOOK_CROSSED_OR_EMPTY")
    snapshot = BookSnapshot(
        target_timestamp=target,
        hour_start=hour_start,
        bids=MappingProxyType(bids),
        asks=MappingProxyType(asks),
        archive_url=archive_url,
        archive_sha256=archive_sha256,
        archive_bytes=archive_bytes,
        row_count=row_count,
        snapshot_levels=snapshot_levels,
        update_count=update_count,
        snapshot_update_id=snapshot_update_id,
        first_update_id=first_update_id,
        last_update_id=last_update_id,
    )
    if snapshot.best_bid >= snapshot.best_ask:
        raise CostEvidenceError("ORDERBOOK_CROSSED_OR_EMPTY")
    return snapshot


def parse_hourly_orderbook_archive(
    raw_bytes: bytes,
    *,
    target_timestamps: Sequence[int],
    archive_url: str = "",
) -> tuple[dict[int, BookSnapshot], dict[str, object]]:
    """Validate and reconstruct exact book states for targets in one UTC hour."""
    if not isinstance(raw_bytes, bytes) or not raw_bytes:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_EMPTY")
    if not raw_bytes.startswith(b"\x1f\x8b"):
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_GZIP_INVALID")
    if len(raw_bytes) > MAX_ARCHIVE_BYTES:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_TOO_LARGE")
    targets = sorted(set(target_timestamps))
    if not targets:
        raise CostEvidenceError("ORDERBOOK_TARGETS_EMPTY")
    for target in targets:
        _validate_timestamp(target)
    hour_start = (targets[0] // 3600) * 3600
    hour_end = hour_start + 3600
    if any((target // 3600) * 3600 != hour_start for target in targets):
        raise CostEvidenceError("ORDERBOOK_TARGETS_SPAN_MULTIPLE_HOURS")
    if any(target < hour_start or target >= hour_end for target in targets):
        raise CostEvidenceError("ORDERBOOK_TARGET_OUTSIDE_HOUR")

    source_sha = hashlib.sha256(raw_bytes).hexdigest()
    book: dict[str, dict[Decimal, Decimal]] = {"1": {}, "2": {}}
    snapshots_raw: dict[int, tuple[dict[Decimal, Decimal], dict[Decimal, Decimal]]] = {}
    target_index = 0
    row_count = 0
    snapshot_levels = 0
    update_count = 0
    action_counts: Counter[str] = Counter()
    snapshot_update_id: int | None = None
    first_update_id: int | None = None
    last_update_id: int | None = None
    previous_update_id: int | None = None
    previous_merged_count: int | None = None
    previous_timestamp: Decimal | None = None
    first_timestamp: Decimal | None = None
    last_timestamp: Decimal | None = None
    snapshot_closed = False
    decoded_bytes = 0

    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes), mode="rb") as stream:
            text_stream = io.TextIOWrapper(stream, encoding="utf-8", newline="")
            reader = csv.reader(text_stream)
            for row in reader:
                if not row:
                    continue
                row_count += 1
                if len(row) != 7:
                    raise CostEvidenceError("ORDERBOOK_ROW_SCHEMA_INVALID")
                timestamp_d = _as_decimal(row[0], "ORDERBOOK_TIMESTAMP_INVALID")
                if timestamp_d < 0:
                    raise CostEvidenceError("ORDERBOOK_TIMESTAMP_INVALID")
                if previous_timestamp is not None and timestamp_d < previous_timestamp:
                    raise CostEvidenceError("ORDERBOOK_TIMESTAMP_ORDER_INVALID")
                previous_timestamp = timestamp_d
                if first_timestamp is None:
                    first_timestamp = timestamp_d
                    if row[2] == "set" and timestamp_d != Decimal(hour_start):
                        raise CostEvidenceError("ORDERBOOK_TARGET_OUTSIDE_HOUR")
                last_timestamp = timestamp_d
                if timestamp_d > Decimal(hour_end) + MAX_HOUR_TAIL_SPILL_SECONDS:
                    raise CostEvidenceError("ORDERBOOK_TIMESTAMP_OUTSIDE_ARCHIVE_HOUR")
                side, action = row[1], row[2]
                if side not in ("1", "2") or action not in ("set", "make", "take"):
                    raise CostEvidenceError("ORDERBOOK_ROW_ENUM_INVALID")
                price = _as_decimal(row[3], "ORDERBOOK_PRICE_INVALID")
                amount = _as_decimal(row[4], "ORDERBOOK_AMOUNT_INVALID")
                if price <= 0 or amount <= 0:
                    raise CostEvidenceError("ORDERBOOK_PRICE_OR_AMOUNT_NOT_POSITIVE")
                try:
                    begin_id, merged_count = int(row[5]), int(row[6])
                except (TypeError, ValueError) as exc:
                    raise CostEvidenceError("ORDERBOOK_UPDATE_ID_INVALID") from exc
                if begin_id < 0 or merged_count < 0:
                    raise CostEvidenceError("ORDERBOOK_UPDATE_ID_INVALID")
                action_counts[action] += 1

                if action == "set":
                    if snapshot_closed:
                        raise CostEvidenceError("ORDERBOOK_UNEXPECTED_SET_UPDATE")
                    if timestamp_d != Decimal(hour_start):
                        raise CostEvidenceError("ORDERBOOK_INITIAL_SNAPSHOT_TIMESTAMP_INVALID")
                    if merged_count != 0:
                        raise CostEvidenceError("ORDERBOOK_SNAPSHOT_MERGED_COUNT_INVALID")
                    if snapshot_update_id is None:
                        snapshot_update_id = begin_id
                    elif begin_id != snapshot_update_id:
                        raise CostEvidenceError("ORDERBOOK_SNAPSHOT_ID_CONFLICT")
                    if price in book[side]:
                        raise CostEvidenceError("ORDERBOOK_DUPLICATE_SNAPSHOT_LEVEL")
                    book[side][price] = amount
                    snapshot_levels += 1
                    continue

                if snapshot_update_id is None:
                    raise CostEvidenceError("ORDERBOOK_INITIAL_SNAPSHOT_MISSING")
                snapshot_closed = True
                if merged_count < 1:
                    raise CostEvidenceError("ORDERBOOK_MERGED_COUNT_INVALID")
                expected_id = (
                    snapshot_update_id + 1
                    if previous_update_id is None
                    else previous_update_id + int(previous_merged_count or 0)
                )
                if begin_id != expected_id:
                    raise CostEvidenceError("ORDERBOOK_UPDATE_SEQUENCE_GAP")
                if first_update_id is None:
                    first_update_id = begin_id
                previous_update_id = begin_id
                previous_merged_count = merged_count
                last_update_id = begin_id
                update_count += 1

                # Capture a target before the first update strictly after it.
                while target_index < len(targets) and Decimal(targets[target_index]) < timestamp_d:
                    target = targets[target_index]
                    snapshots_raw[target] = (dict(book["2"]), dict(book["1"]))
                    target_index += 1

                # Continue applying the full hour after target snapshots have
                # been captured, so the complete archive stream is integrity-checked.
                levels = book[side]
                if action == "make":
                    levels[price] = levels.get(price, Decimal("0")) + amount
                else:
                    available = levels.get(price)
                    if available is None:
                        raise CostEvidenceError("ORDERBOOK_TAKE_LEVEL_MISSING")
                    if amount > available:
                        raise CostEvidenceError("ORDERBOOK_TAKE_EXCEEDS_LEVEL")
                    remaining = available - amount
                    if remaining == 0:
                        del levels[price]
                    else:
                        levels[price] = remaining

            decoded_bytes = text_stream.buffer.tell() if hasattr(text_stream, "buffer") else 0
    except CostEvidenceError:
        raise
    except (OSError, EOFError, UnicodeDecodeError, csv.Error) as exc:
        raise CostEvidenceError("ORDERBOOK_ARCHIVE_DECODE_INVALID") from exc

    if snapshot_update_id is None or snapshot_levels == 0:
        raise CostEvidenceError("ORDERBOOK_INITIAL_SNAPSHOT_MISSING")
    if first_timestamp != Decimal(hour_start):
        raise CostEvidenceError("ORDERBOOK_INITIAL_SNAPSHOT_TIMESTAMP_INVALID")
    if last_timestamp is None or last_timestamp > Decimal(hour_end) + MAX_HOUR_TAIL_SPILL_SECONDS:
        raise CostEvidenceError("ORDERBOOK_TIMESTAMP_OUTSIDE_ARCHIVE_HOUR")
    while target_index < len(targets):
        target = targets[target_index]
        snapshots_raw[target] = (dict(book["2"]), dict(book["1"]))
        target_index += 1

    results: dict[int, BookSnapshot] = {}
    for target in targets:
        bids, asks = snapshots_raw[target]
        target_book = {"2": bids, "1": asks}
        results[target] = _snapshot_from_book(
            target=target,
            hour_start=hour_start,
            book=target_book,
            archive_url=archive_url,
            archive_sha256=source_sha,
            archive_bytes=len(raw_bytes),
            row_count=row_count,
            snapshot_levels=snapshot_levels,
            update_count=update_count,
            snapshot_update_id=snapshot_update_id,
            first_update_id=first_update_id,
            last_update_id=last_update_id,
        )

    metadata: dict[str, object] = {
        "model_id": MODEL_ID,
        "archive_url": archive_url,
        "archive_sha256": source_sha,
        "archive_bytes": len(raw_bytes),
        "decoded_bytes": decoded_bytes,
        "row_count": row_count,
        "snapshot_levels": snapshot_levels,
        "snapshot_update_id": snapshot_update_id,
        "update_count": update_count,
        "first_update_id": first_update_id,
        "last_update_id": last_update_id,
        "sequence_gap_count": 0,
        "timestamp_order_errors": 0,
        "action_counts": dict(sorted(action_counts.items())),
        "first_timestamp": str(first_timestamp),
        "last_timestamp": str(last_timestamp),
    }
    return results, metadata


def fetch_historical_orderbook_snapshots(
    target_timestamps: Sequence[int],
    *,
    downloader: Callable[[str], bytes] | None = None,
) -> tuple[dict[int, BookSnapshot], dict[str, object]]:
    """Fetch each required UTC hour once; keep raw archive bytes in memory only."""
    if not target_timestamps:
        raise CostEvidenceError("ORDERBOOK_TARGETS_EMPTY")
    for target in target_timestamps:
        _validate_timestamp(target)
    groups: dict[int, list[int]] = {}
    for target in sorted(set(target_timestamps)):
        hour_start = (target // 3600) * 3600
        groups.setdefault(hour_start, []).append(target)
    fetch = downloader or download_gateio_orderbook_archive
    snapshots: dict[int, BookSnapshot] = {}
    source_sha_by_hour: dict[str, str] = {}
    archive_metadata_by_hour: dict[str, dict[str, object]] = {}
    for hour_start, targets in sorted(groups.items()):
        url = build_gateio_orderbook_archive_url(hour_start)
        raw = fetch(url)
        parsed, metadata = parse_hourly_orderbook_archive(
            raw, target_timestamps=targets, archive_url=url
        )
        snapshots.update(parsed)
        key = str(hour_start)
        source_sha_by_hour[key] = str(metadata["archive_sha256"])
        archive_metadata_by_hour[key] = metadata
        del raw
    return snapshots, {
        "model_id": MODEL_ID,
        "archive_count": len(groups),
        "source_sha256_by_hour": source_sha_by_hour,
        "archive_metadata_by_hour": archive_metadata_by_hour,
        "target_count": len(snapshots),
    }


def sweep_base_quantity(
    book: BookSnapshot, *, side: str, base_quantity: Decimal
) -> SweepResult:
    """Sweep actual asks for BUY or bids for SELL using exact base quantity."""
    if side not in ("BUY", "SELL"):
        raise CostEvidenceError("ORDERBOOK_EXECUTION_SIDE_INVALID")
    if not isinstance(base_quantity, Decimal) or not base_quantity.is_finite() or base_quantity <= 0:
        raise CostEvidenceError("ORDERBOOK_BASE_QUANTITY_INVALID")
    mid = book.mid
    if mid <= 0:
        raise CostEvidenceError("ORDERBOOK_MID_INVALID")
    levels = book.asks if side == "BUY" else book.bids
    ordered = sorted(levels.items(), key=lambda item: item[0], reverse=(side == "SELL"))
    remaining = base_quantity
    quote_value = Decimal("0")
    levels_consumed = 0
    for price, available in ordered:
        if available <= 0:
            raise CostEvidenceError("ORDERBOOK_LEVEL_QUANTITY_INVALID")
        taken = min(remaining, available)
        quote_value += taken * price
        remaining -= taken
        levels_consumed += 1
        if remaining == 0:
            break
    if remaining > 0:
        raise CostEvidenceError("ORDERBOOK_INSUFFICIENT_DEPTH")
    vwap = quote_value / base_quantity
    slippage_bps = (
        (vwap - mid) / mid * Decimal("10000")
        if side == "BUY"
        else (mid - vwap) / mid * Decimal("10000")
    )
    if slippage_bps < 0:
        raise CostEvidenceError("ORDERBOOK_EXECUTION_BETTER_THAN_MID")
    return SweepResult(
        side=side,
        base_quantity=base_quantity,
        quote_value=quote_value,
        vwap=vwap,
        mid=mid,
        slippage_bps=slippage_bps,
        levels_consumed=levels_consumed,
    )


def build_spot_cost_evidence(
    *,
    entry_book: BookSnapshot,
    exit_book: BookSnapshot,
    quote_notional_usdt: Decimal,
    direction: str = "LONG",
) -> dict[str, object]:
    """Compute observed long Spot book impact; account fees remain unverified."""
    if direction != "LONG":
        raise CostEvidenceError("SPOT_SHORT_UNSUPPORTED")
    if (
        not isinstance(quote_notional_usdt, Decimal)
        or not quote_notional_usdt.is_finite()
        or quote_notional_usdt <= 0
    ):
        raise CostEvidenceError("ORDERBOOK_NOTIONAL_INVALID")
    if exit_book.target_timestamp < entry_book.target_timestamp:
        raise CostEvidenceError("ORDERBOOK_EXIT_BEFORE_ENTRY")
    with localcontext() as context:
        context.prec = 60
        base_quantity = quote_notional_usdt / entry_book.mid
        entry = sweep_base_quantity(
            entry_book, side="BUY", base_quantity=base_quantity
        )
        exit_ = sweep_base_quantity(
            exit_book, side="SELL", base_quantity=base_quantity
        )
        entry_impact_quote = max(
            Decimal("0"), (entry.vwap - entry.mid) * base_quantity
        )
        exit_impact_quote = max(
            Decimal("0"), (exit_.mid - exit_.vwap) * base_quantity
        )
        market_impact_quote = entry_impact_quote + exit_impact_quote
        round_trip_impact_bps = (
            market_impact_quote / quote_notional_usdt * Decimal("10000")
        )
    return {
        "model_id": MODEL_ID,
        "direction": direction,
        "quote_notional_usdt": _decimal_text(quote_notional_usdt),
        "base_quantity": _decimal_text(base_quantity),
        "entry": {
            "timestamp": entry_book.target_timestamp,
            "archive_url": entry_book.archive_url,
            "archive_sha256": entry_book.archive_sha256,
            "best_bid": _decimal_text(entry_book.best_bid),
            "best_ask": _decimal_text(entry_book.best_ask),
            "mid": _decimal_text(entry.mid),
            "spread_bps": _decimal_text(entry_book.spread_bps),
            "side": entry.side,
            "vwap": _decimal_text(entry.vwap),
            "slippage_bps": _decimal_text(entry.slippage_bps),
            "quote_value": _decimal_text(entry.quote_value),
            "levels_consumed": entry.levels_consumed,
        },
        "exit": {
            "timestamp": exit_book.target_timestamp,
            "archive_url": exit_book.archive_url,
            "archive_sha256": exit_book.archive_sha256,
            "best_bid": _decimal_text(exit_book.best_bid),
            "best_ask": _decimal_text(exit_book.best_ask),
            "mid": _decimal_text(exit_.mid),
            "spread_bps": _decimal_text(exit_book.spread_bps),
            "side": exit_.side,
            "vwap": _decimal_text(exit_.vwap),
            "slippage_bps": _decimal_text(exit_.slippage_bps),
            "quote_value": _decimal_text(exit_.quote_value),
            "levels_consumed": exit_.levels_consumed,
        },
        "entry_market_impact_quote": _decimal_text(entry_impact_quote),
        "exit_market_impact_quote": _decimal_text(exit_impact_quote),
        "market_impact_quote": _decimal_text(market_impact_quote),
        "round_trip_market_impact_bps": _decimal_text(round_trip_impact_bps),
        "market_impact_evidence_verified": True,
        "fee_evidence_status": "UNVERIFIED",
        "all_in_cost_verified": False,
        "costs_verified": False,
        "performance_eligible": False,
        "research_only": True,
        "research_eligible": False,
        "training_eligible": False,
        "matured": False,
        "provenance_complete": False,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "mother_decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
        "paper_activation": False,
        "exit_timing_model": "CANDLE_CLOSE_PROXY",
    }