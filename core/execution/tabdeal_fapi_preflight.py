"""Read-only Tabdeal FAPI capability preflight.

This deliberately does not implement authenticated requests or order writes.
It verifies public venue reachability and exact instrument identity while
keeping leverage permission and execution readiness explicitly unverified.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

BASE_URL = "https://api1.tabdeal.org/r/fapi/v1"
EXPECTED_SYMBOL = "BTC_USDT"
USER_AGENT = "HES-Trade-Agent-ReadOnly-Preflight/1.0"


class TabdealPreflightError(RuntimeError):
    pass


def _http_get(path: str, timeout: float = 10.0) -> tuple[int, bytes]:
    request = urllib.request.Request(
        f"{BASE_URL}/{path}", headers={"User-Agent": USER_AGENT}, method="GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TabdealPreflightError(f"PUBLIC_ENDPOINT_UNAVAILABLE:{path}") from exc


def _json_get(path: str, getter: Callable[[str], tuple[int, bytes]]) -> tuple[Any, str]:
    status, body = getter(path)
    if status != 200:
        raise TabdealPreflightError(f"PUBLIC_ENDPOINT_HTTP_{status}:{path}")
    digest = hashlib.sha256(body).hexdigest()
    try:
        return json.loads(body), digest
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TabdealPreflightError(f"PUBLIC_ENDPOINT_INVALID_JSON:{path}") from exc


def run_tabdeal_fapi_preflight(
    *, getter: Callable[[str], tuple[int, bytes]] = _http_get,
    expected_symbol: str = EXPECTED_SYMBOL,
    local_time_ms: Callable[[], int] | None = None,
) -> dict[str, Any]:
    """Read ping, server time and exchangeInfo; never submits or signs requests."""
    started = datetime.now(timezone.utc).isoformat()
    ping, ping_hash = _json_get("ping", getter)
    if not isinstance(ping, dict):
        raise TabdealPreflightError("PING_RESPONSE_SHAPE_INVALID")

    server_time, time_hash = _json_get("time", getter)
    if not isinstance(server_time, dict) or type(server_time.get("serverTime")) is not int:
        raise TabdealPreflightError("SERVER_TIME_RESPONSE_INVALID")

    exchange_info, exchange_hash = _json_get("exchangeInfo", getter)
    if not isinstance(exchange_info, dict) or not isinstance(exchange_info.get("symbols"), list):
        raise TabdealPreflightError("EXCHANGE_INFO_RESPONSE_INVALID")

    matches = [
        row for row in exchange_info["symbols"]
        if isinstance(row, dict) and row.get("symbol") == expected_symbol
    ]
    if len(matches) != 1:
        raise TabdealPreflightError(
            "EXPECTED_SYMBOL_NOT_UNIQUE:" + expected_symbol + f":matches={len(matches)}"
        )
    instrument = matches[0]
    for key in ("status", "baseAsset", "quoteAsset", "pricePrecision", "quantityPrecision"):
        if key not in instrument:
            raise TabdealPreflightError(f"INSTRUMENT_FIELD_MISSING:{key}")
    if instrument["status"] != "TRADING":
        raise TabdealPreflightError("INSTRUMENT_NOT_TRADING")
    if instrument["baseAsset"] != "BTC" or instrument["quoteAsset"] != "USDT":
        raise TabdealPreflightError("INSTRUMENT_ASSET_MAPPING_MISMATCH")
    if type(instrument["pricePrecision"]) is not int or type(instrument["quantityPrecision"]) is not int:
        raise TabdealPreflightError("INSTRUMENT_PRECISION_INVALID")

    local_ms = (local_time_ms or (lambda: int(time.time() * 1000)))()
    if type(local_ms) is not int:
        raise TabdealPreflightError("LOCAL_CLOCK_INVALID")
    server_ms = server_time["serverTime"]

    return {
        "schema": "hes_tabdeal_fapi_readonly_preflight_v1",
        "retrieved_at_utc": started,
        "venue": "tabdeal",
        "api_family": "FAPI",
        "base_url": BASE_URL,
        "connectivity": "OK",
        "ping": "OK",
        "server_time_ms": server_ms,
        "local_time_ms": local_ms,
        "server_clock_offset_ms": server_ms - local_ms,
        "market_count": len(exchange_info["symbols"]),
        "instrument": {
            "symbol": instrument["symbol"],
            "status": instrument["status"],
            "base_asset": instrument["baseAsset"],
            "quote_asset": instrument["quoteAsset"],
            "price_precision": instrument["pricePrecision"],
            "quantity_precision": instrument["quantityPrecision"],
        },
        "target_leverage": 20,
        "target_leverage_supported": "UNKNOWN_NOT_EXPOSED_BY_PUBLIC_EXCHANGE_INFO",
        "max_leverage_verified": False,
        "margin_mode_verified": False,
        "position_mode_verified": False,
        "execution_ready": False,
        "order_submission_performed": False,
        "authenticated_endpoints_called": False,
        "response_sha256": {
            "ping": ping_hash,
            "time": time_hash,
            "exchange_info": exchange_hash,
        },
    }
