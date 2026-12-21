import hashlib
import json
from pathlib import Path

import pytest

from forward.sde_blackbox_experience_bridge_v1 import preview_sde_wave02_experiences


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
            row = {
                "schema": "hes.sde_wave02_event.v2",
                "event_type": "NO_TRADE",
                "hypothesis_id": hypothesis,
                "split": split,
                "market_regime": {"BULL-VOLATILITY-01": "BULL", "BEAR-VOLATILITY-01": "BEAR", "RANGE-VOLUME-PROFILE-01": "RANGE"}[hypothesis],
                "signal_time": 1609459200 + index * 14400,
                "direction": None,
                "research_only": True,
                "candidate_generation_authorized": False,
                "decision_authority": False,
                "execution_enabled": False,
                "orders_placed": False,
                "paper_activation": False,
                "risk_gate_bypass": False,
                "data_manifest_sha256": hashes["data_manifest_sha256"],
                "evaluator_sha256": hashes["historical_evaluator_sha256"],
                "regime_policy_sha256": hashes["policy_sha256"],
                "preregistration_sha256": prereg,
                "candle_slice_sha256": "5" * 64,
                "previous_event_sha256": "0" * 64,
                "reason": "TEST_NO_TRADE",
            }
            row["event_sha256"] = _sha(_canonical(row))
            payload = (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
            path.write_bytes(payload)
            hypotheses[hypothesis] = {
                "ledger_verified": True,
                "preregistration_sha256": prereg,
                "ledger": {
                    "path": relative, "events": 1,
                    "final_event_sha256": row["event_sha256"],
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
    report_path = root / "evidence/sde_wave02_v2_final_20261221c/SDE_WAVE_02_RESULTS_2021_2024_V2.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    return report_path, report


def test_bridge_verifies_all_six_ledgers_and_emits_research_only_experiences(tmp_path):
    _fixture(tmp_path)
    events, summary = preview_sde_wave02_experiences(tmp_path)

    assert summary["ledger_count"] == 6
    assert summary["event_count"] == 6
    assert summary["append_performed"] is False
    assert summary["training_eligible_count"] == 0
    assert summary["research_eligible_count"] == 0
    assert all(event["experience_type"] == "FAMILY_RESEARCH" for event in events)
    assert all(event["research_origin"] == "SDE_WAVE_02" for event in events)
    assert all(event["training_eligible"] is False for event in events)
    assert all(event["provenance_complete"] is False for event in events)
    assert all(event["costs_verified"] is False for event in events)
    assert all(event["net_r"] is None for event in events)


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
    row = json.loads(path.read_text())
    row["reason"] = "ALTERED"
    payload = (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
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
