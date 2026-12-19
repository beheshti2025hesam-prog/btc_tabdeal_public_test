from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from forward.forward_journal_v1 import ForwardJournalV1
from forward.global_market_data_reader_v1 import SPECS, canonical_market_batch_sha256
from forward.journal_evidence_contract_v2 import canonical_record_sha256
from forward.mother_journal_v2_adapter import (
    build_mother_v2_records,
    capture_mother_event_v2,
    capture_mother_journal_tail_v2,
    source_manifest,
)


def _observed():
    now = int(datetime.now(timezone.utc).timestamp())
    aligned = now // 900 * 900
    return datetime.fromtimestamp(aligned, timezone.utc)


def _market_rows(timeframe, observed):
    seconds, _ = SPECS[timeframe]
    last_close = int(observed.timestamp()) // seconds * seconds
    rows = []
    for index in range(240):
        close_time = last_close - (239 - index) * seconds
        price = 100.0 + index * 0.01
        rows.append({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": timeframe,
            "open_time": close_time - seconds,
            "close_time": close_time,
            "open": str(price),
            "high": str(price + 1),
            "low": str(price - 1),
            "close": str(price + 0.2),
            "volume": "10",
            "quote_volume": "1000",
            "closed": True,
            "observed_at": observed.isoformat(),
        })
    return rows


def _fixture(tmp_path, *, with_candidate=True):
    observed = _observed()
    data_root = tmp_path / "data-root"
    data_root.mkdir()
    timeframe_meta = {}
    for timeframe in ("15m", "1h", "4h"):
        _, relative = SPECS[timeframe]
        path = data_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = _market_rows(timeframe, observed)
        path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
        timeframe_meta[timeframe] = {
            "input_batch_sha256": canonical_market_batch_sha256(rows, limit=240),
            "candle_count": 240,
            "last_closed_candle_time": rows[-1]["close_time"],
        }

    manifest, manifest_sha = source_manifest()
    families = [
        {
            "family_id": "trend_breakout",
            "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
            "variant_ids": ["trend-breakout-cost-aware", "mtf_confirmed_breakout"],
        },
        {
            "family_id": "indicator_strategy",
            "family_version": "hes-indicator-strategy-family-v1.0.0",
            "variant_ids": ["trend_confirmation", "momentum_breakout"],
        },
        {
            "family_id": "range_mean_reversion",
            "family_version": "hes-range-mean-reversion-v2.0.0-research",
            "variant_ids": ["HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2", "range_v2"],
        },
    ]
    prereg_payload = {
        "data_source": {
            "venue": "gateio", "product": "spot", "symbol": "BTC_USDT",
            "source": "gateio_public_spot",
            "timeframes": ["15m", "1h", "4h"],
            "source_manifest_sha256": manifest_sha,
        },
        "execution_instrument": {
            "venue": "unselected", "product": "research", "symbol": "BTC_USDT",
            "cost_status": "UNVERIFIED", "fee_schedule_sha256": None,
            "slippage_model_sha256": None, "fee_assumption_bps_per_side": None,
            "slippage_assumption_bps_per_side": None,
            "funding_treatment": "UNVERIFIED_NO_EXECUTION_VENUE_SELECTED",
        },
        "families": families,
        "train_window": {
            "start": (observed - timedelta(minutes=1)).isoformat(),
            "end": (observed + timedelta(days=1)).isoformat(),
        },
        "oos_window": {
            "start": (observed + timedelta(days=2)).isoformat(),
            "end": (observed + timedelta(days=32)).isoformat(),
        },
        "purge_gap_seconds": 3600,
        "outcome_horizon_seconds": 86400,
        "entry_exit_semantics": "Mother observation; no fill inferred; closed-candle evidence only",
        "metrics": ["candidate_yield", "net_r_expectancy", "win_rate", "max_drawdown"],
    }
    prereg_recorded = observed - timedelta(minutes=2)
    prereg = {
        "schema": "hes_journal_evidence_contract_v2",
        "contract_version": "2.0.0",
        "event_id": "preregistration-v2:mother-adapter-test",
        "event_type": "PREREGISTRATION",
        "recorded_at": prereg_recorded.isoformat(),
        "preregistration_id": "mother-adapter-test",
        "preregistration": prereg_payload,
        "preregistration_sha256": canonical_record_sha256(prereg_payload),
    }
    v2_path = tmp_path / "journal-v2.jsonl"
    assert ForwardJournalV1(v2_path).append_event(prereg) is True

    selected = None
    if with_candidate:
        selected = {
            "schema": "hes_strategy_family_paper_candidate_v1",
            "event_id": "family-paper-test-001",
            "family_id": "indicator_strategy",
            "family_version": "hes-indicator-strategy-family-v1.0.0",
            "parent_family_id": "trend_breakout",
            "variant_id": "trend-breakout-cost-aware",
            "direction": "SHORT",
            "reference_price": 100.0,
            "stop_loss": 110.0,
            "take_profit": 70.0,
            "rr": 3.0,
            "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
            "confirmation": {"state": "CONFIRMED_SHORT", "reason_codes": []},
            "risk": {"state": "RISK_APPROVED", "reason_codes": []},
            "regime_consensus": {"status": "ALIGNED", "direction": "SHORT"},
            "strategy_family_route": {
                "family_id": "trend_breakout",
                "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
                "paper_candidate_generation_authorized": True,
                "candidate_generation_authorized": False,
                "execution_enabled": False,
                "orders_placed": False,
            },
            "paper_candidate_generation_authorized": True,
            "decision_authority": False,
            "risk_gate_bypass": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
    mother = {
        "schema": "hes_mother_decision_journal_event_v1",
        "event_id": "hes-mother-adapter-test-001",
        "observed_at": observed.isoformat(),
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "decision": "NO_TRADE",
        "direction": "NONE",
        "market_regime": "DOWNTREND",
        "strategy_family_id": "trend_breakout" if selected else None,
        "strategy_family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0" if selected else None,
        "candidate_event_id": selected["event_id"] if selected else None,
        "witness_verified": True,
        "source_hashes": {
            "mother_snapshot_sha256": "a" * 64,
            "mother_audit_sha256": "d" * 64,
            "mother_trace_id": "e" * 64,
        },
        "policy_mutation_enabled": False,
        "execution_enabled": False,
        "orders_placed": False,
        "outcomes_inferred": False,
        "gate_evidence": {
            "snapshot_sha256": "a" * 64,
            "audit_sha256": "d" * 64,
            "trace_id": "e" * 64,
            "market_data_provenance": {
                "source": "gateio_public_spot", "symbol": "BTC_USDT",
                "timeframes": timeframe_meta,
            },
            "news_context": {"status": "READY", "snapshot_sha256": "b" * 64, "brief_sha256": "c" * 64},
            "strategy_proposal": {
                "decision": "NO_TRADE", "direction": "NONE",
                "policy_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
                "quality_score": 0.0, "reason_codes": ["NO_CONFIRMED_20_BAR_BREAKOUT"],
            },
            "consensus": {
                "decision": "NO_TRADE", "direction": "NONE",
                "conflict_class": "NO_CONFIRMED_SETUP", "reason_codes": ["NO_CONFIRMED_20_BAR_BREAKOUT"],
            },
            "stages": [
                {"agent": "confirmation", "state": "UNCONFIRMED", "reason_codes": ["NEWS_REQUIRES_CONFIRMATION"]},
                {"agent": "risk", "state": "REJECTED", "reason_codes": ["CONFIRMATION_NOT_VALID"]},
            ],
            "strategy_family_paper_lane": {
                "status": "CANDIDATE_OBSERVED" if selected else "NO_CANDIDATE",
                "candidate_count": 1 if selected else 0,
                "reason_codes": [] if selected else ["NO_CANDIDATE"],
                "selected_candidate": selected,
                "research_families": {
                    "range_mean_reversion": {
                        "status": "NO_CANDIDATE",
                        "reason_codes": ["RANGE_RESEARCH_NOT_READY"],
                    }
                },
            },
        },
    }
    return data_root, v2_path, prereg, mother, tmp_path / "artifacts"


def test_mother_v2_tail_bridge_skips_pre_preregistration_and_is_idempotent(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    v1_path = tmp_path / "mother-v1.jsonl"
    older = json.loads(json.dumps(mother))
    older["event_id"] = "hes-mother-pre-prereg-test"
    older["observed_at"] = (
        datetime.fromisoformat(prereg["recorded_at"]) - timedelta(seconds=1)
    ).isoformat()
    v1_writer = ForwardJournalV1(v1_path)
    assert v1_writer.append_event(older) is True
    assert v1_writer.append_event(mother) is True
    v1_before = v1_path.read_bytes()

    first = capture_mother_journal_tail_v2(
        v1_path, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    second = capture_mother_journal_tail_v2(
        v1_path, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    rows = [json.loads(line) for line in v2_path.read_text().splitlines()]
    assert first["mother_rows"] == 2
    assert first["skipped_pre_preregistration"] == 1
    assert first["newly_recorded"] == 1
    assert first["rejected"] == []
    assert second["already_recorded"] == 1
    assert second["newly_recorded"] == 0
    assert [row["event_type"] for row in rows] == ["PREREGISTRATION", "CANDIDATE", "NO_TRADE"]
    assert v1_path.read_bytes() == v1_before
    assert first["v1_mutated"] is False


def test_mother_v2_adapter_records_candidate_and_no_trade_separately(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    v1_path = tmp_path / "legacy-v1.jsonl"
    legacy = '{"event_id":"legacy-v1","decision":"NO_TRADE"}\n'
    v1_path.write_text(legacy)

    result = capture_mother_event_v2(
        mother, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    rows = [json.loads(line) for line in v2_path.read_text().splitlines()]
    assert result["status"] == "RECORDED"
    assert result["event_types"] == ["CANDIDATE", "NO_TRADE"]
    assert [row["event_type"] for row in rows] == ["PREREGISTRATION", "CANDIDATE", "NO_TRADE"]
    candidate, no_trade = rows[1:]
    assert candidate["family"]["variant_id"] == "trend-breakout-cost-aware"
    assert candidate["mother_decision"]["decision_class"] == "NO_TRADE"
    assert no_trade["mother_decision"]["decision_class"] == "NO_TRADE"
    family_eval = no_trade["family_evaluations"]
    assert family_eval["strategy_proposal"]["reason_codes"] == ["NO_CONFIRMED_20_BAR_BREAKOUT"]
    assert family_eval["paper_lane"]["research_families"]["range_mean_reversion"]["status"] == "NO_CANDIDATE"
    assert len(family_eval["stage_attribution"]) == 2
    assert family_eval["evidence_snapshot"]["sha256"]
    assert candidate["cost_evidence"]["status"] == "UNVERIFIED"
    assert candidate["cost_evidence"]["venue"] == "unselected"
    assert len(candidate["raw_inputs"]) == 3
    assert {item["artifact_id"].split("-raw-")[-1] for item in candidate["raw_inputs"]} == {"15m", "1h", "4h"}
    assert v1_path.read_text() == legacy
    assert result["v1_mutated"] is False
    assert result["execution_enabled"] is False and result["orders_placed"] is False


def test_mother_v2_adapter_replay_is_idempotent_and_artifacts_are_immutable(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    first = capture_mother_event_v2(
        mother, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    before = v2_path.read_bytes()
    second = capture_mother_event_v2(
        mother, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    assert first["status"] == "RECORDED"
    assert second["status"] == "ALREADY_RECORDED"
    assert v2_path.read_bytes() == before
    assert len(list(artifacts.glob("*.json"))) == 10


def test_mother_v2_adapter_records_directionless_no_trade_without_fake_family(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path, with_candidate=False)
    records = build_mother_v2_records(
        mother, data_root=data_root, artifact_root=artifacts,
        preregistration_event=prereg,
    )
    assert len(records) == 1
    assert records[0]["event_type"] == "NO_TRADE"
    assert "family" not in records[0]


def test_mother_v2_adapter_captures_1m_precision_when_witnessed(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    rows = _market_rows("1m", _observed())
    _, relative = SPECS["1m"]
    path = data_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    digest = canonical_market_batch_sha256(rows, limit=240)
    mother["gate_evidence"]["stages"][0]["evidence_refs"] = [
        f"market_batch:1m:sha256:{digest}"
    ]
    records = build_mother_v2_records(
        mother, data_root=data_root, artifact_root=artifacts,
        preregistration_event=prereg,
    )
    assert len(records[0]["raw_inputs"]) == 4
    assert any(item["artifact_id"].endswith("-raw-1m") for item in records[0]["raw_inputs"])


def test_mother_v2_adapter_rejects_raw_batch_hash_drift_before_journal_append(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    _, relative = SPECS["15m"]
    path = data_root / relative
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[-1]["close"] = "999"
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    with pytest.raises(ValueError, match="RAW_CANDLE_BATCH_HASH_MISMATCH"):
        capture_mother_event_v2(
            mother, data_root=data_root, v2_journal_path=v2_path,
            artifact_root=artifacts, preregistration_id="mother-adapter-test",
        )
    assert len(v2_path.read_text().splitlines()) == 1


def test_mother_v2_adapter_preserves_missing_market_evidence_for_no_trade(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path, with_candidate=False)
    mother["gate_evidence"]["market_data_provenance"] = None
    result = capture_mother_event_v2(
        mother, data_root=data_root, v2_journal_path=v2_path,
        artifact_root=artifacts, preregistration_id="mother-adapter-test",
    )
    rows = [json.loads(line) for line in v2_path.read_text().splitlines()]
    no_trade = rows[-1]
    assert result["status"] == "RECORDED"
    assert no_trade["event_type"] == "NO_TRADE"
    assert len(no_trade["raw_inputs"]) == 1
    artifact_path = Path(no_trade["raw_inputs"][0]["locator"].replace("file://", ""))
    artifact = json.loads(artifact_path.read_text())
    assert artifact["payload"]["status"] == "UNAVAILABLE"
    assert artifact["payload"]["raw_candles_included"] is False


def test_mother_v2_adapter_rejects_unregistered_variant(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    mother["gate_evidence"]["strategy_family_paper_lane"]["selected_candidate"]["variant_id"] = "unregistered-variant"
    with pytest.raises(ValueError, match="FAMILY_VARIANT_NOT_IN_PREREGISTERED_ROSTER"):
        build_mother_v2_records(
            mother, data_root=data_root, artifact_root=artifacts,
            preregistration_event=prereg,
        )


def test_mother_v2_adapter_rejects_unwitnessed_or_unsafe_mother_event(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    mother["witness_verified"] = False
    with pytest.raises(ValueError, match="MOTHER_WITNESS_NOT_VERIFIED"):
        build_mother_v2_records(
            mother, data_root=data_root, artifact_root=artifacts,
            preregistration_event=prereg,
        )
    mother["witness_verified"] = True
    mother["orders_placed"] = True
    with pytest.raises(ValueError, match="MOTHER_SAFETY_BOUNDARY_VIOLATION"):
        build_mother_v2_records(
            mother, data_root=data_root, artifact_root=artifacts,
            preregistration_event=prereg,
        )


def test_mother_v2_adapter_requires_exact_preregistration_before_capture(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path)
    with pytest.raises(ValueError, match="MOTHER_V2_PREREGISTRATION_NOT_PERSISTED"):
        capture_mother_event_v2(
            mother, data_root=data_root, v2_journal_path=tmp_path / "empty-v2.jsonl",
            artifact_root=artifacts, preregistration_id="mother-adapter-test",
        )



def test_mother_v2_no_trade_artifact_preserves_complete_family_arbitration_roster(tmp_path):
    data_root, v2_path, prereg, mother, artifacts = _fixture(tmp_path, with_candidate=False)
    packet_base = {
        "schema": "hes_mother_arbitration_input_v1",
        "contract_version": "hes-mother-arbitration-input-v1.0.0",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "observed_at": mother["observed_at"],
        "input_manifest_sha256": "f" * 64,
        "family_result_count": 2,
        "candidate_result_sha256s": ["a" * 64],
        "no_trade_result_sha256s": ["b" * 64],
        "family_results": [
            {
                "family_id": "trend_breakout", "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
                "engine_id": "strategy_policy_v2", "engine_version": "v2",
                "variant_id": "mtf_confirmed_breakout", "state": "CANDIDATE",
                "direction": "LONG", "first_failure_gate": "NONE",
                "reason_codes": ["SETUP_FOUND"], "result_sha256": "a" * 64,
            },
            {
                "family_id": "range_mean_reversion", "family_version": "hes-range-mean-reversion-v2.0.0-research",
                "engine_id": "range_strategy_engine_v2", "engine_version": "v2",
                "variant_id": "range_v2", "state": "NO_TRADE",
                "direction": "NONE", "first_failure_gate": "SETUP",
                "reason_codes": ["NO_RANGE_SETUP"], "result_sha256": "b" * 64,
            },
        ],
        "mother_decision_authority": False,
        "confirmation_approval": False,
        "risk_approval": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    for family_row in packet_base["family_results"]:
        family_row.pop("result_sha256")
        family_row["result_sha256"] = canonical_record_sha256(family_row)
    packet_base["candidate_result_sha256s"] = [
        row["result_sha256"] for row in packet_base["family_results"]
        if row["state"] == "CANDIDATE"
    ]
    packet_base["no_trade_result_sha256s"] = [
        row["result_sha256"] for row in packet_base["family_results"]
        if row["state"] == "NO_TRADE"
    ]
    consumed_family_hashes = [
        row["result_sha256"] for row in packet_base["family_results"]
    ]
    packet = {
        **packet_base,
        "arbitration_input_sha256": canonical_record_sha256(packet_base),
    }
    arbitration = {
        "schema": "hes_mother_family_arbitration_result_v1",
        "version": "hes-mother-family-arbitration-decision-v1.0.0",
        "arbitration_input": packet,
        "decision": {
            "decision_class": "NO_TRADE",
            "reason_codes": ["NO_FAMILY_CANDIDATE_HAS_MOTHER_PAPER_AUTHORITY"],
            "consumed_family_result_sha256s": consumed_family_hashes,
            "selected_family_result_sha256": None,
        },
        "validation": {"status": "VALID", "reason": None},
        "execution_enabled": False,
        "orders_placed": False,
    }
    arbitration_digest = canonical_record_sha256(arbitration)
    mother["gate_evidence"]["stages"].append({
        "agent": "decision",
        "state": "DECIDED",
        "reason_codes": ["NO_FAMILY_CANDIDATE_HAS_MOTHER_PAPER_AUTHORITY"],
        "evidence_refs": [
            "mother_family_arbitration_result_sha256:" + arbitration_digest,
        ],
        "mother_family_arbitration": arbitration,
    })

    records = build_mother_v2_records(
        mother, data_root=data_root, artifact_root=artifacts,
        preregistration_event=prereg,
    )
    no_trade = next(row for row in records if row["event_type"] == "NO_TRADE")
    family_evaluations = no_trade["family_evaluations"]
    assert family_evaluations["mother_family_arbitration"]["decision"]["decision_class"] == "NO_TRADE"
    assert [row["state"] for row in family_evaluations["family_result_roster"]] == [
        "CANDIDATE", "NO_TRADE",
    ]
    assert family_evaluations["family_result_roster"][0]["engine_id"] == "strategy_policy_v2"
    assert family_evaluations["family_result_roster"][1]["engine_id"] == "range_strategy_engine_v2"
