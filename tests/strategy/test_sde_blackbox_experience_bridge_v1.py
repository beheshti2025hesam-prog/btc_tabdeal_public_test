import hashlib
import json
from pathlib import Path

import pytest

from forward.sde_blackbox_experience_bridge_v1 import (
    append_sde_wave02_experiences,
    preview_sde_wave02_experiences,
)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _fixture(root):
    authority = {
        "research_only": True, "decision_authority": False,
        "candidate_generation_authorized": False, "execution_enabled": False,
        "orders_placed": False, "paper_activation": False, "risk_gate_bypass": False,
    }
    hashes = {
        "data_manifest_sha256": "1" * 64,
        "historical_evaluator_sha256": "2" * 64,
        "policy_sha256": "3" * 64,
        "registry_sha256": "4" * 64,
    }
    splits = {}
    for split in ("development_2021_2023", "exploratory_2024"):
        hypotheses = {}
        for index, hypothesis in enumerate((
            "BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"
        ), start=1):
            relative = f"evidence/{split}/{hypothesis}.jsonl"
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            prereg = str(index) * 64
            regime = {"BULL-VOLATILITY-01": "BULL", "BEAR-VOLATILITY-01": "BEAR", "RANGE-VOLUME-PROFILE-01": "RANGE"}[hypothesis]
            common = {
                "schema": "hes.sde_wave02_event.v2",
                "hypothesis_id": hypothesis, "split": split, "research_only": True,
                "candidate_generation_authorized": False, "decision_authority": False,
                "execution_enabled": False, "orders_placed": False, "paper_activation": False,
                "risk_gate_bypass": False,
                "data_manifest_sha256": hashes["data_manifest_sha256"],
                "evaluator_sha256": hashes["historical_evaluator_sha256"],
                "regime_policy_sha256": hashes["policy_sha256"],
                "preregistration_sha256": prereg, "candle_slice_sha256": "5" * 64,
            }
            first = {
                **common, "event_type": "NO_TRADE", "market_regime": regime,
                "signal_time": 1609459200 + index * 14400, "direction": None,
                "previous_event_sha256": "0" * 64, "reason": "TEST_NO_TRADE",
            }
            first["event_sha256"] = _sha(_canonical(first))
            second = {
                **common, "event_type": "RESOLVED",
                "candidate_record": {
                    "market_regime": regime, "direction": "LONG",
                    "entry_timestamp": 1609459200 + (index + 1) * 14400,
                },
                "outcome": {
                    "status": "RESOLVED",
                    "exit_timestamp": 1609459200 + (index + 2) * 14400,
                },
                "previous_event_sha256": first["event_sha256"],
            }
            second["event_sha256"] = _sha(_canonical(second))
            split_rank = ("development_2021_2023", "exploratory_2024").index(split) + 1
            terminal = {
                "schema": "hes.sde_wave02_event.v2",
                "event_type": "RUN_COMPLETED",
                "hypothesis_id": hypothesis,
                "split": split,
                "completed_at_utc": "2026-12-23T00:00:00+00:00",
                "completed_market_event_count": 2,
                "completed_market_event_sha256": second["event_sha256"],
                "final_market_event_time": second["outcome"]["exit_timestamp"],
                "market_event_type_counts": {"NO_TRADE": 1, "RESOLVED": 1},
                "global_run_sequence": (index - 1) * 2 + split_rank,
                "regime_execution_order": [
                    "BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"
                ],
                "regime_execution_rank": index,
                "split_execution_order": ["development_2021_2023", "exploratory_2024"],
                "split_execution_rank": split_rank,
                "research_only": True,
                "candidate_generation_authorized": False,
                "decision_authority": False,
                "execution_enabled": False,
                "orders_placed": False,
                "paper_activation": False,
                "risk_gate_bypass": False,
                "rows_2025_read": False,
                "run_status": "COMPLETED",
                "previous_event_sha256": second["event_sha256"],
            }
            terminal["event_sha256"] = _sha(_canonical(terminal))
            rows = (first, second, terminal)
            payload = b"".join(
                (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
                for row in rows
            )
            path.write_bytes(payload)
            hypotheses[hypothesis] = {
                "ledger_verified": True,
                "preregistration_sha256": prereg,
                "ledger": {
                    "path": relative, "events": len(rows),
                    "final_event_sha256": terminal["event_sha256"],
                    "ledger_file_sha256": _sha(payload),
                },
            }
        splits[split] = hypotheses
    report = {
        "schema": "hes.sde_wave02_evaluation.v2",
        "authority": authority,
        "costs_unverified": True,
        "rows_2025_read": False,
        "final_2025_authorized": False,
        "rows_2021_2024": 8766,
        **hashes,
        "splits": splits,
    }
    report_path = root / "evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    return report_path, report


def test_bridge_verifies_all_six_ledgers_and_emits_research_only_experiences(tmp_path):
    _fixture(tmp_path)
    events, summary = preview_sde_wave02_experiences(tmp_path)

    assert summary["ledger_count"] == 6
    assert summary["event_count"] == 12
    assert summary["completion_count"] == 6
    assert summary["append_performed"] is False
    assert summary["training_eligible_count"] == 0
    assert summary["research_eligible_count"] == 0
    assert all(event["experience_type"] == "FAMILY_RESEARCH" for event in events)
    assert all(event["research_origin"] == "SDE_WAVE_02" for event in events)
    assert all(event["training_eligible"] is False for event in events)
    assert all(event["provenance_complete"] is False for event in events)
    assert all(event["costs_verified"] is False for event in events)
    assert all(event["net_r"] is None for event in events)
    resolved = [event for event in events if event["research_event_type"] == "RESOLVED"]
    assert len(resolved) == 6
    assert all(event["direction"] == "LONG" for event in resolved)
    assert all(event["regime"] in ("BULLISH", "BEARISH", "RANGE") for event in resolved)


def test_bridge_rejects_modified_ledger_bytes(tmp_path):
    report_path, report = _fixture(tmp_path)
    ledger = tmp_path / report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]["ledger"]["path"]
    ledger.write_text(ledger.read_text() + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_LEDGER_FILE_HASH_MISMATCH"):
        preview_sde_wave02_experiences(tmp_path)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("rows_2025_read", True, "SDE_2025_HOLDOUT_BOUNDARY_INVALID"),
        ("final_2025_authorized", True, "SDE_2025_HOLDOUT_BOUNDARY_INVALID"),
        ("costs_unverified", False, "SDE_COSTS_MUST_REMAIN_UNVERIFIED"),
    ],
)
def test_bridge_rejects_report_scope_or_cost_mutation(tmp_path, field, value, error):
    report_path, report = _fixture(tmp_path)
    report[field] = value
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        preview_sde_wave02_experiences(tmp_path)


def test_bridge_rejects_authority_escalation(tmp_path):
    report_path, report = _fixture(tmp_path)
    report["authority"]["execution_enabled"] = True
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_REPORT_AUTHORITY_INVALID"):
        preview_sde_wave02_experiences(tmp_path)


def test_bridge_rejects_hash_chain_tampering_even_with_updated_file_hash(tmp_path):
    report_path, report = _fixture(tmp_path)
    relative = report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]["ledger"]["path"]
    path = tmp_path / relative
    lines = path.read_text().splitlines()
    row = json.loads(lines[0])
    row["reason"] = "ALTERED"
    lines[0] = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)
    payload = ("\n".join(lines) + "\n").encode()
    path.write_bytes(payload)
    ledger = report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]["ledger"]
    ledger["ledger_file_sha256"] = _sha(payload)
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_LEDGER_CHAIN_INVALID"):
        preview_sde_wave02_experiences(tmp_path)


def test_bridge_rejects_symlinked_source_path(tmp_path):
    _fixture(tmp_path)
    relative = "evidence/development_2021_2023/BULL-VOLATILITY-01.jsonl"
    path = tmp_path / relative
    target = tmp_path / "outside.jsonl"
    target.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(target)

    with pytest.raises(ValueError, match="SDE_SOURCE_SYMLINK_FORBIDDEN"):
        preview_sde_wave02_experiences(tmp_path)



def test_append_requires_explicit_opt_in_and_is_idempotent(tmp_path):
    _fixture(tmp_path)
    memory = tmp_path / "data/forward/blackbox_experience_memory_v1.jsonl"
    memory.parent.mkdir(parents=True, exist_ok=True)

    with pytest.raises(ValueError, match="EXPLICIT_RESEARCH_ONLY_CONFIRMATION_REQUIRED"):
        append_sde_wave02_experiences(tmp_path, memory)

    first = append_sde_wave02_experiences(tmp_path, memory, confirm_research_only=True)
    second = append_sde_wave02_experiences(tmp_path, memory, confirm_research_only=True)

    assert first["append_result"] == {"appended": 12, "exact_replays": 0}
    assert second["append_result"] == {"appended": 0, "exact_replays": 12}
    rows = [json.loads(line) for line in memory.read_text().splitlines()]
    assert len(rows) == 12
    assert all(row["experience_type"] == "FAMILY_RESEARCH" for row in rows)
    assert all(row["training_eligible"] is False for row in rows)
    assert all(row["costs_verified"] is False for row in rows)



def test_explicit_append_rejects_paths_outside_repository_and_source_overwrite(tmp_path):
    _fixture(tmp_path)
    outside = tmp_path.parent / "outside-memory.jsonl"
    with pytest.raises(ValueError, match="BLACKBOX_MEMORY_PATH_OUTSIDE_REPOSITORY"):
        append_sde_wave02_experiences(
            tmp_path, outside, confirm_research_only=True
        )

    report = tmp_path / "evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json"
    with pytest.raises(ValueError, match="BLACKBOX_MEMORY_PATH_OVERLAPS_SDE_SOURCE"):
        append_sde_wave02_experiences(
            tmp_path, report, confirm_research_only=True
        )



def test_bridge_rejects_missing_terminal_completion_marker(tmp_path):
    report_path, report = _fixture(tmp_path)
    item = report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]
    ledger_path = tmp_path / item["ledger"]["path"]
    rows = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    rows = rows[:-1]
    payload = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\\n").encode()
        for row in rows
    )
    ledger_path.write_bytes(payload)
    item["ledger"]["events"] = len(rows)
    item["ledger"]["final_event_sha256"] = rows[-1]["event_sha256"]
    item["ledger"]["ledger_file_sha256"] = _sha(payload)
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_LEDGER_COMPLETION_MARKER_INVALID"):
        preview_sde_wave02_experiences(tmp_path)


def test_bridge_rejects_completion_count_mismatch_even_with_rehashed_marker(tmp_path):
    report_path, report = _fixture(tmp_path)
    item = report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]
    ledger_path = tmp_path / item["ledger"]["path"]
    rows = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    terminal = rows[-1]
    terminal["completed_market_event_count"] = 3
    terminal.pop("event_sha256")
    terminal["event_sha256"] = _sha(_canonical(terminal))
    payload = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\\n").encode()
        for row in rows
    )
    ledger_path.write_bytes(payload)
    item["ledger"]["final_event_sha256"] = terminal["event_sha256"]
    item["ledger"]["ledger_file_sha256"] = _sha(payload)
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_LEDGER_COMPLETION_METADATA_INVALID"):
        preview_sde_wave02_experiences(tmp_path)


def test_bridge_rejects_chronology_inversion_even_with_rehashed_chain(tmp_path):
    report_path, report = _fixture(tmp_path)
    item = report["splits"]["development_2021_2023"]["BULL-VOLATILITY-01"]
    ledger_path = tmp_path / item["ledger"]["path"]
    rows = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    rows[0]["signal_time"] = rows[1]["outcome"]["exit_timestamp"] + 14400
    rows[0].pop("event_sha256")
    rows[0]["event_sha256"] = _sha(_canonical(rows[0]))
    rows[1]["previous_event_sha256"] = rows[0]["event_sha256"]
    rows[1].pop("event_sha256")
    rows[1]["event_sha256"] = _sha(_canonical(rows[1]))
    rows[2]["completed_market_event_sha256"] = rows[1]["event_sha256"]
    rows[2]["previous_event_sha256"] = rows[1]["event_sha256"]
    rows[2].pop("event_sha256")
    rows[2]["event_sha256"] = _sha(_canonical(rows[2]))
    payload = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\\n").encode()
        for row in rows
    )
    ledger_path.write_bytes(payload)
    item["ledger"]["final_event_sha256"] = rows[-1]["event_sha256"]
    item["ledger"]["ledger_file_sha256"] = _sha(payload)
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")

    with pytest.raises(ValueError, match="SDE_LEDGER_CHRONOLOGY_INVALID"):
        preview_sde_wave02_experiences(tmp_path)
