from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

import forward.strategy_family_oos_preregistration_v1 as contract


def _isolated_module_tree(tmp_path, monkeypatch, artifact_bytes=None, *, symlink=False):
    module_dir = tmp_path / "forward"
    module_dir.mkdir()
    module_file = module_dir / "strategy_family_oos_preregistration_v1.py"
    module_file.write_text("# isolated test module path\n", encoding="utf-8")
    baseline_dir = module_dir / "baselines"
    baseline_dir.mkdir()
    artifact = baseline_dir / "no_trade_zero_r_v1.json"
    if symlink:
        outside = tmp_path / "outside-no-trade.json"
        outside.write_bytes(artifact_bytes)
        artifact.symlink_to(outside)
    else:
        artifact.write_bytes(
            artifact_bytes if artifact_bytes is not None
            else (Path(contract.__file__).parent / "baselines" / "no_trade_zero_r_v1.json").read_bytes()
        )
    monkeypatch.setattr(contract, "__file__", str(module_file))
    return artifact


def test_no_trade_baseline_source_hash_is_exact_artifact_bytes(tmp_path, monkeypatch):
    artifact = _isolated_module_tree(tmp_path, monkeypatch)
    resolved = contract._resolve_no_trade_baseline_source()
    assert resolved["path"] == str(artifact.resolve())
    assert resolved["sha256"] == hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert resolved["payload"]["policy_id"] == contract.NO_TRADE_BASELINE_POLICY_ID
    assert resolved["payload"]["baseline_net_R"] == 0.0


def test_no_trade_baseline_source_rejects_tampering(tmp_path, monkeypatch):
    original = json.loads(
        (Path(contract.__file__).parent / "baselines" / "no_trade_zero_r_v1.json").read_text()
    )
    original["baseline_net_R"] = 1.0
    raw = (json.dumps(original, sort_keys=True) + "\n").encode()
    _isolated_module_tree(tmp_path, monkeypatch, raw)
    with pytest.raises(ValueError, match="OOS_BASELINE_SOURCE_CONTENT_INVALID"):
        contract._resolve_no_trade_baseline_source()


def test_no_trade_baseline_source_rejects_symlink_escape(tmp_path, monkeypatch):
    raw = (Path(contract.__file__).parent / "baselines" / "no_trade_zero_r_v1.json").read_bytes()
    _isolated_module_tree(tmp_path, monkeypatch, raw, symlink=True)
    with pytest.raises(ValueError, match="OOS_BASELINE_SOURCE_SYMLINK_FORBIDDEN"):
        contract._resolve_no_trade_baseline_source()


def test_indicator_preregistration_binds_resolved_source_and_candidate_manifest(tmp_path, monkeypatch):
    _isolated_module_tree(tmp_path, monkeypatch)
    source_sha = contract._no_trade_baseline_source_sha256()
    now = datetime.now(timezone.utc)
    registration = contract.build_family_oos_preregistration(
        preregistration_id="HES-OOS-INDICATOR-SOURCE-001",
        family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        strategy_variant_id="trend_confirmation",
        train_start_at=(now + timedelta(days=1)).isoformat(),
        train_end_at=(now + timedelta(days=2)).isoformat(),
        oos_start_at=(now + timedelta(days=4)).isoformat(),
        oos_end_at=(now + timedelta(days=30)).isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a" * 64,
        baseline_source_sha256=source_sha,
        hypothesis_id="HES-INDICATOR-SOURCE-001",
        multiple_testing_family="indicator-family-v1",
    )
    assert contract.validate_family_oos_preregistration(registration) is True
    candidate_time = (now + timedelta(days=5)).timestamp()
    candidate = {
        "event_id": "candidate-source-manifest-mismatch",
        "candidate_event_id": "candidate-source-manifest-mismatch",
        "candidate_time": candidate_time,
        "observed_at": datetime.fromtimestamp(candidate_time, timezone.utc).isoformat(),
        "strategy_family_id": "indicator_strategy",
        "strategy_family_version": "hes-indicator-strategy-family-v1.0.0",
        "strategy_variant_id": "trend_confirmation",
        "source_manifest_sha256": "b" * 64,
    }
    assigned = contract.assign_family_oos_candidate(
        candidate, {registration["preregistration_id"]: registration}
    )
    assert assigned["oos_assignment_status"] == "BLOCKED"
    assert assigned["oos_assignment_reason"] == "OOS_CANDIDATE_SOURCE_MANIFEST_MISMATCH"


def test_preregistration_is_invalidated_if_pinned_baseline_source_changes(tmp_path, monkeypatch):
    artifact = _isolated_module_tree(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    registration = contract.build_family_oos_preregistration(
        preregistration_id="HES-OOS-INDICATOR-SOURCE-IMMUTABLE-001",
        family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        strategy_variant_id="trend_confirmation",
        train_start_at=(now + timedelta(days=1)).isoformat(),
        train_end_at=(now + timedelta(days=2)).isoformat(),
        oos_start_at=(now + timedelta(days=4)).isoformat(),
        oos_end_at=(now + timedelta(days=30)).isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a" * 64,
        baseline_source_sha256=contract._no_trade_baseline_source_sha256(),
        hypothesis_id="HES-INDICATOR-SOURCE-IMMUTABLE-001",
        multiple_testing_family="indicator-family-v1",
    )
    assert contract.validate_family_oos_preregistration(registration) is True
    artifact.write_bytes(artifact.read_bytes() + b" ")
    assert contract.validate_family_oos_preregistration(registration) is False


def test_no_trade_baseline_source_rejects_missing_artifact(tmp_path, monkeypatch):
    artifact = _isolated_module_tree(tmp_path, monkeypatch)
    artifact.unlink()
    with pytest.raises(ValueError, match="OOS_BASELINE_SOURCE_MISSING_OR_UNREADABLE"):
        contract._resolve_no_trade_baseline_source()


def test_matched_baseline_builder_rejects_stale_source_hash(tmp_path, monkeypatch):
    artifact = _isolated_module_tree(tmp_path, monkeypatch)
    source_sha = contract._no_trade_baseline_source_sha256()
    artifact.write_bytes(artifact.read_bytes() + b" ")
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError, match="OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R"):
        contract.build_matched_baseline_event(
            candidate_event_id="candidate-stale-baseline-source",
            family_id="indicator_strategy",
            family_version="hes-indicator-strategy-family-v1.0.0",
            strategy_variant_id="trend_confirmation",
            candidate_time=(now - timedelta(minutes=5)).timestamp(),
            baseline_net_R=0.0,
            baseline_source_sha256=source_sha,
            baseline_observed_at=now.isoformat(),
        )


def test_no_trade_baseline_source_rejects_unpinned_valid_artifact_variant(tmp_path, monkeypatch):
    canonical = (
        Path(contract.__file__).parent / "baselines" / "no_trade_zero_r_v1.json"
    ).read_bytes()
    # Semantically identical JSON must not silently become a new trusted source.
    _isolated_module_tree(tmp_path, monkeypatch, canonical + b" ")
    with pytest.raises(ValueError, match="OOS_BASELINE_SOURCE_HASH_MISMATCH"):
        contract._resolve_no_trade_baseline_source()
