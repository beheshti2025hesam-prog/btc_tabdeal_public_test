"""Independent read-only verification of a pinned Mother snapshot against Gate.io Spot REST.

This module never calls an order endpoint and never changes production state.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from typing import Any, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

GATEIO_CANDLE_URL = "https://api.gateio.ws/api/v4/spot/candlesticks"
USER_AGENT = "HES-Independent-Gateio-Witness/1.0"
MAX_RESPONSE_BYTES = 2_000_000
TIMEFRAMES = {"15m": 900, "1h": 3600, "4h": 14400, "1m": 60}
INPUT_SCHEMA = "hes.gateio_mother_snapshot_witness_input.v1"
REPORT_SCHEMA = "hes.gateio_mother_snapshot_witness_report.v1"


class WitnessValidationError(ValueError):
    """The pinned input or an exchange response violates the witness contract."""


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_closed(value: Any) -> bool:
    return value is True or str(value).strip().lower() in {"true", "1"}


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


def normalize_gateio_candle(row: Sequence[Any]) -> dict[str, Any]:
    """Normalize Gate.io's [timestamp, quote, close, high, low, open, base, closed] row."""
    if not isinstance(row, (list, tuple)) or len(row) < 8:
        raise WitnessValidationError("GATEIO_CANDLE_SCHEMA_INVALID")
    try:
        return {
            "open_time": int(row[0]),
            "open": str(row[5]),
            "high": str(row[3]),
            "low": str(row[4]),
            "close": str(row[2]),
            "volume": str(row[6]),
            "quote_volume": str(row[1]),
            "closed": _is_closed(row[7]),
        }
    except (TypeError, ValueError, IndexError) as exc:
        raise WitnessValidationError("GATEIO_CANDLE_VALUE_INVALID") from exc


def normalize_local_candle(row: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a local Mother candle using only exchange-value fields."""
    if not isinstance(row, Mapping):
        raise WitnessValidationError("LOCAL_CANDLE_SCHEMA_INVALID")
    try:
        return {
            "open_time": int(row["open_time"]),
            "open": str(row["open"]),
            "high": str(row["high"]),
            "low": str(row["low"]),
            "close": str(row["close"]),
            "volume": str(row["volume"]),
            "quote_volume": str(row["quote_volume"]),
            "closed": _is_closed(row["closed"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise WitnessValidationError("LOCAL_CANDLE_VALUE_INVALID") from exc


def canonical_market_values_sha256(rows: Sequence[Mapping[str, Any]]) -> str:
    """Hash normalized exchange values; excludes local observation/transport metadata."""
    normalized = [dict(row) for row in rows]
    payload = json.dumps(
        normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return sha256(payload).hexdigest()


def expected_open_times(spec: Mapping[str, Any]) -> list[int]:
    """Return the exact contiguous closed-candle timestamps pinned in the input."""
    try:
        count = spec["rows"]
        interval = spec["interval_seconds"]
        first = spec["first_open_time"]
        last = spec["last_open_time"]
    except KeyError as exc:
        raise WitnessValidationError("TIMEFRAME_WINDOW_FIELDS_MISSING") from exc
    if type(count) is not int or not 1 <= count <= 1000:
        raise WitnessValidationError("TIMEFRAME_ROW_COUNT_INVALID")
    if type(interval) is not int or interval <= 0:
        raise WitnessValidationError("TIMEFRAME_INTERVAL_INVALID")
    if type(first) is not int or type(last) is not int or last < first:
        raise WitnessValidationError("TIMEFRAME_WINDOW_INVALID")
    if last - first != (count - 1) * interval:
        raise WitnessValidationError("TIMEFRAME_WINDOW_NOT_CONTIGUOUS")
    return list(range(first, last + interval, interval))


def validate_witness_input(document: Mapping[str, Any]) -> None:
    if not isinstance(document, Mapping) or document.get("schema") != INPUT_SCHEMA:
        raise WitnessValidationError("WITNESS_INPUT_SCHEMA_INVALID")
    if document.get("source") != "gateio_public_spot":
        raise WitnessValidationError("WITNESS_SOURCE_INVALID")
    if document.get("symbol") != "BTC_USDT":
        raise WitnessValidationError("WITNESS_SYMBOL_INVALID")
    if not _is_sha256(document.get("mother_snapshot_sha256")):
        raise WitnessValidationError("MOTHER_SNAPSHOT_DIGEST_INVALID")
    if not _is_sha256(document.get("mother_audit_sha256")):
        raise WitnessValidationError("MOTHER_AUDIT_DIGEST_INVALID")
    try:
        captured = datetime.fromisoformat(str(document["captured_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise WitnessValidationError("WITNESS_CAPTURE_TIME_INVALID") from exc
    if captured.tzinfo is None:
        raise WitnessValidationError("WITNESS_CAPTURE_TIME_MUST_BE_AWARE")
    timeframes = document.get("timeframes")
    if not isinstance(timeframes, Mapping) or set(timeframes) != set(TIMEFRAMES):
        raise WitnessValidationError("WITNESS_TIMEFRAME_SET_INVALID")
    for timeframe, interval in TIMEFRAMES.items():
        spec = timeframes[timeframe]
        if not isinstance(spec, Mapping):
            raise WitnessValidationError("TIMEFRAME_SPEC_INVALID")
        if spec.get("interval_seconds") != interval:
            raise WitnessValidationError("TIMEFRAME_INTERVAL_DOES_NOT_MATCH")
        if spec.get("rows") != 240:
            raise WitnessValidationError("TIMEFRAME_MUST_PIN_240_ROWS")
        expected_open_times(spec)
        if not _is_sha256(spec.get("mother_batch_sha256")):
            raise WitnessValidationError("MOTHER_BATCH_DIGEST_INVALID")
        if not _is_sha256(spec.get("market_values_sha256")):
            raise WitnessValidationError("MARKET_VALUES_DIGEST_INVALID")


def verify_timeframe_rows(
    timeframe: str,
    spec: Mapping[str, Any],
    gateio_rows: Sequence[Sequence[Any]],
    *,
    response_sha256: str,
    server_date: str | None = None,
) -> dict[str, Any]:
    """Compare the exact pinned local candle window with an independent Gate.io response."""
    if timeframe not in TIMEFRAMES:
        raise WitnessValidationError("UNSUPPORTED_TIMEFRAME")
    times = expected_open_times(spec)
    expected_set = set(times)
    by_time: dict[int, Sequence[Any]] = {}
    duplicates: list[int] = []
    for raw in gateio_rows:
        if not isinstance(raw, (list, tuple)) or len(raw) < 8:
            raise WitnessValidationError("GATEIO_RESPONSE_ROW_INVALID")
        try:
            open_time = int(raw[0])
        except (TypeError, ValueError) as exc:
            raise WitnessValidationError("GATEIO_RESPONSE_TIMESTAMP_INVALID") from exc
        if open_time not in expected_set:
            continue
        if open_time in by_time:
            duplicates.append(open_time)
        else:
            by_time[open_time] = raw

    missing = [timestamp for timestamp in times if timestamp not in by_time]
    if duplicates or missing:
        return {
            "timeframe": timeframe,
            "match": False,
            "expected_rows": len(times),
            "verified_rows": 0,
            "missing_open_times": missing[:10],
            "duplicate_open_times": sorted(set(duplicates))[:10],
            "expected_market_values_sha256": spec["market_values_sha256"],
            "observed_market_values_sha256": None,
            "response_sha256": response_sha256,
            "server_date": server_date,
        }

    normalized = [normalize_gateio_candle(by_time[timestamp]) for timestamp in times]
    unclosed = [row["open_time"] for row in normalized if row["closed"] is not True]
    observed_digest = canonical_market_values_sha256(normalized)
    expected_digest = str(spec["market_values_sha256"])
    return {
        "timeframe": timeframe,
        "match": observed_digest == expected_digest and not unclosed,
        "expected_rows": len(times),
        "verified_rows": len(normalized) if not unclosed else len(normalized) - len(unclosed),
        "first_open_time": times[0],
        "last_open_time": times[-1],
        "unclosed_open_times": unclosed[:10],
        "missing_open_times": [],
        "duplicate_open_times": [],
        "expected_market_values_sha256": expected_digest,
        "observed_market_values_sha256": observed_digest,
        "mother_batch_sha256": spec["mother_batch_sha256"],
        "response_sha256": response_sha256,
        "server_date": server_date,
    }


def fetch_gateio_candles(timeframe: str, *, rows: int = 240, timeout: float = 20.0):
    """Fetch only the public Spot candlestick endpoint; no authenticated/order APIs."""
    if timeframe not in TIMEFRAMES or type(rows) is not int or not 1 <= rows <= 1000:
        raise WitnessValidationError("GATEIO_REQUEST_SCOPE_INVALID")
    params = urlencode({"currency_pair": "BTC_USDT", "interval": timeframe, "limit": min(1000, max(500, rows + 20))})
    url = GATEIO_CANDLE_URL + "?" + params
    request = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with build_opener(_RejectRedirects()).open(request, timeout=timeout) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
            headers = dict(response.headers.items())
            final_url = response.geturl()
    except HTTPError as exc:
        raise WitnessValidationError(f"GATEIO_HTTP_{exc.code}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise WitnessValidationError("GATEIO_PUBLIC_REST_UNAVAILABLE") from exc
    if final_url != url:
        raise WitnessValidationError("GATEIO_REDIRECT_REJECTED")
    if len(payload) > MAX_RESPONSE_BYTES:
        raise WitnessValidationError("GATEIO_RESPONSE_TOO_LARGE")
    try:
        rows_payload = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise WitnessValidationError("GATEIO_RESPONSE_JSON_INVALID") from exc
    if not isinstance(rows_payload, list):
        raise WitnessValidationError("GATEIO_RESPONSE_NOT_A_LIST")
    return rows_payload, sha256(payload).hexdigest(), headers.get("Date"), url


def build_witness_report(document: Mapping[str, Any], *, input_sha256: str) -> dict[str, Any]:
    validate_witness_input(document)
    results = []
    for timeframe in ("15m", "1h", "4h", "1m"):
        spec = document["timeframes"][timeframe]
        try:
            rows, response_digest, server_date, request_url = fetch_gateio_candles(
                timeframe, rows=spec["rows"]
            )
            result = verify_timeframe_rows(
                timeframe, spec, rows, response_sha256=response_digest, server_date=server_date
            )
            result["request_url"] = request_url
        except WitnessValidationError as exc:
            result = {
                "timeframe": timeframe,
                "match": False,
                "expected_rows": spec["rows"],
                "verified_rows": 0,
                "error_code": str(exc),
            }
        results.append(result)

    all_match = len(results) == len(TIMEFRAMES) and all(row.get("match") is True for row in results)
    return {
        "schema": REPORT_SCHEMA,
        "status": "PASS" if all_match else "FAIL",
        "source": "gateio_public_spot_rest",
        "symbol": document["symbol"],
        "decision_at_capture": document.get("decision"),
        "captured_at": document["captured_at"],
        "witnessed_at": datetime.now(timezone.utc).isoformat(),
        "mother_snapshot_sha256": document["mother_snapshot_sha256"],
        "mother_audit_sha256": document["mother_audit_sha256"],
        "input_sha256": input_sha256,
        "workflow_commit_sha": os.environ.get("GITHUB_SHA"),
        "workflow_run_id": os.environ.get("GITHUB_RUN_ID"),
        "timeframes": results,
        "scope_limitations": [
            "Verifies the pinned 240 closed OHLCV/quote-volume rows per timeframe against an independent Gate.io Public Spot REST retrieval.",
            "The Mother batch hashes are preserved as snapshot references; their local observation metadata is not reconstructed by the external verifier.",
            "This is a source-data parity witness, not a proof of strategy profitability, runtime code integrity, Paper approval, or live execution authority.",
        ],
    }
