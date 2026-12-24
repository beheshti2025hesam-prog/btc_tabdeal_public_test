from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from forward.gateio_cost_evidence_collector_v1 import _append_event
from forward.gateio_regime_cost_context_batch_v1 import build_regime_cost_context


def _source_event(*, with_snapshot: bool = True):
    observed = datetime(2026, 12, 23, 9, 15, tzinfo=timezone.utc)
    event = {
        "schema": "hes_gateio_cost_observation_v1",
        "event_type": "PUBLIC_ORDER_BOOK_OBSERVATION",
        "capture_mode": "SCHEDULED_60S",
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "authenticated": False,
        "execution_enabled": False,
        "orders_placed": False,
        "slot_id": "test-slot-snapshot" if with_snapshot else "test-slot-no-snapshot",
        "raw_response_sha256": "d" * 64,
        "metrics": {
            "exchange_current_utc": "2026-12-23T09:16:00+00:00",
            "exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE",
            "spread_bps": "0.2",
            "best_bid": "100",
            "best_ask": "100.2",
            "mid": "100.1",
        },
    }
    if with_snapshot:
        event["regime_snapshot"] = {
            "venue": "gateio",
            "product": "spot",
            "symbol": "BTC_USDT",
            "timeframe": "15m",
            "closed": True,
            "regime": "UPTREND",
            "observed_at_utc": observed.isoformat(),
            "report_updated_at_utc": "2026-12-23T09:15:30+00:00",
            "evidence_sha256": "e" * 64,
        }
    return event


def test_batch_appends_report_only_attributions_and_is_idempotent(tmp_path):
    journal = tmp_path / "scheduled_journal.jsonl"
    _append_event(journal, _source_event(with_snapshot=True))
    _append_event(journal, _source_event(with_snapshot=False))

    first = build_regime_cost_context(tmp_path)
    second = build_regime_cost_context(tmp_path)
    rows = [json.loads(line) for line in (tmp_path / "regime_attribution_journal.jsonl").read_text().splitlines()]
    summary = json.loads((tmp_path / "regime_cost_context_summary_latest.json").read_text())

    assert first["new_events_appended"] == 1
    assert second["new_events_appended"] == 0
    assert first["attribution_events"] == second["attribution_events"] == 1
    assert rows[0]["attribution"]["regime_label"] == "BULL"
    assert rows[0]["attribution"]["candidate_effect"] == "NONE"
    assert rows[0]["execution_enabled"] is False
    assert rows[0]["orders_placed"] is False
    assert summary["unattributed_cost_events_without_snapshot"] == 1
    assert summary["regime_summaries"]["BULL"]["sample_count"] == 1
    assert summary["net_performance_eligible"] is False


def test_batch_refuses_to_extend_a_broken_attribution_chain(tmp_path):
    journal = tmp_path / "scheduled_journal.jsonl"
    _append_event(journal, _source_event(with_snapshot=True))
    broken = tmp_path / "regime_attribution_journal.jsonl"
    broken.write_text(json.dumps({"event_sha256": "bad", "previous_event_sha256": None}) + "\n")
    with pytest.raises(ValueError, match="ATTRIBUTION_EVENT_HASH_MISMATCH_LINE_1"):
        build_regime_cost_context(tmp_path)
