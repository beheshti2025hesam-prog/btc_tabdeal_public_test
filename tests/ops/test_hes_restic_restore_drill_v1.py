import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.ops import hes_restic_restore_drill_v1 as drill


def test_restore_space_preflight_uses_full_snapshot_size_and_safety_margin(tmp_path, monkeypatch):
    monkeypatch.setattr(drill.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps({"total_size": 10_000})))
    monkeypatch.setattr(drill.shutil, "disk_usage", lambda p: SimpleNamespace(total=50_000, used=20_000, free=20_000))
    result = drill.restore_space_preflight("snapshot-a", tmp_path, safety_margin_bytes=2_000, safety_margin_percent=10)
    assert result["status"] == "PASS"
    assert result["restore_size_bytes"] == 10_000
    assert result["safety_margin_bytes"] == 2_000
    assert result["required_free_bytes"] == 12_000
    assert result["available_free_bytes"] == 20_000
    assert result["estimate_scope"] == "FULL_SNAPSHOT_CONSERVATIVE_UPPER_BOUND"


def test_restore_space_preflight_defers_before_restore_when_space_is_short(tmp_path, monkeypatch):
    monkeypatch.setattr(drill.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps({"total_size": 10_000})))
    monkeypatch.setattr(drill.shutil, "disk_usage", lambda p: SimpleNamespace(total=50_000, used=20_000, free=11_999))
    result = drill.restore_space_preflight("snapshot-a", tmp_path, safety_margin_bytes=2_000, safety_margin_percent=10)
    assert result["status"] == "DEFERRED_INSUFFICIENT_SPACE"
    assert result["required_free_bytes"] == 12_000


def test_run_drill_does_not_create_temp_restore_when_preflight_defers(tmp_path, monkeypatch):
    monkeypatch.setattr(drill, "restore_space_preflight", lambda *a, **k: {
        "status": "DEFERRED_INSUFFICIENT_SPACE", "required_free_bytes": 12_000, "available_free_bytes": 11_999
    })
    monkeypatch.setattr(drill.tempfile, "mkdtemp", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not create temp dir")))
    args = SimpleNamespace(snapshot_id="snapshot-a", temp_parent=str(tmp_path), safety_margin_bytes=2000,
                           safety_margin_percent=10, evidence_sample="/missing", active_release="/opt/active",
                           rollback_release="/opt/rollback", dashboard_release="/opt/dashboard",
                           strategy_ref="refs/heads/example", strategy_commit="a"*40, marker=str(tmp_path/"marker"))
    with pytest.raises(drill.InsufficientRestoreSpace):
        drill.run_drill(args)
    assert not (tmp_path / "marker").exists()

def recovery_helper_fixture(tmp_path, *, retained_rows=0, poll_status="OK", include_other_empty=False):
    root = tmp_path / "restore"
    directory_roots = (
        "usr/local/lib/hes-storage-v1",
        "var/lib/hes-gateio-1m-integrity",
        "var/lib/hes-mother-decision-journal-writer",
        "var/lib/hes-news-monitor",
        "var/lib/hes-pulse-observation-v1",
    )
    for relative in directory_roots:
        directory = root / relative
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "state.txt").write_text("restored state\n")

    scripts = {
        "usr/local/sbin/hes-dropbox-smart-retention-apply": "#!/bin/sh\nexit 0\n",
        "usr/local/sbin/hes-encrypted-local-backup": "#!/bin/sh\nexit 0\n",
    }
    for relative, content in scripts.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    python_helpers = (
        "usr/local/sbin/hes-smart-storage-maintenance-v1.py",
        "usr/local/sbin/hes-dashboard-release-guard.py",
    )
    for relative in python_helpers:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("pass\n")

    etc = root / "etc"
    etc.mkdir(parents=True, exist_ok=True)
    (etc / "passwd").write_text("root:x:0:0:root:/root:/bin/bash\n")
    (etc / "group").write_text("root:x:0:\n")
    (etc / "shadow").write_text("root:*:19000:0:99999:7:::\n")
    (etc / "gshadow").write_text("root:*::\n")
    (etc / "subuid").write_text("root:100000:65536\n")
    (etc / "subgid").write_text("root:100000:65536\n")

    tabdeal = root / "var/lib/hes-tabdeal-readonly"
    tabdeal.mkdir(parents=True, exist_ok=True)
    (tabdeal / "passive_cost_observations_v1.jsonl").write_text("")
    state = {
        "last_trade_poll_status": poll_status,
        "last_trade_poll_ms": 1797520000000,
        "retained_fill_rows_after_prune": retained_rows,
        "last_trade_poll_evidence": {"kind": "poll_marker", "returned_rows": 0, "trade_poll_at_ms": 1797520000000},
        "seen_trade_ids": [],
    }
    (tabdeal / "passive_cost_observer_state_v1.json").write_text(json.dumps(state))
    if include_other_empty:
        (root / "var/lib/hes-news-monitor/other_empty.jsonl").write_text("")
    return root


def test_recovery_helpers_allow_only_state_proven_empty_passive_cost_journal(tmp_path):
    root = recovery_helper_fixture(tmp_path)
    results = drill.verify_recovery_helpers(root)
    entry = next(x for x in results if x["path"].endswith("passive_cost_observations_v1.jsonl"))
    assert entry["validation"] == "jsonl_empty_allowed:zero_retained_fill_rows"
    assert entry["size_bytes"] == "0"


@pytest.mark.parametrize(
    "kwargs",
    (
        {"retained_rows": 1},
        {"poll_status": "ERROR"},
    ),
)
def test_recovery_helpers_reject_empty_passive_cost_journal_without_zero_row_state(tmp_path, kwargs):
    root = recovery_helper_fixture(tmp_path, **kwargs)
    with pytest.raises(ValueError, match="empty JSONL lacks matching zero-row observer state evidence"):
        drill.verify_recovery_helpers(root)


def test_recovery_helpers_still_reject_any_other_empty_jsonl(tmp_path):
    root = recovery_helper_fixture(tmp_path, include_other_empty=True)
    with pytest.raises(ValueError, match="restored JSONL is empty"):
        drill.verify_recovery_helpers(root)

@pytest.mark.parametrize(
    "state_changes",
    (
        {"last_trade_poll_evidence": None},
        {"last_trade_poll_evidence": {"kind": "unknown", "returned_rows": 0, "trade_poll_at_ms": 1797520000000}},
        {"last_trade_poll_evidence": {"kind": "poll_marker", "returned_rows": -1, "trade_poll_at_ms": 1797520000000}},
        {"last_trade_poll_evidence": {"kind": "poll_marker", "returned_rows": 0, "trade_poll_at_ms": 1}},
        {"last_trade_poll_ms": True},
        {"last_trade_poll_ms": 0},
    ),
)
def test_recovery_helpers_reject_empty_journal_with_malformed_poll_evidence(tmp_path, state_changes):
    root = recovery_helper_fixture(tmp_path)
    state_path = root / "var/lib/hes-tabdeal-readonly/passive_cost_observer_state_v1.json"
    state = json.loads(state_path.read_text())
    state.update(state_changes)
    state_path.write_text(json.dumps(state))
    with pytest.raises(ValueError, match="empty JSONL lacks matching zero-row observer state evidence"):
        drill.verify_recovery_helpers(root)


def test_recovery_helpers_reject_empty_journal_when_state_file_missing(tmp_path):
    root = recovery_helper_fixture(tmp_path)
    (root / "var/lib/hes-tabdeal-readonly/passive_cost_observer_state_v1.json").unlink()
    with pytest.raises(ValueError, match="empty JSONL state evidence missing/unsafe"):
        drill.verify_recovery_helpers(root)


def test_recovery_helpers_reject_symlinked_state_evidence(tmp_path):
    root = recovery_helper_fixture(tmp_path)
    state_path = root / "var/lib/hes-tabdeal-readonly/passive_cost_observer_state_v1.json"
    target = tmp_path / "outside-state.json"
    target.write_text(state_path.read_text())
    state_path.unlink()
    state_path.symlink_to(target)
    with pytest.raises(ValueError, match="symlink found inside restored helper/state root"):
        drill.verify_recovery_helpers(root)