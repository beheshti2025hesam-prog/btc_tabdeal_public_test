"""No-mock end-to-end exercise of the persisted Gate.io-format Mother path.

The fixture writes canonical, closed-candle JSONL records to disk and a
self-consistent News Monitor snapshot. The test then uses the production
reader, all seven runtime specialists, Mother witness, append-only journal
writer, and replay verifier without replacing any evaluator.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import math

from core.orchestration.mother_decision_replay_v1 import replay_mother_decision_event_v1
from forward.forward_journal_v1 import ForwardJournalV1
from forward.global_market_data_reader_v1 import build_market_data_batch_provenance, load_market_input
from forward.strategy_policy_v2 import POLICY_VERSION
from scripts.ops.mother_decision_journal_writer_v1 import run_once


def _canonical_news_bytes(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _expected_family_input_hash(rows):
    normalized = []
    for row in rows:
        normalized.append({
            "timestamp": int(row["open_time"]),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
            "quote_volume": float(row["quote_volume"]),
            "closed": row["closed"] is True,
        })
    payload = json.dumps(
        normalized, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _write_persisted_market(root: Path, observed_at: datetime) -> None:
    specs = {
        "1m": (60, "global_market_candles_1m_v1.jsonl"),
        "15m": (900, "global_market_candles_v1.jsonl"),
        "1h": (3600, "global_market_candles_1h_v1.jsonl"),
        "4h": (14400, "global_market_candles_4h_v1.jsonl"),
    }
    now_s = int(observed_at.timestamp())
    data_dir = root / "data/forward"
    data_dir.mkdir(parents=True, exist_ok=True)
    for timeframe, (seconds, filename) in specs.items():
        last_close = (now_s // seconds) * seconds
        first_open = last_close - 240 * seconds
        rows = []
        for index in range(240):
            close = 100.0 + 0.04 * index + 0.00008 * index * index + 4.0 * math.sin(index * 0.22)
            open_price = close - 0.04
            rows.append({
                "schema": "hes_global_candle_v1",
                "source": "gateio_public_spot",
                "symbol": "BTC_USDT",
                "timeframe": timeframe,
                "open_time": first_open + index * seconds,
                "close_time": first_open + (index + 1) * seconds,
                "open": str(open_price),
                "high": str(max(open_price, close) + 0.35),
                "low": str(min(open_price, close) - 0.35),
                "close": str(close),
                "volume": str(10 + index % 5),
                "quote_volume": "1000",
                "closed": True,
                "observed_at": observed_at.isoformat(),
            })
        path = data_dir / filename
        path.write_text(
            "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
            encoding="utf-8",
        )


def _write_ready_news_snapshot(
    path: Path, observed_at: datetime, *, veto_flags: list[str] | None = None,
) -> None:
    brief = {
        "schema_version": "hes.news_brief.v1",
        "veto_flags": list(veto_flags or []),
        "findings": [],
        "provenance": {
            "event_cluster_assignments": [],
            "high_impact_event_clusters": [],
        },
    }
    snapshot = {
        "schema_version": "hes.news_monitor_snapshot.v1",
        "monitor": {
            "status": "OK",
            "source_profile_status": "COMPLETE",
            "last_poll_at": observed_at.isoformat(),
        },
        "brief": brief,
        "brief_sha256": hashlib.sha256(_canonical_news_bytes(brief)).hexdigest(),
    }
    snapshot["snapshot_sha256"] = hashlib.sha256(_canonical_news_bytes(snapshot)).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_news_bytes(snapshot))


def test_persisted_market_news_mother_journal_and_replay_complete_without_mocks(
    tmp_path, monkeypatch
):
    observed_at = datetime.now(timezone.utc)
    _write_persisted_market(tmp_path, observed_at)
    news_path = tmp_path / "news/news_brief_latest.json"
    _write_ready_news_snapshot(news_path, observed_at)
    monkeypatch.setenv("HES_NEWS_MONITOR_SNAPSHOT", str(news_path))

    journal_path = tmp_path / "isolated-journal/mother-decisions.jsonl"
    journal_path.parent.mkdir(parents=True, exist_ok=True)

    result = run_once(data_root=tmp_path, journal_path=journal_path)
    assert result["status"] == "RECORDED"
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
    rows = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    event = rows[0]

    evidence = event["gate_evidence"]
    assert evidence["news_context"]["status"] == "READY"
    assert evidence["news_context"]["news_alone_can_authorize_trade"] is False
    stages = {row["agent"]: row for row in evidence["stages"]}
    assert tuple(stages) == (
        "data_quality", "market_structure", "signal", "confirmation",
        "risk", "decision", "evaluation",
    )
    assert stages["data_quality"]["state"] == "PASS"
    assert stages["market_structure"]["state"] in ("PASS", "UNKNOWN")
    assert stages["signal"]["state"] == "PASS"
    assert stages["confirmation"]["state"] in ("CONFIRMED", "UNCONFIRMED")
    assert stages["risk"]["state"] in ("APPROVED", "REJECTED")
    assert stages["decision"]["state"] == "DECIDED"
    assert stages["evaluation"]["state"] in ("OBSERVED", "BLOCKED")

    market_provenance = evidence["market_data_provenance"]
    assert market_provenance["source"] == "gateio_public_spot"
    assert market_provenance["symbol"] == "BTC_USDT"
    assert set(market_provenance["timeframes"]) == {"15m", "1h", "4h"}
    assert all(
        len(item["input_batch_sha256"]) == 64
        for item in market_provenance["timeframes"].values()
    )
    reloaded = load_market_input(root=tmp_path, now=int(datetime.now(timezone.utc).timestamp()))
    assert market_provenance == build_market_data_batch_provenance(reloaded)
    expected_range_inputs = {tf: _expected_family_input_hash(rows) for tf, rows in reloaded["timeframes"].items()}
    lane = evidence["strategy_family_paper_lane"]
    matrix = lane["family_evaluation_matrix"]
    shared_snapshot = matrix["shared_snapshot_sha256"]
    assert isinstance(shared_snapshot, str) and len(shared_snapshot) == 64
    assert matrix["families"]["range_mean_reversion"]["snapshot_sha256"] == shared_snapshot
    assert matrix["families"]["range_mean_reversion"]["input_window_sha256"] == expected_range_inputs
    trend_family = matrix["families"]["trend_breakout"]
    assert trend_family["candidate_count"] == 1
    assert len(trend_family["candidates"]) == 1
    for candidate in trend_family["candidates"]:
        assert candidate["shared_snapshot_sha256"] == shared_snapshot

    assert event["execution_enabled"] is False
    assert event["orders_placed"] is False
    assert event["outcome"] is None
    raw_artifact_root = tmp_path / "data/forward/source_artifacts"
    raw_sources = evidence["raw_source_artifacts"]
    assert raw_sources["schema"] == "hes_mother_raw_source_capture_v1"
    assert set(raw_sources["market_sources"]) == {"15m", "1h", "4h"}
    assert raw_sources["precision_source"]["status"] == "READY"
    assert raw_sources["precision_source"]["input_batch_sha256"] == evidence["precision_entry"]["input_batch_sha256"]
    assert raw_sources["recovery_evidence_context"]["status"] in {"BLOCKED", "VERIFIED"}
    assert raw_sources["decision_journal_input"]["status"] == "MISSING"
    assert all(
        item["sequence_semantics"] == "opaque_uninterpreted"
        for item in raw_sources["market_sources"].values()
    )
    assert event["source_artifacts_sha256"]
    assert replay_mother_decision_event_v1(event)["status"] == "UNVERIFIABLE"
    replay = replay_mother_decision_event_v1(
        event, source_artifact_root=raw_artifact_root
    )
    assert replay["status"] == "VERIFIED", replay
    assert replay["raw_source_status"] == "VERIFIED"
    assert replay["raw_source_artifact_sha256"] == event["source_artifacts_sha256"]
    assert replay["evaluation_replay_status"] == "VERIFIED"
    assert replay["full_mother_replay_status"] == "VERIFIED"
    assert replay["recomputed_stage_agents"] == [
        "data_quality", "market_structure", "signal", "confirmation",
        "risk", "decision", "evaluation",
    ]

    assert replay["recomputed_trace_id"] == event["gate_evidence"]["trace_id"]
    assert replay["recomputed_audit_sha256"] == event["gate_evidence"]["audit_sha256"]
    replay_again = replay_mother_decision_event_v1(
        event, source_artifact_root=raw_artifact_root
    )
    assert replay_again["status"] == "VERIFIED"
    assert replay_again["recomputed_stage_agents"] == replay["recomputed_stage_agents"]
    assert replay_again["recomputed_trace_id"] == replay["recomputed_trace_id"]
    assert replay_again["recomputed_audit_sha256"] == replay["recomputed_audit_sha256"]
    assert replay["event_id"] == event["event_id"]
    assert replay["decision"] == event["decision"]
    assert replay["execution_enabled"] is False
    assert replay["orders_placed"] is False

    tampered = deepcopy(event)
    tampered["gate_evidence"]["news_context"]["status"] = "ALTERED"
    assert replay_mother_decision_event_v1(
        tampered, source_artifact_root=raw_artifact_root
    )["status"] == "UNVERIFIABLE"

    # A missing immutable raw artifact must make the source-aware replay fail closed.
    market_ref = raw_sources["market_sources"]["15m"]["artifact_ref"]
    market_artifact_path = raw_artifact_root / market_ref["uri"]
    original_artifact_bytes = market_artifact_path.read_bytes()
    market_artifact_path.write_bytes(b"tampered raw source")
    try:
        assert replay_mother_decision_event_v1(
            event, source_artifact_root=raw_artifact_root
        )["status"] == "UNVERIFIABLE"
    finally:
        market_artifact_path.write_bytes(original_artifact_bytes)

    # Re-appending the exact same immutable event cannot duplicate the row.
    assert ForwardJournalV1(journal_path).append_event(event) is False
    assert len(journal_path.read_text(encoding="utf-8").splitlines()) == 1


def test_mother_evaluation_replay_reconstructs_existing_journal_projection(tmp_path, monkeypatch):
    observed_at = datetime.now(timezone.utc)
    _write_persisted_market(tmp_path, observed_at)
    news_path = tmp_path / "news/news_brief_latest.json"
    _write_ready_news_snapshot(news_path, observed_at)
    monkeypatch.setenv("HES_NEWS_MONITOR_SNAPSHOT", str(news_path))

    prior_path = tmp_path / "data/forward/trade_journal_v2.jsonl"
    prior_path.parent.mkdir(parents=True, exist_ok=True)
    prior = {
        "event_id": "hes-mother-prior-evaluation-fixture",
        "decision": "NO_TRADE",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "policy_version": POLICY_VERSION,
        "execution_enabled": False,
        "orders_placed": False,
        "outcome": None,
        "closed_at": None,
        "observed_at": observed_at.isoformat(),
        "evidence_source": "gateio_public_spot",
        "reason_codes": ["PRIOR_EVENT_FIXTURE"],
    }
    prior_path.write_text(json.dumps(prior, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")

    journal_path = tmp_path / "isolated-journal/mother-decisions.jsonl"
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    result = run_once(data_root=tmp_path, journal_path=journal_path)
    assert result["status"] == "RECORDED"
    event = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    evaluation = next(stage for stage in event["gate_evidence"]["stages"] if stage["agent"] == "evaluation")
    assert evaluation["state"] == "OBSERVED"

    replay = replay_mother_decision_event_v1(
        event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert replay["status"] == "VERIFIED"
    assert replay["evaluation_replay_status"] == "VERIFIED"
    assert event["gate_evidence"]["raw_source_artifacts"]["decision_journal_input"]["status"] == "PRESENT"



def test_full_mother_replay_reproduces_news_veto_no_trade_without_mocks(tmp_path, monkeypatch):
    observed_at = datetime.now(timezone.utc)
    _write_persisted_market(tmp_path, observed_at)
    # Preserve a present but malformed 1m file as the exact BLOCKED precision input.
    precision_path = tmp_path / "data/forward/global_market_candles_1m_v1.jsonl"
    precision_path.write_bytes(b'{"not":"a canonical candle ledger"}\\n')
    policy_config = tmp_path / "forward/strategy_policy_v2_activation.json"
    policy_config.parent.mkdir(parents=True, exist_ok=True)
    policy_config.write_bytes(b"{}")
    news_path = tmp_path / "news/news_brief_latest.json"
    _write_ready_news_snapshot(
        news_path, observed_at,
        veto_flags=["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
    )
    monkeypatch.setenv("HES_NEWS_MONITOR_SNAPSHOT", str(news_path))

    journal_path = tmp_path / "isolated-journal/mother-decisions.jsonl"
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    result = run_once(data_root=tmp_path, journal_path=journal_path)
    assert result["status"] == "RECORDED"
    event = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    stages = {row["agent"]: row for row in event["gate_evidence"]["stages"]}
    assert stages["confirmation"]["state"] == "UNCONFIRMED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in stages["confirmation"]["reason_codes"]
    assert stages["risk"]["state"] == "REJECTED"
    assert event["decision"] == "NO_TRADE"

    replay = replay_mother_decision_event_v1(
        event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert replay["status"] == "VERIFIED", replay
    assert replay["decision"] == "NO_TRADE"
    assert replay["full_mother_replay_status"] == "VERIFIED"
    assert replay["recomputed_stage_agents"] == [
        "data_quality", "market_structure", "signal", "confirmation",
        "risk", "decision", "evaluation",
    ]
    raw_sources = event["gate_evidence"]["raw_source_artifacts"]
    assert raw_sources["precision_source"]["status"] == "BLOCKED"
    assert raw_sources["precision_source"]["source_file_state"] == "PRESENT"
    assert raw_sources["precision_source"]["raw_source_sha256"]
    config_entry = raw_sources["runtime_inputs"]["policy_config_files"][
        "forward/strategy_policy_v2_activation.json"
    ]
    assert config_entry["status"] == "PRESENT"
    config_ref = config_entry["artifact_ref"]
    config_artifact = tmp_path / "data/forward/source_artifacts" / config_ref["uri"]
    original_config_bytes = config_artifact.read_bytes()
    config_artifact.write_bytes(original_config_bytes + b"tampered")
    try:
        config_replay = replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )
        assert config_replay["status"] == "UNVERIFIABLE"
        assert config_replay["reason_codes"][0].startswith("MOTHER_RAW_SOURCE_")
    finally:
        config_artifact.write_bytes(original_config_bytes)

    import forward.mother_raw_source_capture_v1 as raw_capture
    original_reader = raw_capture._recovery_read_confined

    def changed_runtime_code(root, relative):
        raw = original_reader(root, relative)
        if relative == "core/orchestration/mother_v1.py":
            return raw + b"\\n# simulated changed runtime source"
        return raw

    with monkeypatch.context() as patch:
        patch.setattr(raw_capture, "_recovery_read_confined", changed_runtime_code)
        changed_code_replay = replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )
        assert changed_code_replay["status"] == "UNVERIFIABLE"
        assert "RUNTIME_CODE_IDENTITY_MISMATCH" in changed_code_replay["reason_codes"][0]
