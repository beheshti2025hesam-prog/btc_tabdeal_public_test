"""No-mock end-to-end exercise of the persisted Gate.io-format Mother path.

The fixture writes canonical, closed-candle JSONL records to disk and a
self-consistent News Monitor snapshot. The test then uses the production
reader, all seven runtime specialists, Mother witness, append-only journal
writer, and replay verifier without replacing any evaluator.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import math
import os

from core.orchestration.mother_decision_replay_v1 import replay_mother_decision_event_v1
from core.paper.strategy_v2_execution_gate import (
    EXPECTED_RECOVERY_CANDIDATE_HEAD, RECOVERY_CANDIDATE_1M_SERVICE,
    RECOVERY_MARKET_DATA_ROOT, RECOVERY_REQUIRED_SERVICES, RECOVERY_SCHEMA,
)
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
    prior_raw = (json.dumps(prior, sort_keys=True, separators=(",", ":")) + "\n").encode()
    prior_path.write_bytes(prior_raw)

    journal_path = tmp_path / "isolated-journal/mother-decisions.jsonl"
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    result = run_once(data_root=tmp_path, journal_path=journal_path)
    assert result["status"] == "RECORDED"
    event = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    evaluation = next(stage for stage in event["gate_evidence"]["stages"] if stage["agent"] == "evaluation")
    assert evaluation["state"] == "OBSERVED"
    journal_input = event["gate_evidence"]["raw_source_artifacts"]["decision_journal_input"]
    assert journal_input["status"] == "PRESENT"
    assert "artifact_ref" not in journal_input
    assert journal_input["projection_artifact_ref"]["kind"] == "decision_journal_projection_zstd"
    assert journal_input["byte_length"] == len(prior_raw)
    assert f"decision_journal_projection_sha256:{journal_input['evaluation_projection_sha256']}" in evaluation["evidence_refs"]

    # Replay must use the immutable captured Evaluation projection, not the mutable source file.
    prior_path.write_bytes(b"changed after Mother captured the projection\n")
    replay = replay_mother_decision_event_v1(
        event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert replay["status"] == "VERIFIED"
    assert replay["evaluation_replay_status"] == "VERIFIED"
    projection_ref = journal_input["projection_artifact_ref"]
    projection_path = tmp_path / "data/forward/source_artifacts" / projection_ref["uri"]
    original_projection = projection_path.read_bytes()
    projection_path.write_bytes(original_projection + b"tampered")
    try:
        assert replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )["status"] == "UNVERIFIABLE"
    finally:
        projection_path.write_bytes(original_projection)



def test_full_mother_replay_reproduces_news_veto_no_trade_without_mocks(tmp_path, monkeypatch):
    observed_at = datetime.now(timezone.utc)
    _write_persisted_market(tmp_path, observed_at)
    # Preserve a present but malformed 1m file as the exact BLOCKED precision input.
    precision_path = tmp_path / "data/forward/global_market_candles_1m_v1.jsonl"
    precision_path.write_bytes(b'{"not":"a canonical candle ledger"}\n')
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
            return raw + b"\n# simulated changed runtime source"
        return raw

    with monkeypatch.context() as patch:
        patch.setattr(raw_capture, "_recovery_read_confined", changed_runtime_code)
        changed_code_replay = replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )
        assert changed_code_replay["status"] == "UNVERIFIABLE"
        assert "RUNTIME_CODE_IDENTITY_MISMATCH" in changed_code_replay["reason_codes"][0]


def _write_verified_recovery_bundle(root: Path, observed_at: datetime) -> dict:
    """Create a self-consistent 24h recovery bundle accepted by the real verifier."""
    def sha(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    def canonical_hash(value) -> str:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
        return sha(raw)

    head = EXPECTED_RECOVERY_CANDIDATE_HEAD
    release = root / "releases" / head
    (release / "scripts").mkdir(parents=True)
    (release / "forward").mkdir()
    release_files = {
        "scripts/soak_gateio_feed_24h_v2.py": b"# fixture soak script\n",
        "forward/global_market_data_reader_v1.py": b"# fixture market reader\n",
        "scripts/run_global_market_data_gateio_service.py": b"# fixture collector entry\n",
        "forward/global_market_data_gateio_v1.py": b"# fixture collector module\n",
    }
    for relative, raw in release_files.items():
        (release / relative).write_bytes(raw)
    manifest = {
        "commit_sha": head,
        "file_count": len(release_files),
        "files": [{"path": name, "sha256": sha(raw)} for name, raw in release_files.items()],
    }
    manifest_raw = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    manifest_sha = sha(manifest_raw)
    (release / "HES_RELEASE_MANIFEST_v1.json").write_bytes(manifest_raw)
    (release / "HES_RELEASE_MANIFEST_v1.sha256").write_text(
        f"{manifest_sha}  HES_RELEASE_MANIFEST_v1.json\n", encoding="ascii"
    )

    market_root = root / RECOVERY_MARKET_DATA_ROOT
    market_forward = market_root / "data/forward"
    market_forward.mkdir(parents=True)
    candidate_rows = []
    candidate_end = int((observed_at - timedelta(seconds=30)).timestamp()) // 60 * 60
    for index in range(240):
        open_time = candidate_end - (239 - index) * 60
        candidate_rows.append({
            "schema": "hes_global_candle_v1", "source": "gateio_public_spot",
            "symbol": "BTC_USDT", "timeframe": "1m",
            "open_time": open_time, "close_time": open_time + 60,
            "open": "100", "high": "101", "low": "99", "close": "100.5",
            "volume": "10", "quote_volume": "1000", "closed": True,
        })
    candidate_path = market_forward / "global_market_candles_1m_v1.jsonl"
    candidate_path.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in candidate_rows),
        encoding="utf-8",
    )

    wrapper = "\n".join([
        "import runpy",
        f"script = {str(release / 'scripts/soak_gateio_feed_24h_v2.py')!r}",
        'ns = runpy.run_path(script)',
        'g = ns["main"].__globals__',
        'g["SERVICES"] = (',
        f"    {'hes-global-market-data-gateio.service'!r},",
        f"    {'hes-global-market-data-gateio-1m.service'!r},",
        f"    {'hes-global-market-data-gateio-1m-integrity.timer'!r},",
        f"    {RECOVERY_CANDIDATE_1M_SERVICE!r},",
        f"    {'hes-global-market-data-gateio-1h.service'!r},",
        f"    {'hes-global-market-data-gateio-4h.service'!r},",
        ")",
        'raise SystemExit(ns["main"]())',
        "",
    ])
    wrapper_path = market_root / "run_candidate_soak.py"
    wrapper_path.write_text(wrapper, encoding="utf-8")
    collector_script = release / "scripts/run_global_market_data_gateio_service.py"
    collector_manifest = {
        "schema": "hes.gateio_1m_candidate_collector_unit.v1",
        "unit_name": RECOVERY_CANDIDATE_1M_SERVICE,
        "captured_at_utc": observed_at.isoformat(),
        "candidate_root": str(market_root),
        "properties": {
            "Id": RECOVERY_CANDIDATE_1M_SERVICE,
            "ActiveState": "active",
            "SubState": "running",
            "User": "sentinelx",
            "Group": "sentinelx",
            "WorkingDirectory": str(release),
            "ExecStart": (
                "{ path=/opt/hes-trade-agent/.venv/bin/python ; argv[]="
                f"/opt/hes-trade-agent/.venv/bin/python -u {collector_script} }}"
            ),
            "Environment": (
                "PYTHONUNBUFFERED=1 HES_GLOBAL_CANDLES_INTERVAL=1m "
                f"HES_GLOBAL_CANDLES_OUTPUT={candidate_path}"
            ),
            "ReadWritePaths": str(market_forward),
            "Restart": "always",
            "RestartUSec": "5s",
        },
    }
    collector_manifest_raw = json.dumps(collector_manifest, sort_keys=True).encode()
    (market_root / "candidate_collector_unit_manifest.json").write_bytes(collector_manifest_raw)

    finished = observed_at - timedelta(seconds=30)
    started = finished - timedelta(seconds=86400)
    run_id = "fixture-full-mother-verified-24h"
    services = sorted(RECOVERY_REQUIRED_SERVICES)
    samples = []
    max_age = 0.0
    for index in range(1441):
        sample_at = started + timedelta(seconds=index * 60)
        stamp = sample_at.timestamp()
        frames = {}
        for timeframe, seconds, bars, close in (
            ("1m", 60, 5000, 100.0), ("15m", 900, 1191, 101.0),
            ("1h", 3600, 983, 102.0), ("4h", 14400, 620, 103.0),
        ):
            last_close = int(stamp // seconds) * seconds
            age = stamp - last_close
            frames[timeframe] = {
                "bars": bars, "last_close_time": last_close,
                "age_seconds": age, "close": close,
            }
            if timeframe == "1m":
                max_age = max(max_age, age)
        samples.append({
            "schema": "hes_gateio_soak_sample_v3",
            "run_id": run_id, "sample": index + 1,
            "observed_at": sample_at.isoformat(),
            "elapsed_seconds": index * 60,
            "code_release_id": head,
            "release_manifest_sha256": manifest_sha,
            "soak_script_sha256": sha(release_files["scripts/soak_gateio_feed_24h_v2.py"]),
            "execution_enabled": False, "orders_placed": False,
            "source": "gateio_public_spot", "symbol": "BTC_USDT",
            "timeframes": frames,
            "services": {name: "active" for name in services},
            "ok": True,
        })

    last_close = int(finished.timestamp() // 60) * 60
    first_open = last_close - 240 * 60
    candle_rows = []
    for index in range(240):
        open_time = first_open + index * 60
        candle_rows.append({
            "schema": "hes_global_candle_v1", "source": "gateio_public_spot",
            "symbol": "BTC_USDT", "timeframe": "1m",
            "open_time": open_time, "close_time": open_time + 60,
            "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
            "volume": 10.0, "quote_volume": 1000.0, "closed": True,
        })
    artifact_dir = root / "data/forward/gateio_1m_recovery_24h"
    artifact_dir.mkdir(parents=True)
    candle_raw = "".join(json.dumps(row, sort_keys=True) + "\n" for row in candle_rows).encode()
    (artifact_dir / "candles_1m.jsonl").write_bytes(candle_raw)
    summary = {
        "schema": "hes_gateio_soak_summary_v3",
        "run_id": run_id, "code_release_id": head,
        "release_manifest_sha256": manifest_sha,
        "soak_script_sha256": sha(release_files["scripts/soak_gateio_feed_24h_v2.py"]),
        "finished_at": finished.isoformat(), "samples": len(samples),
        "duration_seconds": 86400, "timeframes": ["1m", "15m", "1h", "4h"],
        "services": services, "passed": True,
        "execution_enabled": False, "orders_placed": False,
    }
    sample_raw = (
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in samples)
        + json.dumps(summary, sort_keys=True) + "\n"
    ).encode()
    (artifact_dir / "soak.jsonl").write_bytes(sample_raw)
    (artifact_dir / "collector_1m.log").write_text(
        "HES_GLOBAL_MARKET_START\nHES_GLOBAL_MARKET_WS_SUBSCRIBED\n", encoding="utf-8"
    )
    (artifact_dir / "soak_wrapper.py").write_text(wrapper, encoding="utf-8")
    (artifact_dir / "candidate_collector_manifest.json").write_bytes(collector_manifest_raw)

    artifact_paths = {
        "candle_ledger": "data/forward/gateio_1m_recovery_24h/candles_1m.jsonl",
        "sample_ledger": "data/forward/gateio_1m_recovery_24h/soak.jsonl",
        "collector_log": "data/forward/gateio_1m_recovery_24h/collector_1m.log",
        "soak_wrapper": "data/forward/gateio_1m_recovery_24h/soak_wrapper.py",
        "candidate_collector_manifest": "data/forward/gateio_1m_recovery_24h/candidate_collector_manifest.json",
    }
    artifacts = {
        name: {"path": relative, "sha256": sha((root / relative).read_bytes())}
        for name, relative in artifact_paths.items()
    }
    payload = {
        "schema": RECOVERY_SCHEMA, "status": "PASS",
        "candidate_head": head, "run_id": run_id,
        "started_at": started.isoformat(), "finished_at": finished.isoformat(),
        "duration_seconds": 86400, "samples": 1441, "new_closed_candles": 1440,
        "max_observed_candle_age_seconds": max_age,
        "release_manifest_sha256": manifest_sha,
        "soak_script_sha256": sha(release_files["scripts/soak_gateio_feed_24h_v2.py"]),
        "collector_script_sha256": sha(release_files["scripts/run_global_market_data_gateio_service.py"]),
        "collector_module_sha256": sha(release_files["forward/global_market_data_gateio_v1.py"]),
        "candidate_market_data_root": RECOVERY_MARKET_DATA_ROOT,
        "candidate_collector_service": RECOVERY_CANDIDATE_1M_SERVICE,
        "final_stats": {
            "rows": len(candle_rows),
            "last_open_time": candle_rows[-1]["open_time"],
            "last_close_time": candle_rows[-1]["close_time"],
            "age_seconds": finished.timestamp() - candle_rows[-1]["close_time"],
            "gaps": 0, "duplicates": 0, "sha256": sha(candle_raw),
        },
        "artifacts": artifacts,
    }
    payload["evidence_sha256"] = canonical_hash(payload)
    evidence_path = root / "data/forward/gateio_1m_recovery_24h_evidence.json"
    evidence_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    evidence_path.chmod(0o444)
    for item in artifact_dir.iterdir():
        item.chmod(0o444)
    artifact_dir.chmod(0o555)
    for item in release.rglob("*"):
        if item.is_file():
            item.chmod(0o444)
    for item in sorted((item for item in release.rglob("*") if item.is_dir()), reverse=True):
        item.chmod(0o555)
    release.chmod(0o555)
    return payload


def test_full_mother_replay_reconstructs_positive_verified_24h_recovery_bundle(tmp_path, monkeypatch):
    observed_at = datetime.now(timezone.utc)
    _write_persisted_market(tmp_path, observed_at)
    news_path = tmp_path / "news/news_brief_latest.json"
    _write_ready_news_snapshot(news_path, observed_at)
    _write_verified_recovery_bundle(tmp_path, observed_at)
    monkeypatch.setenv("HES_NEWS_MONITOR_SNAPSHOT", str(news_path))

    journal_path = tmp_path / "isolated-journal/mother-decisions.jsonl"
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    result = run_once(data_root=tmp_path, journal_path=journal_path)
    assert result["status"] == "RECORDED"
    journal_bytes_before_replay = journal_path.read_bytes()
    event = json.loads(journal_bytes_before_replay.decode("utf-8").splitlines()[0])
    recovery = event["gate_evidence"]["recovery_evidence"]
    assert recovery["status"] == "VERIFIED"
    assert recovery["run_id"] == "fixture-full-mother-verified-24h"
    raw_sources = event["gate_evidence"]["raw_source_artifacts"]
    assert raw_sources["recovery_source"]["status"] == "VERIFIED"
    assert raw_sources["recovery_source"]["dependency_closure"]["schema"] == "hes_mother_recovery_dependency_closure_v1"

    replay = replay_mother_decision_event_v1(
        event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert replay["status"] == "VERIFIED", replay
    assert replay["full_mother_replay_status"] == "VERIFIED"
    assert replay["recovery_evidence_status"] == "VERIFIED"
    assert replay["recovery_dependency_closure_status"] == "VERIFIED"
    assert replay["recomputed_stage_agents"] == [
        "data_quality", "market_structure", "signal", "confirmation",
        "risk", "decision", "evaluation",
    ]
    assert replay["execution_enabled"] is False
    assert replay["orders_placed"] is False

    # A second positive replay must reconstruct the same complete recovery and
    # Mother audit projections, not merely pass the source hash check again.
    replay_again = replay_mother_decision_event_v1(
        event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert replay_again["status"] == "VERIFIED"
    assert replay_again["recovery_evidence_status"] == "VERIFIED"
    assert replay_again["recovery_dependency_closure_status"] == "VERIFIED"
    assert replay_again["recomputed_trace_id"] == replay["recomputed_trace_id"]
    assert replay_again["recomputed_audit_sha256"] == replay["recomputed_audit_sha256"]

    # The six market-dependent specialists must bind the same restored candle
    # batch identity; Evaluation is journal-projection-only by design.
    stage_rows = {row["agent"]: row for row in event["gate_evidence"]["stages"]}
    market_agents = (
        "data_quality", "market_structure", "signal",
        "confirmation", "risk", "decision",
    )
    market_batch_refs = {
        agent: tuple(sorted(
            ref for ref in stage_rows[agent]["evidence_refs"]
            if isinstance(ref, str) and ref.startswith("market_batch:")
        ))
        for agent in market_agents
    }
    assert all(market_batch_refs.values())
    assert len(set(market_batch_refs.values())) == 1
    # Two replays are read-only: no extra Journal row and no byte mutation.
    assert journal_path.read_bytes() == journal_bytes_before_replay

    # Tampering with or removing a recovery dependency must fail the full
    # Mother replay closed. Restore the exact bytes before the next case.
    closure = raw_sources["recovery_source"]["dependency_closure"]
    sample_ref = closure["recovery_artifacts"]["sample_ledger"]["artifact_ref"]
    sample_artifact = tmp_path / "data/forward/source_artifacts" / sample_ref["uri"]
    original_sample_bytes = sample_artifact.read_bytes()
    sample_artifact.write_bytes(b"tampered recovery sample ledger")
    try:
        assert replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )["status"] == "UNVERIFIABLE"
    finally:
        sample_artifact.write_bytes(original_sample_bytes)

    manifest_ref = closure["release_files"]["HES_RELEASE_MANIFEST_v1.json"]["artifact_ref"]
    manifest_artifact = tmp_path / "data/forward/source_artifacts" / manifest_ref["uri"]
    original_manifest_bytes = manifest_artifact.read_bytes()
    manifest_artifact.unlink()
    try:
        assert replay_mother_decision_event_v1(
            event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
        )["status"] == "UNVERIFIABLE"
    finally:
        manifest_artifact.write_bytes(original_manifest_bytes)

    # A self-consistently rehashed but forged event ID must still fail: the
    # replay must recompute the deterministic idempotency identity from the
    # original inputs and seven specialist projections.
    forged_event = deepcopy(event)
    forged_event["event_id"] = event["event_id"] + "-forged"
    unsigned_event = dict(forged_event)
    unsigned_event.pop("event_sha256", None)
    forged_event["event_sha256"] = hashlib.sha256(json.dumps(
        unsigned_event, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")).hexdigest()
    forged_replay = replay_mother_decision_event_v1(
        forged_event, source_artifact_root=tmp_path / "data/forward/source_artifacts"
    )
    assert forged_replay["status"] == "UNVERIFIABLE"
    assert "JOURNAL_PROJECTION_MISMATCH:event_id" in forged_replay["reason_codes"][0]
