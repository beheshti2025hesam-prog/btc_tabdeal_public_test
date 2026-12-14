"""Read-only Tabdeal FAPI depth cost estimator and reproducible evidence capture.

This module is execution-cost-only. It never feeds strategy indicators, never
places orders, and never interprets the opaque book update ID as a trade sequence.
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Mapping, Sequence

D = Decimal
BASE_URL = "https://api1.tabdeal.org/r/fapi/v1/depth"
SYMBOL = "BTC_USDT"
DEPTH_LIMIT = 100
MIN_SLIPPAGE_BPS = D("5")
FEE_STRESS_BPS_PER_SIDE = D("11")
MAX_SNAPSHOT_AGE_MS = 2000
DEFAULT_QUOTE_NOTIONALS_USDT = ("100", "500", "1000")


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
    if prices != sorted(prices, reverse=descending):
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
    """Estimate a hypothetical sweep from one fresh public REST depth snapshot.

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
    age_seconds = (now - received_at).total_seconds()
    # Check the precise timedelta before truncating for the reported integer age.
    # Otherwise a 2,000.9 ms snapshot or a 0.1 ms future timestamp can round
    # into the accepted integer boundary.
    if age_seconds < 0 or age_seconds > MAX_SNAPSHOT_AGE_MS / 1000:
        raise BookCostError("BOOK_SNAPSHOT_STALE_OR_FUTURE")
    age_ms = int(age_seconds * 1000)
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


def fetch_depth_snapshot(
    *,
    opener: Callable = urllib.request.urlopen,
    clock: Callable[[], datetime] | None = None,
    timeout: float = 5.0,
) -> tuple[bytes, datetime, int]:
    """Fetch one public depth payload with GET only and return exact response bytes."""
    query = urllib.parse.urlencode({"symbol": SYMBOL, "limit": DEPTH_LIMIT})
    request = urllib.request.Request(
        f"{BASE_URL}?{query}",
        headers={"User-Agent": "HES-Trade-Agent-Paper-Book-Cost/1.0"},
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise BookCostError("TABDEAL_PUBLIC_DEPTH_HTTP_ERROR")
            raw = response.read()
    except BookCostError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        raise BookCostError("TABDEAL_PUBLIC_DEPTH_UNAVAILABLE") from None
    received = (clock or (lambda: datetime.now(timezone.utc)))()
    if not isinstance(raw, bytes) or not raw:
        raise BookCostError("TABDEAL_PUBLIC_DEPTH_EMPTY_RESPONSE")
    if received.tzinfo is None or received.utcoffset() is None:
        raise BookCostError("RECEIVE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    return raw, received, status


def build_book_cost_evidence_record(
    raw_response: bytes,
    *,
    received_at: datetime,
    quote_notionals_usdt: Sequence[Decimal | str | int] = DEFAULT_QUOTE_NOTIONALS_USDT,
    http_status: int = 200,
) -> dict:
    """Create a reproducible record preserving the exact public response bytes."""
    if http_status != 200:
        raise BookCostError("TABDEAL_PUBLIC_DEPTH_HTTP_ERROR")
    if not isinstance(raw_response, bytes) or not raw_response:
        raise BookCostError("TABDEAL_PUBLIC_DEPTH_EMPTY_RESPONSE")
    try:
        raw_text = raw_response.decode("utf-8")
        raw_payload = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BookCostError("DEPTH_RESPONSE_INVALID_JSON") from None
    if not isinstance(raw_payload, dict):
        raise BookCostError("DEPTH_RESPONSE_SHAPE_INVALID")
    estimates = [
        asdict(estimate_book_cost(
            raw_response,
            quote_notional_usdt=notional,
            received_at=received_at,
            now=received_at,
        ))
        for notional in quote_notionals_usdt
    ]
    response_sha = hashlib.sha256(raw_response).hexdigest()
    if not estimates or any(item["response_sha256"] != response_sha for item in estimates):
        raise BookCostError("DEPTH_EVIDENCE_HASH_MISMATCH")
    return {
        "schema": "hes_tabdeal_public_depth_cost_observation_v1",
        "captured_at_utc": received_at.astimezone(timezone.utc).isoformat(),
        "http_status": http_status,
        "source_endpoint": BASE_URL,
        "source_method": "GET",
        "symbol": SYMBOL,
        "response_bytes": len(raw_response),
        "raw_response_sha256": response_sha,
        "raw_response_utf8": raw_text,
        "raw_response": raw_payload,
        "estimates": estimates,
        "model_constants": {
            "minimum_slippage_floor_bps_per_side": str(MIN_SLIPPAGE_BPS),
            "conservative_fee_stress_bps_per_side": str(FEE_STRESS_BPS_PER_SIDE),
        },
        "evidence_scope": (
            "single public depth snapshot; not a verified fee tier, historical slippage "
            "distribution, fill model, or all-in cost certification"
        ),
        "cost_model_verified": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def fetch_live_book_cost(*, quote_notional_usdt: Decimal | str | int,
                         opener: Callable = urllib.request.urlopen,
                         clock: Callable[[], datetime] | None = None,
                         timeout: float = 5.0) -> BookCostEstimate:
    """Convenience estimate from one public GET; never uses credentials or write methods."""
    raw, received, _ = fetch_depth_snapshot(opener=opener, clock=clock, timeout=timeout)
    return estimate_book_cost(
        raw,
        quote_notional_usdt=quote_notional_usdt,
        received_at=received,
        now=received,
    )
