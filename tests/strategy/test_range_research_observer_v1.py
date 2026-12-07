from __future__ import annotations

from datetime import datetime, timezone, timedelta
import json

from forward.range_research_observer_v1 import (
    OBSERVATION_SCHEMA,
    REPORT_SCHEMA,
    build_range_input_window_provenance,
    build_range_observation_id,
    read_range_research_observation,
    validate_range_shadow_report,
)


def _input_provenance(close_time=1_796_472_900):
    timeframes = {}
    for timeframe, seconds in (("15m", 900), ("1h", 3600), ("4h", 14400)):
        timeframes[timeframe] = [{
            "open_time": close_time - seconds * (240 - i),
            "open": 100.0 + i / 100,
            "high": 102.0 + i / 100,
            "low": 98.0 + i / 100,
            "close": 101.0 + i / 100,
            "volume": 10.0,
            "quote_volume": 1000.0,
            "closed": True,
        } for i in range(240)]
    return build_range_input_window_provenance(timeframes)


def _report(now=None, close_time=1_796_472_900):
    now = now or datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    observed_at = datetime.fromtimestamp(close_time, timezone.utc).isoformat()
    provenance = _input_provenance(close_time)
    hashes = provenance["input_window_sha256"]
    observation = {
        "schema": OBSERVATION_SCHEMA,
        "observation_id": build_range_observation_id(
            policy_version="2.0.0-research",
            observed_at=observed_at,
            input_window_sha256=hashes,
        ),
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_id": "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        "policy_version": "2.0.0-research",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "observed_at": observed_at,
        "last_closed_15m_open_time": close_time - 900,
        "last_closed_15m_close_time": close_time,
        "input_window_sha256": hashes,
        "input_window_candles": provenance["input_window_candles"],
        "state": "NO_CANDIDATE",
        "direction": "NONE",
        "reason_codes": ["TREND_STRENGTH_TOO_HIGH"],
        "feature_snapshot": {"adx_14_15m": 31.2, "range_persistence": 0.74},
        "entry_reference": None,
        "stop_loss": None,
        "take_profit": None,
        "gross_rr": None,
        "net_rr_estimate": None,
        "cost_model_id": "ZERO_COST_SCREEN",
        "cost_model_verified": False,
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    return {
        "schema": REPORT_SCHEMA,
        "policy_version": "2.0.0-research",
        "updated_at": now.isoformat(),
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "status": "RESEARCH_ONLY_NOT_ACTIVE",
        "execution_enabled": False,
        "orders_placed": False,
        "latest_observation": observation,
    }


def test_range_observation_id_is_stable_for_same_causal_window_and_changes_with_input():
    hashes = {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64}
    first = build_range_observation_id(
        policy_version="2.0.0-research",
        observed_at="2026-12-05T12:00:00+00:00",
        input_window_sha256=hashes,
    )
    repeated = build_range_observation_id(
        policy_version="2.0.0-research",
        observed_at="2026-12-05T12:00:00+00:00",
        input_window_sha256=dict(hashes),
    )
    changed_hashes = {**hashes, "15m": "d" * 64}
    changed = build_range_observation_id(
        policy_version="2.0.0-research",
        observed_at="2026-12-05T12:00:00+00:00",
        input_window_sha256=changed_hashes,
    )
    assert first == repeated
    assert first != changed


def test_valid_range_shadow_report_is_verified_and_keeps_every_authority_off():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    close_time = 1_796_472_900
    result = validate_range_shadow_report(
        _report(now, close_time), expected_close_time=close_time, now=now,
        expected_input_window_provenance=_input_provenance(close_time),
    )
    assert result["observer_status"] == "VERIFIED"
    assert result["state"] == "NO_CANDIDATE"
    assert result["reason_codes"] == ["TREND_STRENGTH_TOO_HIGH"]
    assert result["cost_model_verified"] is False
    assert result["precision_entry_1m"]["direction_authority"] is False
    assert result["candidate_generation_authorized"] is False
    assert result["confirmation_approved"] is False
    assert result["risk_approved"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_report_for_another_15m_window_is_rejected():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    result = validate_range_shadow_report(
        _report(now), expected_close_time=1_796_473_800, now=now,
        expected_input_window_provenance=_input_provenance(1_796_473_800),
    )
    assert result["observer_status"] == "BLOCKED"
    assert result["reason_codes"] == ["RANGE_OBSERVATION_NOT_BOUND_TO_CURRENT_15M_CLOSE"]


def test_stale_report_is_rejected():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    report = _report(now - timedelta(seconds=1801))
    result = validate_range_shadow_report(
        report, expected_close_time=1_796_472_900, now=now,
        expected_input_window_provenance=_input_provenance(1_796_472_900),
    )
    assert result["observer_status"] == "BLOCKED"
    assert result["reason_codes"] == ["RANGE_SHADOW_REPORT_STALE"]


def test_tampered_window_hash_or_observation_id_is_rejected():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    report = _report(now)
    report["latest_observation"]["input_window_sha256"]["15m"] = "d" * 64
    result = validate_range_shadow_report(
        report, expected_close_time=1_796_472_900, now=now,
        expected_input_window_provenance=_input_provenance(1_796_472_900),
    )
    assert result["observer_status"] == "BLOCKED"
    assert result["reason_codes"] == ["RANGE_OBSERVATION_ID_MISMATCH"]


def test_any_authority_flag_on_shadow_observation_is_rejected():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    report = _report(now)
    report["latest_observation"]["candidate_generation_authorized"] = True
    result = validate_range_shadow_report(
        report, expected_close_time=1_796_472_900, now=now,
        expected_input_window_provenance=_input_provenance(1_796_472_900),
    )
    assert result["observer_status"] == "BLOCKED"
    assert result["reason_codes"] == [
        "RANGE_OBSERVATION_AUTHORITY_VIOLATION:candidate_generation_authorized"
    ]


def test_report_reader_uses_existing_forward_data_directory_and_fails_closed(tmp_path):
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    missing = read_range_research_observation(
        data_root=tmp_path, now=now, expected_close_time=1_796_472_900,
        expected_input_window_provenance=_input_provenance(1_796_472_900),
    )
    assert missing["observer_status"] == "BLOCKED"
    assert missing["reason_codes"] == ["RANGE_SHADOW_REPORT_MISSING_OR_SYMLINK"]

    target = tmp_path / "data" / "forward" / "range_strategy_v2_forward_shadow_latest.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(_report(now)), encoding="utf-8")
    loaded = read_range_research_observation(
        data_root=tmp_path, now=now, expected_close_time=1_796_472_900,
        expected_input_window_provenance=_input_provenance(1_796_472_900),
    )
    assert loaded["observer_status"] == "VERIFIED"


def test_self_consistent_but_wrong_market_window_hashes_are_rejected():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    close_time = 1_796_472_900
    report = _report(now, close_time)
    observation = report["latest_observation"]
    fake_hashes = {"15m": "f" * 64, "1h": "e" * 64, "4h": "d" * 64}
    observation["input_window_sha256"] = fake_hashes
    observation["observation_id"] = build_range_observation_id(
        policy_version=observation["policy_version"],
        observed_at=observation["observed_at"],
        input_window_sha256=fake_hashes,
    )
    result = validate_range_shadow_report(
        report,
        expected_close_time=close_time,
        now=now,
        expected_input_window_provenance=_input_provenance(close_time),
    )
    assert result["observer_status"] == "BLOCKED"
    assert result["reason_codes"] == ["RANGE_OBSERVATION_INPUT_WINDOW_SNAPSHOT_MISMATCH"]
