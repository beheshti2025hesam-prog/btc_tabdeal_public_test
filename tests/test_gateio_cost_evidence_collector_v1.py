from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from forward.gateio_cost_evidence_collector_v1 import (
    CostEvidenceError,
    _append_event,
    _sha256,
    audit_journal,
    parse_order_book,
)


def test_spot_book_parses_and_reports_snapshot_only_sweeps():
    received = datetime.fromtimestamp(1798016890.060, timezone.utc)
    payload = {
        "id": 123,
        "current": 1798016890060,
        "update": 1798016890058,
        "asks": [["101", "5"], ["102", "5"]],
        "bids": [["100", "5"], ["99", "5"]],
    }
    result = parse_order_book(
        json.dumps(payload), product="spot", received_at=received
    )
    assert result["best_bid"] == "100"
    assert result["best_ask"] == "101"
    assert result["exchange_timestamp_unit"] == "milliseconds"
    assert result["exchange_timestamp_status"] == "WITHIN_CLOCK_TOLERANCE"
    assert result["sweeps_quote_usdt"]["100"]["buy"]["status"] == (
        "ESTIMATED_SNAPSHOT_ONLY_NOT_REALIZED_SLIPPAGE"
    )
    assert result["book_id_opaque"] == 123


def test_futures_book_uses_seconds_and_never_assumes_contracts_are_btc():
    received = datetime.fromtimestamp(1798016893.281, timezone.utc)
    payload = {
        "id": 456,
        "current": 1798016893.281,
        "update": 1798016893.278,
        "asks": [{"p": "101", "s": "100"}],
        "bids": [{"p": "100", "s": "100"}],
    }
    result = parse_order_book(
        json.dumps(payload), product="perpetual_futures", received_at=received
    )
    assert result["exchange_timestamp_unit"] == "seconds"
    assert result["exchange_current_utc"] == received.isoformat()
    assert result["depth_sweep_status"] == (
        "NOT_COMPUTED_CONTRACT_MULTIPLIER_REVIEW_REQUIRED"
    )
    assert "sweeps_quote_usdt" not in result


def test_product_specific_parser_rejects_spot_shape_for_futures():
    received = datetime.now(timezone.utc)
    payload = {
        "current": received.timestamp(),
        "update": received.timestamp(),
        "asks": [["101", "1"]],
        "bids": [["100", "1"]],
    }
    with pytest.raises(CostEvidenceError, match="SHAPE_INVALID"):
        parse_order_book(
            json.dumps(payload),
            product="perpetual_futures",
            received_at=received,
        )


def test_crossed_book_is_rejected():
    received = datetime.now(timezone.utc)
    payload = {
        "current": int(received.timestamp() * 1000),
        "update": int(received.timestamp() * 1000),
        "asks": [["100", "1"]],
        "bids": [["100", "1"]],
    }
    with pytest.raises(CostEvidenceError, match="CROSSED_OR_LOCKED"):
        parse_order_book(
            json.dumps(payload), product="spot", received_at=received
        )


def test_invalid_timestamp_is_rejected():
    received = datetime.now(timezone.utc)
    payload = {
        "current": "not-a-time",
        "update": 1,
        "asks": [["101", "1"]],
        "bids": [["100", "1"]],
    }
    with pytest.raises(CostEvidenceError, match="TIMESTAMP_INVALID"):
        parse_order_book(
            json.dumps(payload), product="spot", received_at=received
        )


def test_append_only_journal_hash_chain_and_raw_hash_audit(tmp_path):
    root = tmp_path
    raw_dir = root / "raw" / "spot"
    raw_dir.mkdir(parents=True)
    raw = b'{"fixture":"immutable"}'
    raw_path = raw_dir / "fixture.json"
    raw_path.write_bytes(raw)
    journal = root / "scheduled_journal.jsonl"

    first = {
        "schema": "hes_gateio_cost_observation_v1",
        "slot_id": "slot-1",
        "raw_response_path": "raw/spot/fixture.json",
        "raw_response_sha256": _sha256(raw),
        "execution_enabled": False,
        "orders_placed": False,
        "product": "spot",
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "metrics": {"exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE"},
    }
    second = {
        "schema": "hes_gateio_cost_observation_v1",
        "slot_id": "slot-2",
        "observation_status": "MISSED_PROCESS_GAP_NOT_BACKFILLED",
        "execution_enabled": False,
        "orders_placed": False,
        "product": "spot",
    }
    saved_first = _append_event(journal, first)
    saved_second = _append_event(journal, second)

    assert saved_first["previous_event_sha256"] is None
    assert saved_second["previous_event_sha256"] == saved_first["event_sha256"]
    assert audit_journal(root)["status"] == "PASS"

    raw_path.write_bytes(b'{"fixture":"tampered"}')
    audit = audit_journal(root)
    assert audit["status"] == "FAIL"
    assert "LINE_1_RAW_HASH_MISMATCH" in audit["errors"]
