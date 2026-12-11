from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from forward.market_structure_regime_policy_v3_research import assess_structure_regime_v3_research
from forward.market_structure_v1 import StructureEvent, SwingPoint
from forward.range_research_observer_v1 import build_range_input_window_provenance
from forward.range_structure_v3_holdout_collector_v1 import (
    CAPTURE_DELAY_SECONDS,
    CONTRACT_VERSION,
    POLICY_VERSION,
    CollectorError,
    IntegrityConflict,
    append_idempotent,
    build_capture_record,
    build_skip_record,
    due_closes,
    ensure_safe_evidence_path,
    evaluate_structure_windows,
    replay_schedule,
    select_causal_windows,
    validate_arm_bundle,
    verify_daily_archive,
)

UTC = timezone.utc
OBS = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def _rows(tf, count=240, *, end_close=None):
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}[tf]
    end_close = int((end_close or OBS).timestamp())
    rows = []
    for i in range(count):
        open_time = end_close - seconds * (count - i)
        base = 100.0 + ((i % 18) * 0.3)
        o = base
        c = base + (0.2 if i % 2 else -0.15)
        h = max(o, c) + 0.7
        low = min(o, c) - 0.7
        rows.append({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": tf,
            "open_time": open_time,
            "close_time": open_time + seconds,
            "open": o,
            "high": h,
            "low": low,
            "close": c,
            "volume": 2.0,
            "quote_volume": 200.0,
            "closed": True,
        })
    return rows


def _bundle():
    return {tf: _rows(tf) for tf in ("15m", "1h", "4h")}


def _record(**overrides):
    args = {
        "test_id": "TEST-RANGE-STRUCTURE-V3",
        "observed_at": OBS,
        "captured_at": OBS + timedelta(seconds=CAPTURE_DELAY_SECONDS),
        "rows_by_timeframe": _bundle(),
        "implementation_commit": "a" * 40,
    }
    args.update(overrides)
    return build_capture_record(**args)


def test_01_valid_close_produces_capture_and_exact_asof_windows():
    bundle = _bundle()
    bundle["1h"].append({**bundle["1h"][-1], "open_time": int(OBS.timestamp()), "close_time": int(OBS.timestamp()) + 3600})
    bundle["4h"].append({**bundle["4h"][-1], "open_time": int(OBS.timestamp()), "close_time": int(OBS.timestamp()) + 14400})
    record = build_capture_record(
        test_id="T", observed_at=OBS, captured_at=OBS + timedelta(seconds=31),
        rows_by_timeframe=bundle, implementation_commit="b" * 40,
    )
    assert record["schema"] == "hes_range_structure_v3_holdout_capture_v1"
    assert record["timeframes"]["15m"]["used_range"]["last_close_time"] == int(OBS.timestamp())
    assert record["timeframes"]["1h"]["used_range"]["last_close_time"] == int(OBS.timestamp())
    assert record["timeframes"]["4h"]["used_range"]["last_close_time"] == int(OBS.timestamp())
    assert record["execution_enabled"] is False
    assert record["orders_placed"] is False


def test_02_candle_closing_after_observation_is_excluded():
    bundle = _bundle()
    for tf in ("1h", "4h"):
        seconds = {"1h": 3600, "4h": 14400}[tf]
        bundle[tf].append({**bundle[tf][-1], "open_time": int(OBS.timestamp()), "close_time": int(OBS.timestamp()) + seconds})
    windows, future = select_causal_windows(bundle, OBS)
    assert windows["1h"][-1]["close_time"] == int(OBS.timestamp())
    assert windows["4h"][-1]["close_time"] == int(OBS.timestamp())
    assert future["1h"] == 1
    assert future["4h"] == 1


@pytest.mark.parametrize("mutator,reason", [
    (lambda b: b["1h"].__delitem__(slice(0, 21)), "INSUFFICIENT_CLOSED_CANDLES"),
    (lambda b: b["1h"].__delitem__(slice(-2, None)), "CANDLE_FEED_STALE"),
    (lambda b: b["4h"].__setitem__(-1, {**b["4h"][-1], "close_time": b["4h"][-1]["close_time"] - 14400}), "CANDLE_TIMESTAMP_ALIGNMENT_INVALID"),
    (lambda b: b["15m"].__setitem__(-1, {**b["15m"][-1], "high": 1.0}), "CANDLE_OHLCV_INVALID"),
    (lambda b: b["1h"].__setitem__(-1, dict(b["1h"][-2])), "DUPLICATE_CANDLE"),
    (lambda b: b["15m"].__delitem__(100), "CANDLE_INTERVAL_GAP"),
    (lambda b: b["4h"].__setitem__(slice(-2, None), list(reversed(b["4h"][-2:]))), "CANDLE_ORDER_INVALID"),
])
def test_03_bad_source_inputs_fail_closed(mutator, reason):
    bundle = _bundle()
    mutator(bundle)
    with pytest.raises(CollectorError, match=reason):
        select_causal_windows(bundle, OBS)


def test_04_naive_future_and_malformed_structure_evidence_fail_closed():
    swing = SwingPoint("SWING_HIGH", 101, OBS - timedelta(hours=2), 1)
    naive = SwingPoint("SWING_LOW", 99, OBS.replace(tzinfo=None), 2)
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_TIME_INVALID"):
        assess_structure_regime_v3_research([(swing, "LH"), (naive, "HL")], [], observed_at=OBS)
    future = StructureEvent("BOS", "BEARISH", OBS, OBS + timedelta(minutes=1), 99, "FUTURE")
    with pytest.raises(ValueError, match="STRUCTURE_V3_FUTURE_EVENT"):
        assess_structure_regime_v3_research([(swing, "LH"), (swing, "HL")], [future], observed_at=OBS)
    malformed = StructureEvent("SWEEP", "NONE", OBS, OBS - timedelta(minutes=5), 99, "BAD")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research([(swing, "LH"), (swing, "HL")], [malformed], observed_at=OBS)


def test_05_219_rows_fails_and_220_rows_passes():
    bundle = {tf: _rows(tf, 219) for tf in ("15m", "1h", "4h")}
    with pytest.raises(CollectorError, match="INSUFFICIENT_CLOSED_CANDLES"):
        select_causal_windows(bundle, OBS)
    bundle = {tf: _rows(tf, 220) for tf in ("15m", "1h", "4h")}
    windows, _ = select_causal_windows(bundle, OBS)
    assert all(len(windows[tf]) == 220 for tf in windows)


def test_06_identical_snapshot_is_idempotent_without_log_growth(tmp_path):
    path = tmp_path / "captures.jsonl"
    record = _record()
    assert append_idempotent(path, record) == "APPENDED"
    size = path.stat().st_size
    assert append_idempotent(path, record) == "DUPLICATE"
    changed_source = dict(record)
    changed_source["captured_at"] = (OBS + timedelta(minutes=1)).isoformat()
    changed_source["timeframes"] = {tf: dict(value) for tf, value in record["timeframes"].items()}
    changed_source["timeframes"]["15m"].update({
        "raw_file_sha256": "a" * 64,
        "hot_file_sha256": "b" * 64,
        "logical_source_sha256": "c" * 64,
        "logical_source_bytes": 999999,
        "source_logical_row_count": 9999,
        "segment_manifest_sha256": "d" * 64,
        "segment_count": 9,
    })
    changed_source["source_archives"] = {"15m": {"sha256": "e" * 64}}
    assert append_idempotent(path, changed_source) == "DUPLICATE"
    assert path.stat().st_size == size


def test_07_same_event_id_with_changed_payload_is_a_hard_conflict(tmp_path):
    path = tmp_path / "captures.jsonl"
    record = _record()
    append_idempotent(path, record)
    changed = dict(record)
    changed["v3_regime"] = "RANGE"
    with pytest.raises(IntegrityConflict, match="EVIDENCE_EVENT_ID_CONTENT_CONFLICT"):
        append_idempotent(path, changed)


def test_08_interruption_before_append_cannot_leave_partial_jsonl(tmp_path):
    path = tmp_path / "captures.jsonl"
    record = _record()
    def interrupt():
        raise RuntimeError("simulated interruption before append")
    with pytest.raises(RuntimeError):
        append_idempotent(path, record, before_append=interrupt)
    assert not path.exists() or path.read_bytes() == b""


def test_09_restart_resumes_after_last_committed_close_without_backfill(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import last_processed_close
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    record = _record()
    append_idempotent(evidence / "captures.jsonl", record)
    last = last_processed_close(evidence)
    assert last == int(OBS.timestamp())
    due = due_closes(
        start_epoch=int((OBS - timedelta(minutes=30)).timestamp()),
        end_epoch=int((OBS + timedelta(hours=1)).timestamp()),
        last_close=last,
        now_epoch=int((OBS + timedelta(minutes=30, seconds=30)).timestamp()),
    )
    assert due == [int((OBS + timedelta(minutes=15)).timestamp()), int((OBS + timedelta(minutes=30)).timestamp())]


def test_10_tampered_source_commit_contract_or_registration_config_prevents_arming(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import SOURCE_HASH_PATHS, _sha256_file, _sha256, _canonical
    code_root = Path(__file__).resolve().parents[2]
    hashes = {name: _sha256_file(code_root / relative) for name, relative in SOURCE_HASH_PATHS.items()}
    registration = {
        "schema": "hes_range_structure_v3_holdout_registration_v3",
        "status": "REGISTERED",
        "test_id": "T",
        "collector_contract_version": CONTRACT_VERSION,
        "policy_version": POLICY_VERSION,
        "implementation_commit": "c" * 40,
        "registered_at_utc": "2027-01-31T23:00:00Z",
        "start_utc": "2027-02-01T00:00:00Z",
        "end_utc": "2027-03-03T00:00:00Z",
        "source_hashes": hashes,
    }
    armed = {
        "armed": True,
        "test_id": "T",
        "implementation_commit": "c" * 40,
        "registration_sha256": _sha256(_canonical(registration)),
        "source_hashes": hashes,
        "gates": {
            "collector_acceptance_tests_passed": True,
            "exact_head_ci_passed": True,
            "exact_head_full_regression_passed": True,
            "archive_restore_verified": True,
            "independent_protocol_review_passed": True,
            "future_preregistration_frozen": True,
        },
        "evidence_refs": {
            "exact_head_ci": "ci://test",
            "full_regression": "regression://test",
            "archive_restore": "sha256:" + "1" * 64,
            "independent_review": "review://independent",
        },
    }
    validate_arm_bundle(registration, armed, code_root=code_root)
    bad_hashes = dict(hashes)
    bad_hashes["contract"] = "0" * 64
    bad_registration = dict(registration, source_hashes=bad_hashes)
    with pytest.raises(CollectorError, match="REGISTRATION_SOURCE_HASH_MISMATCH"):
        validate_arm_bundle(bad_registration, armed, code_root=code_root)
    bad_armed = dict(armed, implementation_commit="d" * 40)
    with pytest.raises(CollectorError, match="ARMED_MANIFEST_IDENTITY_MISMATCH"):
        validate_arm_bundle(registration, bad_armed, code_root=code_root)
    tampered_config = dict(
        registration,
        start_utc="2027-02-01T00:15:00Z",
        end_utc="2027-03-03T00:15:00Z",
    )
    with pytest.raises(CollectorError, match="ARMED_MANIFEST_IDENTITY_MISMATCH"):
        validate_arm_bundle(tampered_config, armed, code_root=code_root)


def test_11_twenty_four_hour_fixture_replay_has_exact_counts_and_deterministic_hash():
    start = int(datetime(2027, 2, 1, tzinfo=UTC).timestamp())
    end = start + 86400
    all_closes = list(range(start, end, 900))
    missing = {all_closes[3], all_closes[25], all_closes[60], all_closes[95]}
    available = [close for close in all_closes if close not in missing]
    first = replay_schedule(start_epoch=start, end_epoch=end, available_closes=available)
    second = replay_schedule(start_epoch=start, end_epoch=end, available_closes=available)
    assert first == second
    assert first["expected"] == 96
    assert first["captured"] == 92
    assert first["skipped"] == 4


def test_12_collector_write_path_cannot_target_production_data_or_journals(tmp_path):
    root = tmp_path / "hes"
    root.mkdir()
    safe = ensure_safe_evidence_path(root, root / "evidence" / "research" / "holdout")
    assert safe == root / "evidence" / "research" / "holdout"
    with pytest.raises(CollectorError, match="EVIDENCE_PATH_OUTSIDE_RESEARCH_ROOT"):
        ensure_safe_evidence_path(root, root / "data" / "forward" / "trade_journal_v2.jsonl")


def test_13_daily_archive_restore_verifies_manifest_size_and_sha(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import (
        archive_source_streams, finalize_daily_archive,
    )
    evidence = tmp_path / "evidence"
    raw = {tf: (tf + "-row-1\n").encode() for tf in ("15m", "1h", "4h")}
    archive_source_streams(evidence, raw)
    start = int(datetime(2027, 2, 1, tzinfo=UTC).timestamp())
    manifest = finalize_daily_archive(
        evidence_dir=evidence, utc_date="2027-02-01",
        interval_start=start, interval_end=start + 86400,
    )
    daily = evidence / "daily" / "2027-02-01"
    assert manifest["expected_capture_count"] == 96
    assert set(manifest["source_archives"]) == {"15m", "1h", "4h"}
    assert verify_daily_archive(daily)["status"] == "RESTORE_VERIFIED"
    extended = {tf: raw[tf] + (tf + "-row-2\n").encode() for tf in raw}
    archive_source_streams(evidence, extended)
    for tf in raw:
        assert (daily / f"{tf}.jsonl").read_bytes() == raw[tf]
    assert verify_daily_archive(daily)["status"] == "RESTORE_VERIFIED"


def _hash(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_14_source_archive_is_append_only_and_rejects_prefix_rewrite(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import archive_source_streams
    initial = {tf: (tf + "-row-1\n").encode() for tf in ("15m", "1h", "4h")}
    archive_source_streams(tmp_path, initial)
    extended = {tf: initial[tf] + (tf + "-row-2\n").encode() for tf in initial}
    archive_source_streams(tmp_path, extended)
    for tf in initial:
        assert (tmp_path / "raw_sources" / f"{tf}.jsonl").read_bytes() == extended[tf]
    rewritten = dict(extended)
    rewritten["15m"] = b"tampered-prefix\n"
    with pytest.raises(IntegrityConflict, match="SOURCE_ARCHIVE_PREFIX_CONFLICT"):
        archive_source_streams(tmp_path, rewritten)


def test_15_capture_requires_matching_armed_manifest_and_writes_only_evidence(tmp_path, monkeypatch):
    from forward.range_structure_v3_holdout_collector_v1 import (
        SOURCE_HASH_PATHS, _canonical, _sha256, _sha256_file, capture_once,
    )
    root = tmp_path / "root"
    source_dir = root / "data" / "forward"
    source_dir.mkdir(parents=True)
    for tf, relative in (("15m", "global_market_candles_v1.jsonl"),
                         ("1h", "global_market_candles_1h_v1.jsonl"),
                         ("4h", "global_market_candles_4h_v1.jsonl")):
        raw = b"".join((json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
                       for row in _bundle()[tf])
        source_path = source_dir / relative
        source_path.write_bytes(raw)
        source_path.with_name(source_path.name + ".lock").touch()
    code_root = Path(__file__).resolve().parents[2]
    hashes = {name: _sha256_file(code_root / relative) for name, relative in SOURCE_HASH_PATHS.items()}
    registration = {
        "schema": "hes_range_structure_v3_holdout_registration_v3",
        "status": "REGISTERED",
        "test_id": "END-TO-END-TEST",
        "collector_contract_version": CONTRACT_VERSION,
        "policy_version": POLICY_VERSION,
        "implementation_commit": "e" * 40,
        "registered_at_utc": (OBS - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "start_utc": OBS.isoformat().replace("+00:00", "Z"),
        "end_utc": (OBS + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
        "source_hashes": hashes,
    }
    armed = {
        "armed": True,
        "test_id": registration["test_id"],
        "implementation_commit": registration["implementation_commit"],
        "registration_sha256": _sha256(_canonical(registration)),
        "source_hashes": hashes,
        "gates": {
            "collector_acceptance_tests_passed": True,
            "exact_head_ci_passed": True,
            "exact_head_full_regression_passed": True,
            "archive_restore_verified": True,
            "independent_protocol_review_passed": True,
            "future_preregistration_frozen": True,
        },
        "evidence_refs": {
            "exact_head_ci": "ci://test",
            "full_regression": "regression://test",
            "archive_restore": "sha256:" + "2" * 64,
            "independent_review": "review://independent",
        },
    }
    config = root / "config"
    config.mkdir()
    reg_path, arm_path = config / "registration.json", config / "armed.json"
    reg_path.write_text(json.dumps(registration), encoding="utf-8")
    arm_path.write_text(json.dumps(armed), encoding="utf-8")
    evidence = root / "evidence" / "research" / "range_structure_v3_forward_holdout_END-TO-END-TEST"
    import forward.range_structure_v3_holdout_collector_v1 as collector
    original_archive = collector.archive_source_streams
    def fail_archive(*args, **kwargs):
        raise IntegrityConflict("SOURCE_ARCHIVE_PREFIX_CONFLICT")
    monkeypatch.setattr(collector, "archive_source_streams", fail_archive)
    with pytest.raises(IntegrityConflict, match="SOURCE_ARCHIVE_PREFIX_CONFLICT"):
        capture_once(
            root=root, registration_path=reg_path, armed_manifest_path=arm_path,
            evidence_dir=evidence, now=OBS + timedelta(seconds=31),
        )
    assert not (evidence / "captures.jsonl").exists()
    assert not (evidence / "skips.jsonl").exists()
    monkeypatch.setattr(collector, "archive_source_streams", original_archive)
    result = capture_once(
        root=root, registration_path=reg_path, armed_manifest_path=arm_path,
        evidence_dir=evidence, now=OBS + timedelta(seconds=31),
    )
    assert result["status"] == "CAPTURED"
    assert len((evidence / "captures.jsonl").read_text().splitlines()) == 1
    assert (evidence / "raw_sources" / "15m.jsonl").is_file()
    assert not (root / "data" / "forward" / "trade_journal_v2.jsonl").exists()
    assert capture_once(
        root=root, registration_path=reg_path, armed_manifest_path=arm_path,
        evidence_dir=evidence, now=OBS + timedelta(seconds=31),
    )["status"] == "NOT_DUE"
    armed["armed"] = False
    arm_path.write_text(json.dumps(armed), encoding="utf-8")
    blocked = root / "evidence" / "research" / "unarmed"
    with pytest.raises(CollectorError, match="COLLECTOR_NOT_ARMED"):
        capture_once(
            root=root, registration_path=reg_path, armed_manifest_path=arm_path,
            evidence_dir=blocked, now=OBS + timedelta(seconds=31),
        )
    assert not blocked.exists()


def test_16_final_manifest_replays_complete_day_and_is_idempotent(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import finalize_run
    start = int(datetime(2027, 2, 1, tzinfo=UTC).timestamp())
    end = start + 30 * 86400
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    skip_rows = [
        build_skip_record(
            test_id="FINAL-TEST", scheduled_close=close,
            captured_at=datetime.fromtimestamp(close + 30, UTC),
            affected_timeframes=("15m",),
            reason_codes=("FIXTURE_MISSING",),
            source_file_hashes={},
        )
        for close in range(start, end, 900)
    ]
    (evidence / "skips.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in skip_rows),
        encoding="utf-8",
    )
    registration = {
        "test_id": "FINAL-TEST",
        "implementation_commit": "f" * 40,
        "start_utc": "2027-02-01T00:00:00Z",
        "end_utc": "2027-03-03T00:00:00Z",
    }
    first = finalize_run(evidence_dir=evidence, registration=registration)
    second = finalize_run(evidence_dir=evidence, registration=registration)
    assert first["expected_capture_count"] == 2880
    assert first["captured_count"] == 0
    assert first["skipped_count"] == 2880
    assert first["unaccounted_count"] == 0
    assert first["manifest_sha256"] == second["manifest_sha256"]
    assert all(first["per_timeframe_coverage"][tf]["capture_count"] == 0 for tf in ("15m", "1h", "4h"))


def test_17_missing_source_lock_fails_without_creating_a_lock_file(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import load_source_bundle
    source_dir = tmp_path / "data" / "forward"
    source_dir.mkdir(parents=True)
    for relative in ("global_market_candles_v1.jsonl",
                     "global_market_candles_1h_v1.jsonl",
                     "global_market_candles_4h_v1.jsonl"):
        (source_dir / relative).write_text("{}\n", encoding="utf-8")
    first = source_dir / "global_market_candles_v1.jsonl"
    with pytest.raises(CollectorError, match="SOURCE_LOCK_MISSING_OR_INVALID"):
        load_source_bundle(tmp_path)
    assert not first.with_name(first.name + ".lock").exists()


def test_18_gateio_decimal_strings_are_valid_numeric_candles():
    bundle = _bundle()
    for rows in bundle.values():
        for row in rows:
            for key in ("open", "high", "low", "close", "volume", "quote_volume"):
                row[key] = str(row[key])
    record = build_capture_record(
        test_id="GATEIO-STRING-FORMAT",
        observed_at=OBS,
        captured_at=OBS + timedelta(seconds=31),
        rows_by_timeframe=bundle,
        implementation_commit="1" * 40,
    )
    assert record["validation_status"] == "VALID"
    assert record["input_window_candles"] == {"15m": 240, "1h": 240, "4h": 240}


def test_19_same_close_with_different_capture_identity_is_a_conflict(tmp_path):
    path = tmp_path / "captures.jsonl"
    record = _record()
    append_idempotent(path, record)
    changed = dict(record, event_id="different-event-id")
    with pytest.raises(IntegrityConflict, match="SCHEDULED_CLOSE_CAPTURE_CONFLICT"):
        append_idempotent(path, changed)


def test_20_skip_reason_change_for_same_scheduled_close_is_a_conflict(tmp_path):
    path = tmp_path / "skips.jsonl"
    first = build_skip_record(
        test_id="SKIP-TEST", scheduled_close=int(OBS.timestamp()),
        captured_at=OBS + timedelta(seconds=31), affected_timeframes=("15m",),
        reason_codes=("CANDLE_GAP",), source_file_hashes={"15m": {"sha256": "a" * 64}},
    )
    second = build_skip_record(
        test_id="SKIP-TEST", scheduled_close=int(OBS.timestamp()),
        captured_at=OBS + timedelta(seconds=40), affected_timeframes=("15m",),
        reason_codes=("FEED_STALE",), source_file_hashes={"15m": {"sha256": "b" * 64}},
    )
    append_idempotent(path, first)
    with pytest.raises(IntegrityConflict, match="EVIDENCE_EVENT_ID_CONTENT_CONFLICT"):
        append_idempotent(path, second)


def test_21_capture_and_skip_cannot_claim_the_same_scheduled_close(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import ensure_schedule_close_unclaimed
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    skip = build_skip_record(
        test_id="CROSS-LOG", scheduled_close=int(OBS.timestamp()),
        captured_at=OBS + timedelta(seconds=31), affected_timeframes=("15m",),
        reason_codes=("MISSING",), source_file_hashes={},
    )
    append_idempotent(evidence / "skips.jsonl", skip)
    with pytest.raises(IntegrityConflict, match="SCHEDULED_CLOSE_CROSS_LOG_CONFLICT"):
        ensure_schedule_close_unclaimed(evidence, int(OBS.timestamp()), target_log="captures.jsonl")


def test_source_failure_accounts_for_every_overdue_close_without_backfill(tmp_path, monkeypatch):
    import forward.range_structure_v3_holdout_collector_v1 as collector

    start = int(datetime(2027, 2, 1, tzinfo=UTC).timestamp())
    closes = [start, start + 900, start + 1800]
    registration = {
        "test_id": "TEST-MISSED-SOURCE",
        "start_utc": "2027-02-01T00:00:00Z",
        "end_utc": "2027-03-03T00:00:00Z",
    }
    evidence = tmp_path / "evidence" / (
        "range_structure_v3_forward_holdout_" + registration["test_id"]
    )
    records = []

    monkeypatch.setattr(collector, "ensure_safe_evidence_path", lambda root, path: Path(path))
    monkeypatch.setattr(collector, "_read_registration", lambda path: registration)
    monkeypatch.setattr(collector, "validate_arm_bundle", lambda *args, **kwargs: None)
    monkeypatch.setattr(collector, "last_processed_close", lambda path: None)
    monkeypatch.setattr(collector, "due_closes", lambda **kwargs: closes)

    def unavailable(_root):
        raise collector.CollectorError("SOURCE_FILE_MISSING", "1h")

    monkeypatch.setattr(collector, "load_source_bundle", unavailable)
    monkeypatch.setattr(collector, "ensure_schedule_close_unclaimed", lambda *args, **kwargs: None)

    def record_skip(path, record):
        records.append(dict(record))
        return "APPENDED"

    monkeypatch.setattr(collector, "append_idempotent", record_skip)
    monkeypatch.setattr(collector, "build_skip_record", lambda **kwargs: {
        "scheduled_close": kwargs["scheduled_close"],
        "reason_codes": kwargs["reason_codes"],
        "affected_timeframes": kwargs["affected_timeframes"],
    })
    monkeypatch.setattr(collector, "finalize_elapsed_days", lambda **kwargs: None)

    result = collector.capture_once(
        root=tmp_path,
        registration_path=tmp_path / "registration.json",
        armed_manifest_path=tmp_path / "armed.json",
        evidence_dir=evidence,
        now=datetime(2027, 2, 1, 0, 31, tzinfo=UTC),
    )

    assert result["status"] == "SKIPPED"
    assert [row["scheduled_close"] for row in records] == closes
    assert records[0]["reason_codes"] == (
        "MISSED_SCHEDULE_NO_BACKFILL", "SOURCE_FILE_MISSING"
    )
    assert records[1]["reason_codes"] == (
        "MISSED_SCHEDULE_NO_BACKFILL", "SOURCE_FILE_MISSING"
    )
    assert records[2]["reason_codes"] == ("SOURCE_FILE_MISSING",)
    assert all(row["affected_timeframes"] == ("1h",) for row in records)


def test_daily_archive_rejects_symlinked_parent_without_writing_outside(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import finalize_daily_archive

    evidence = tmp_path / "evidence"
    evidence.mkdir()
    raw_sources = evidence / "raw_sources"
    raw_sources.mkdir()
    for timeframe in ("15m", "1h", "4h"):
        (raw_sources / f"{timeframe}.jsonl").write_bytes(
            (timeframe + "-row\\n").encode()
        )
    outside = tmp_path / "outside"
    outside.mkdir()
    (evidence / "daily").symlink_to(outside, target_is_directory=True)

    with pytest.raises(IntegrityConflict, match="DAILY_DIRECTORY_SYMLINK"):
        finalize_daily_archive(
            evidence_dir=evidence,
            utc_date="2027-02-01",
            interval_start=int(datetime(2027, 2, 1, tzinfo=UTC).timestamp()),
            interval_end=int(datetime(2027, 2, 2, tzinfo=UTC).timestamp()),
        )

    assert not (outside / "2027-02-01").exists()


def test_source_archive_rejects_symlinked_stream_file(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import archive_source_streams

    evidence = tmp_path / "evidence"
    archive = evidence / "raw_sources"
    archive.mkdir(parents=True)
    outside = tmp_path / "outside.jsonl"
    outside.write_bytes(b"15m-row\\n")
    (archive / "15m.jsonl").symlink_to(outside)
    raw = {
        "15m": b"15m-row\\n",
        "1h": b"1h-row\\n",
        "4h": b"4h-row\\n",
    }

    with pytest.raises(IntegrityConflict, match="SOURCE_ARCHIVE_FILE_SYMLINK:15m"):
        archive_source_streams(evidence, raw)


def test_daily_archive_manifest_rejects_path_traversal(tmp_path):
    from forward.range_structure_v3_holdout_collector_v1 import (
        _canonical, _sha256, verify_daily_archive,
    )

    evidence = tmp_path / "evidence"
    daily = evidence / "daily" / "2027-02-01"
    daily.mkdir(parents=True)
    outside = tmp_path / "outside.jsonl"
    outside.write_bytes(b"external-data\\n")
    manifest = {
        "schema": "hes_range_structure_v3_holdout_daily_manifest_v1",
        "utc_date": "2027-02-01",
        "expected_capture_count": 96,
        "observed_capture_count": 0,
        "skip_count": 0,
        "unaccounted_count": 96,
        "capture_event_ids": [],
        "skip_event_ids": [],
        "skip_reason_counts": {},
        "source_archives": {
            "15m": {
                "path": "../../outside.jsonl",
                "size_bytes": outside.stat().st_size,
                "sha256": _sha256(outside.read_bytes()),
            },
        },
    }
    manifest["manifest_sha256"] = _sha256(_canonical(manifest))
    (daily / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(IntegrityConflict, match="DAILY_ARCHIVE_PATH_OR_METADATA_INVALID:15m"):
        verify_daily_archive(daily)
