from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from forward.gateio_cost_evidence_collector_v1 import (
    CostEvidenceError,
    _append_event,
    _canonical_bytes,
    _attach_regime_source,
    _sha256,
    _write_manifest,
    audit_journal,
    parse_order_book,
    write_audit_snapshot,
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
        "capture_mode": "SCHEDULED_60S",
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
        "capture_mode": "SCHEDULED_60S",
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


def test_coverage_audit_uses_scheduled_slots_not_successful_rows(tmp_path):
    start_epoch = 1800000000
    manifest = {
        "schema": "hes_gateio_cost_evidence_manifest_v1",
        "start_epoch": start_epoch,
        "end_epoch": start_epoch + 120,
        "collection_state": "RUN_COMPLETED",
    }
    (tmp_path / "scheduled_run_manifest.json").write_text(json.dumps(manifest))
    journal = tmp_path / "scheduled_journal.jsonl"
    for product in ("spot", "perpetual_futures"):
        slot_id = _sha256(f"{product}|BTC_USDT|{start_epoch}".encode())
        _append_event(journal, {
            "schema": "hes_gateio_cost_observation_v1",
            "capture_mode": "SCHEDULED_60S",
            "slot_id": slot_id,
            "scheduled_slot_utc": datetime.fromtimestamp(
                start_epoch, timezone.utc
            ).isoformat(),
            "venue": "gateio",
            "product": product,
            "symbol": "BTC_USDT",
            "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
            "metrics": {"exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE"},
            "execution_enabled": False,
            "orders_placed": False,
        })

    result = audit_journal(tmp_path)
    assert result["status"] == "PASS"
    assert result["coverage_status"] == "INSUFFICIENT"
    assert result["coverage"]["spot"]["expected_slots"] == 2
    assert result["coverage"]["spot"]["recorded_slots"] == 1
    assert result["coverage"]["spot"]["missing_slots"] == 1
    assert result["coverage"]["_overall"]["valid_observation_coverage_fraction"] == 0.5


def test_scheduled_manifest_is_separate_from_evidence_manifest(tmp_path):
    evidence_manifest = {"schema": "hes_gateio_cost_evidence_manifest_v1", "scope": ["gateio", "spot", "BTC_USDT"]}
    (tmp_path / "manifest.json").write_text(json.dumps(evidence_manifest))
    run_manifest = {
        "schema": "hes_gateio_cost_evidence_manifest_v1",
        "start_epoch": 1800000000,
        "end_epoch": 1800000060,
        "cadence_seconds": 60,
        "scheduled_slots_per_product": 1,
        "collection_state": "RUNNING",
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write_manifest(tmp_path, run_manifest)
    (tmp_path / "scheduled_journal.jsonl").write_text("")
    assert json.loads((tmp_path / "manifest.json").read_text()) == evidence_manifest
    assert json.loads((tmp_path / "scheduled_run_manifest.json").read_text()) == run_manifest
    audit = audit_journal(tmp_path)
    assert audit["status"] == "PASS"
    assert audit["coverage_status"] == "IN_PROGRESS"
    assert audit["coverage"]["_overall"]["expected_slots"] == 2
    assert audit["coverage"]["_overall"]["recorded_slots"] == 0


def test_manual_smoke_does_not_count_toward_scheduled_coverage(tmp_path):
    start_epoch = 1800000000
    manifest = {
        "schema": "hes_gateio_cost_evidence_manifest_v1",
        "start_epoch": start_epoch,
        "end_epoch": start_epoch + 60,
        "cadence_seconds": 60,
        "scheduled_slots_per_product": 1,
        "collection_state": "RUNNING",
    }
    (tmp_path / "scheduled_run_manifest.json").write_text(json.dumps(manifest))
    _append_event(tmp_path / "scheduled_journal.jsonl", {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "MANUAL_SMOKE",
        "slot_id": None,
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "metrics": {"exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE"},
        "execution_enabled": False,
        "orders_placed": False,
    })
    result = audit_journal(tmp_path)
    assert result["status"] == "PASS"
    assert result["coverage_status"] == "IN_PROGRESS"
    assert result["coverage"]["spot"]["valid_timestamped_observations"] == 0
    assert result["coverage"]["spot"]["recorded_slots"] == 0
    assert result["coverage"]["spot"]["valid_observation_coverage_fraction"] == 0.0


def _valid_regime_report(updated_at: str, closed_epoch: int) -> dict:
    return {
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "updated_at": updated_at,
        "closed_15m_candle_time": closed_epoch,
        "execution_enabled": False,
        "orders_placed": False,
        "strategy_source_sha256": "a" * 64,
        "run_manifest_sha256": "b" * 64,
        "market_data_provenance": {
            "timeframes": {
                "15m": {
                    "last_closed_candle_time": closed_epoch,
                    "input_batch_sha256": "c" * 64,
                }
            }
        },
        "latest_gate_evidence": {
            "execution_enabled": False,
            "orders_placed": False,
            "strategy_family_route": {"regime": "RANGE"},
        },
    }


def _valid_cost_event():
    return {
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "raw_response_sha256": "d" * 64,
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "authenticated": False,
        "execution_enabled": False,
        "orders_placed": False,
        "metrics": {
            "exchange_current_utc": "2026-12-23T09:05:00+00:00",
            "exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE",
            "spread_bps": "0.2",
        },
    }


def test_capture_prior_closed_regime_report_with_hash_and_provenance(tmp_path):
    report_path = tmp_path / "strategy_report.json"
    closed_epoch = int(datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc).timestamp())
    report_path.write_text(json.dumps(_valid_regime_report(
        "2026-12-23T09:01:00+00:00", closed_epoch
    )))
    event = _attach_regime_source(
        _valid_cost_event(), root=tmp_path, report_path=report_path
    )
    assert event["regime_source_status"] == "PRIOR_CLOSED_15M_REPORT_CAPTURED"
    assert event["regime_snapshot"]["regime"] == "RANGE"
    assert event["regime_snapshot"]["timeframe"] == "15m"
    assert event["regime_snapshot"]["closed"] is True
    assert event["regime_snapshot"]["observed_at_utc"] == "2026-12-23T09:00:00+00:00"
    assert event["regime_snapshot"]["report_updated_at_utc"] == "2026-12-23T09:01:00+00:00"
    assert event["regime_snapshot"]["evidence_sha256"] == event["regime_source_report_sha256"]
    archived = tmp_path / event["regime_source_report_path"]
    assert hashlib.sha256(archived.read_bytes()).hexdigest() == event["regime_source_report_sha256"]


def test_capture_rejects_regime_report_generated_after_cost_observation(tmp_path):
    report_path = tmp_path / "strategy_report.json"
    closed_epoch = int(datetime(2026, 12, 23, 8, 45, tzinfo=timezone.utc).timestamp())
    report_path.write_text(json.dumps(_valid_regime_report(
        "2026-12-23T09:06:00+00:00", closed_epoch
    )))
    event = _attach_regime_source(
        _valid_cost_event(), root=tmp_path, report_path=report_path
    )
    assert event["regime_source_status"] == "LOOKAHEAD_REPORT_NOT_ALLOWED"
    assert "regime_snapshot" not in event


def test_capture_rejects_stale_regime_report_and_futures_scope(tmp_path):
    report_path = tmp_path / "strategy_report.json"
    closed_epoch = int(datetime(2026, 12, 23, 8, 30, tzinfo=timezone.utc).timestamp())
    report_path.write_text(json.dumps(_valid_regime_report(
        "2026-12-23T09:04:00+00:00", closed_epoch
    )))
    stale = _attach_regime_source(
        _valid_cost_event(), root=tmp_path, report_path=report_path
    )
    futures = _valid_cost_event()
    futures["product"] = "perpetual_futures"
    mismatch = _attach_regime_source(futures, root=tmp_path, report_path=report_path)
    assert stale["regime_source_status"] == "REGIME_SNAPSHOT_TOO_OLD"
    assert mismatch["regime_source_status"] == "ANALYSIS_SCOPE_MISMATCH"


def test_audit_verifies_archived_regime_report_hash(tmp_path):
    report_dir = tmp_path / "raw" / "regime_source"
    report_dir.mkdir(parents=True)
    report = b'{"regime":"RANGE"}'
    report_file = report_dir / "report.json"
    report_file.write_bytes(report)
    event = {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "MANUAL_SMOKE",
        "slot_id": None,
        "product": "spot",
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "regime_source_report_path": "raw/regime_source/report.json",
        "regime_source_report_sha256": _sha256(report),
        "execution_enabled": False,
        "orders_placed": False,
    }
    _append_event(tmp_path / "scheduled_journal.jsonl", event)
    assert audit_journal(tmp_path)["status"] == "PASS"
    report_file.write_bytes(b'{"regime":"BULL"}')
    audit = audit_journal(tmp_path)
    assert audit["status"] == "FAIL"
    assert "LINE_1_REGIME_REPORT_HASH_MISMATCH" in audit["errors"]


def test_append_event_reads_full_previous_line_larger_than_4096_bytes(tmp_path):
    journal = tmp_path / "scheduled_journal.jsonl"
    first = _append_event(journal, {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "MANUAL_SMOKE",
        "slot_id": None,
        "product": "spot",
        "execution_enabled": False,
        "orders_placed": False,
        "large_payload": "x" * 9000,
    })
    second = _append_event(journal, {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "MANUAL_SMOKE",
        "slot_id": None,
        "product": "spot",
        "execution_enabled": False,
        "orders_placed": False,
    })
    assert second["previous_event_sha256"] == first["event_sha256"]
    assert audit_journal(tmp_path)["status"] == "PASS"


def test_audit_snapshot_atomically_refreshes_evidence_manifest_counters(tmp_path):
    start_epoch = 1800000000
    evidence_manifest = {
        "schema": "hes_gateio_cost_evidence_manifest_v1",
        "scheduled_valid_observations_per_product": {"spot": 0, "perpetual_futures": 0},
    }
    run_manifest = {
        "schema": "hes_gateio_cost_evidence_manifest_v1",
        "run_id": "audit-snapshot-test",
        "start_epoch": start_epoch,
        "end_epoch": start_epoch + 60,
        "cadence_seconds": 60,
        "scheduled_slots_per_product": 1,
        "collection_state": "RUNNING",
        "execution_enabled": False,
        "orders_placed": False,
    }
    (tmp_path / "manifest.json").write_text(json.dumps(evidence_manifest))
    (tmp_path / "scheduled_run_manifest.json").write_text(json.dumps(run_manifest))
    journal = tmp_path / "scheduled_journal.jsonl"
    _append_event(journal, {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "SCHEDULED_60S",
        "slot_id": _sha256(f"spot|BTC_USDT|{start_epoch}".encode()),
        "scheduled_slot_utc": datetime.fromtimestamp(start_epoch, timezone.utc).isoformat(),
        "product": "spot",
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "metrics": {"exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE"},
        "execution_enabled": False,
        "orders_placed": False,
    })
    _append_event(journal, {
        "schema": "hes_gateio_cost_observation_v1",
        "capture_mode": "SCHEDULED_60S",
        "slot_id": _sha256(f"perpetual_futures|BTC_USDT|{start_epoch}".encode()),
        "scheduled_slot_utc": datetime.fromtimestamp(start_epoch, timezone.utc).isoformat(),
        "product": "perpetual_futures",
        "observation_status": "MISSED_PROCESS_GAP_NOT_BACKFILLED",
        "execution_enabled": False,
        "orders_placed": False,
    })

    audit = audit_journal(tmp_path)
    snapshot = write_audit_snapshot(tmp_path, audit)
    saved_snapshot = json.loads((tmp_path / "scheduled_audit_latest.json").read_text())
    saved_manifest = json.loads((tmp_path / "manifest.json").read_text())

    assert audit["status"] == "PASS"
    assert snapshot["scheduled_journal_sha256"] == _sha256(journal.read_bytes())
    assert saved_snapshot["snapshot_sha256"] == _sha256(_canonical_bytes({
        key: value for key, value in saved_snapshot.items() if key != "snapshot_sha256"
    }))
    assert saved_manifest["scheduled_slots_recorded_per_product"] == {
        "spot": 1, "perpetual_futures": 1
    }
    assert saved_manifest["scheduled_valid_observations_per_product"] == {
        "spot": 1, "perpetual_futures": 0
    }
    assert saved_manifest["scheduled_missed_slots_per_product"] == {
        "spot": 0, "perpetual_futures": 1
    }
    assert saved_manifest["latest_scheduled_audit"]["sha256"] == saved_snapshot["snapshot_sha256"]
    assert (tmp_path / "scheduled_audit_latest.json").stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "evidence_manifest.lock").stat().st_mode & 0o777 == 0o600
