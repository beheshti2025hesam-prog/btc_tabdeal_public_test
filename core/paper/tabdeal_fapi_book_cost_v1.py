"""Read-only Tabdeal FAPI depth cost estimator; never feeds strategy indicators."""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Mapping

D = Decimal
BASE_URL = "https://api1.tabdeal.org/r/fapi/v1/depth"
SYMBOL = "BTC_USDT"
DEPTH_LIMIT = 100
MIN_SLIPPAGE_BPS = D("5")
FEE_STRESS_BPS_PER_SIDE = D("11")
MAX_SNAPSHOT_AGE_MS = 2000


class BookCostError(ValueError):
    pass


@dataclass(frozen=True)
class SideSweep:
    vwap_price: str
    filled_base_quantity: str
    slippage_bps_from_mid: str
    stress_slippage_bps_per_side: str
    consumed_levels: int


@dataclass(frozen=True)
class BookCostEstimate:
    status: str
    venue: str
    symbol: str
    source_endpoint: str
    purpose: str
    received_at_utc: str
    age_ms: int
    response_sha256: str
    opaque_last_update_id: str
    quote_notional_usdt: str
    mid_price: str
    spread_bps: str
    fee_stress_bps_per_side: str
    buy: SideSweep
    sell: SideSweep
    execution_enabled: bool = False
    orders_placed: bool = False


def _decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool):
        raise BookCostError(f"{field}_INVALID")
    try:
        result = D(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise BookCostError(f"{field}_INVALID") from None
    if not result.is_finite() or result <= 0:
        raise BookCostError(f"{field}_INVALID")
    return result


def _parse_levels(raw: object, name: str, *, descending: bool) -> tuple[tuple[Decimal, Decimal], ...]:
    if not isinstance(raw, list) or not raw:
        raise BookCostError(f"{name}_MISSING_OR_EMPTY")
    levels = []
    for i, row in enumerate(raw):
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise BookCostError(f"{name}_LEVEL_{i}_SHAPE_INVALID")
        price = _decimal(row[0], f"{name}_LEVEL_{i}_PRICE")
        quantity = _decimal(row[1], f"{name}_LEVEL_{i}_QUANTITY")
        levels.append((price, quantity))
    prices = [p for p, _ in levels]
    if len(set(prices)) != len(prices):
        raise BookCostError(f"{name}_DUPLICATE_PRICE_LEVEL")
    expected = sorted(prices, reverse=descending)
    if prices != expected:
        raise BookCostError(f"{name}_PRICE_ORDER_INVALID")
    return tuple(levels)


def _sweep(levels: tuple[tuple[Decimal, Decimal], ...], quote_notional: Decimal,
           mid: Decimal, *, buy: bool) -> SideSweep:
    remaining = quote_notional
    filled_qty = D("0")
    filled_quote = D("0")
    consumed = 0
    for price, available_qty in levels:
        available_quote = price * available_qty
        used_quote = min(remaining, available_quote)
        used_qty = used_quote / price
        filled_quote += used_quote
        filled_qty += used_qty
        remaining -= used_quote
        consumed += 1
        if remaining <= 0:
            break
    if remaining > D("0") or filled_qty <= 0:
        raise BookCostError("INSUFFICIENT_VISIBLE_BOOK_DEPTH_FOR_NOTIONAL")
    vwap = filled_quote / filled_qty
    impact = ((vwap - mid) if buy else (mid - vwap)) / mid * D("10000")
    if impact < 0:
        raise BookCostError("BOOK_SWEEP_IMPROVES_THROUGH_MID_INVALID")
    stress = max(MIN_SLIPPAGE_BPS, impact)
    return SideSweep(
        vwap_price=str(vwap),
        filled_base_quantity=str(filled_qty),
        slippage_bps_from_mid=str(impact),
        stress_slippage_bps_per_side=str(stress),
        consumed_levels=consumed,
    )


def estimate_book_cost(raw_payload: bytes | str | Mapping[str, object], *,
                       quote_notional_usdt: Decimal | str | int,
                       received_at: datetime,
                       now: datetime | None = None,
                       symbol: str = SYMBOL) -> BookCostEstimate:
    """Estimate immediate hypothetical sweep cost from one fresh REST snapshot.

    The opaque REST lastUpdateId is retained for audit only. It is not interpreted
    as a trade ID, stream sequence, continuity guarantee, or reconnect key.
    """
    if symbol != SYMBOL:
        raise BookCostError("EXECUTION_COST_SYMBOL_SCOPE_MISMATCH")
    if received_at.tzinfo is None or received_at.utcoffset() is None:
        raise BookCostError("RECEIVE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise BookCostError("NOW_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    age_ms = int((now - received_at).total_seconds() * 1000)
    if age_ms < 0 or age_ms > MAX_SNAPSHOT_AGE_MS:
        raise BookCostError("BOOK_SNAPSHOT_STALE_OR_FUTURE")
    if isinstance(raw_payload, bytes):
        raw = raw_payload
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise BookCostError("DEPTH_RESPONSE_INVALID_JSON") from None
    elif isinstance(raw_payload, str):
        raw = raw_payload.encode("utf-8")
        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            raise BookCostError("DEPTH_RESPONSE_INVALID_JSON") from None
    elif isinstance(raw_payload, Mapping):
        payload = dict(raw_payload)
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    else:
        raise BookCostError("DEPTH_RESPONSE_TYPE_INVALID")
    if not isinstance(payload, dict):
        raise BookCostError("DEPTH_RESPONSE_SHAPE_INVALID")
    update_id = payload.get("lastUpdateId")
    if type(update_id) is int and update_id >= 0:
        opaque_id = str(update_id)
    elif isinstance(update_id, str) and update_id.isdigit():
        opaque_id = update_id
    else:
        raise BookCostError("DEPTH_OPAQUE_UPDATE_ID_MISSING_OR_INVALID")
    bids = _parse_levels(payload.get("bids"), "BIDS", descending=True)
    asks = _parse_levels(payload.get("asks"), "ASKS", descending=False)
    best_bid, best_ask = bids[0][0], asks[0][0]
    if best_bid >= best_ask:
        raise BookCostError("ORDER_BOOK_CROSSED_OR_LOCKED")
    mid = (best_bid + best_ask) / D("2")
    notional = _decimal(quote_notional_usdt, "QUOTE_NOTIONAL")
    buy = _sweep(asks, notional, mid, buy=True)
    sell = _sweep(bids, notional, mid, buy=False)
    spread_bps = (best_ask - best_bid) / mid * D("10000")
    return BookCostEstimate(
        status="ESTIMATED_READ_ONLY_SNAPSHOT",
        venue="tabdeal",
        symbol=symbol,
        source_endpoint=BASE_URL,
        purpose="EXECUTION_COST_ONLY_NOT_STRATEGY_DATA",
        received_at_utc=received_at.astimezone(timezone.utc).isoformat(),
        age_ms=age_ms,
        response_sha256=hashlib.sha256(raw).hexdigest(),
        opaque_last_update_id=opaque_id,
        quote_notional_usdt=str(notional),
        mid_price=str(mid),
        spread_bps=str(spread_bps),
        fee_stress_bps_per_side=str(FEE_STRESS_BPS_PER_SIDE),
        buy=buy,
        sell=sell,
    )


def fetch_live_book_cost(*, quote_notional_usdt: Decimal | str | int,
                         opener: Callable = urllib.request.urlopen,
                         clock: Callable[[], datetime] | None = None,
                         timeout: float = 5.0) -> BookCostEstimate:
    """Fetch public depth only; no credentials and no write-capable method."""
    query = urllib.parse.urlencode({"symbol": SYMBOL, "limit": DEPTH_LIMIT})
    request = urllib.request.Request(
        f"{BASE_URL}?{query}",
        headers={"User-Agent": "HES-Trade-Agent-Paper-Book-Cost/1.0"},
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            if getattr(response, "status", 200) != 200:
                raise BookCostError("TABDEAL_PUBLIC_DEPTH_HTTP_ERROR")
            raw = response.read()
    except BookCostError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        raise BookCostError("TABDEAL_PUBLIC_DEPTH_UNAVAILABLE") from None
    received = (clock or (lambda: datetime.now(timezone.utc)))()
    return estimate_book_cost(raw, quote_notional_usdt=quote_notional_usdt,
                              received_at=received, now=received)


def apply_book_cost_floor_to_futures_config(config, estimate: BookCostEstimate, *,
                                            now: datetime | None = None):
    """Return a paper-simulator config with the worse live-book side as slippage floor.

    The snapshot is a forward execution-cost observation only. It does not
    populate funding, mark-price, liquidation, fee-tier or contract evidence.
    """
    from dataclasses import replace
    from core.paper.futures_simulator_v1 import FuturesSimulatorConfig

    if not isinstance(config, FuturesSimulatorConfig):
        raise BookCostError("FUTURES_SIMULATOR_CONFIG_TYPE_INVALID")
    if not isinstance(estimate, BookCostEstimate):
        raise BookCostError("BOOK_COST_ESTIMATE_TYPE_INVALID")
    if (estimate.status != "ESTIMATED_READ_ONLY_SNAPSHOT"
            or estimate.venue != "tabdeal" or estimate.symbol != SYMBOL
            or estimate.purpose != "EXECUTION_COST_ONLY_NOT_STRATEGY_DATA"
            or estimate.execution_enabled or estimate.orders_placed):
        raise BookCostError("BOOK_COST_ESTIMATE_NOT_AUTHORIZED_FOR_PAPER_SIZING")
    now = now or datetime.now(timezone.utc)
    received = datetime.fromisoformat(estimate.received_at_utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise BookCostError("NOW_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    age_ms = int((now - received).total_seconds() * 1000)
    if age_ms < 0 or age_ms > MAX_SNAPSHOT_AGE_MS:
        raise BookCostError("BOOK_SNAPSHOT_STALE_OR_FUTURE")
    worst_bps = max(D(estimate.buy.stress_slippage_bps_per_side),
                    D(estimate.sell.stress_slippage_bps_per_side))
    dynamic_floor = worst_bps / D("10000")
    return replace(config, slippage_per_side=max(config.slippage_per_side, dynamic_floor))
