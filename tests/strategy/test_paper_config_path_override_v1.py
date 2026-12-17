import json
import os

import pytest

import scripts.run_strategy_policy_v2_forward_eval as evaluator


def test_paper_config_path_defaults_to_immutable_release(monkeypatch):
    monkeypatch.delenv("HES_PAPER_RISK_CONTEXT_PATH", raising=False)
    assert evaluator.paper_lifecycle_config_path() == evaluator.CODE_ROOT / "forward/paper_risk_context_v1.json"


def test_paper_config_path_accepts_absolute_operator_config_under_data_root(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluator, "DATA_ROOT", tmp_path)
    configured = tmp_path / "forward" / "paper_risk_context_v1.json"
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(configured))
    assert evaluator.paper_lifecycle_config_path() == configured


def test_paper_config_path_rejects_relative_override(monkeypatch):
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", "forward/paper_risk_context_v1.json")
    with pytest.raises(ValueError, match="PAPER_CONFIG_OVERRIDE_MUST_BE_ABSOLUTE"):
        evaluator.paper_lifecycle_config_path()


def test_paper_config_path_rejects_override_outside_data_root(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluator, "DATA_ROOT", tmp_path / "data")
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(tmp_path / "etc" / "paper.json"))
    with pytest.raises(ValueError, match="PAPER_CONFIG_OVERRIDE_OUTSIDE_DATA_ROOT"):
        evaluator.paper_lifecycle_config_path()


def test_outcome_projection_uses_external_operator_config_for_closed_paper_fill(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    forward = data_root / "forward"
    forward.mkdir(parents=True)
    release_root = tmp_path / "immutable-release"
    (release_root / "forward").mkdir(parents=True)
    immutable_config = {"paper_lifecycle_bridge": {"enabled": False}}
    release_config = release_root / "forward" / "paper_risk_context_v1.json"
    release_config.write_text(json.dumps(immutable_config), encoding="utf-8")

    candidate_time = 1_700_000_000
    watermark = candidate_time - 1
    cost_evidence = {
        "status": "VERIFIED",
        "costs_verified": True,
        "execution_venue": "tabdeal_fapi",
        "market_type": "futures",
        "symbol": "BTC_USDT",
        "fee_stress_bps_per_side": 11,
        "slippage_stress_bps_per_side": 5,
        "fee_schedule_sha256": "d" * 64,
        "slippage_evidence_sha256": "e" * 64,
    }
    external_config = {
        "paper_lifecycle_bridge": {"enabled": True, "activation_watermark_epoch": watermark},
        "initial_simulated_equity_usdt": "10000",
        "scope": {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m"},
        "execution_venue": "tabdeal_fapi",
        "market_type": "futures",
        "fee_fraction_per_side": 0.0011,
        "slippage_fraction_per_side": 0.0005,
        "cost_model_evidence": cost_evidence,
    }
    config_path = forward / "paper_risk_context_v1.json"
    config_path.write_text(json.dumps(external_config), encoding="utf-8")

    monkeypatch.setattr(evaluator, "DATA_ROOT", data_root)
    monkeypatch.setattr(evaluator, "CODE_ROOT", release_root)
    monkeypatch.setattr(evaluator, "BASE", forward)
    monkeypatch.setattr(evaluator, "CAND", forward / "strategy_policy_v2_eval_candidates.jsonl")
    monkeypatch.setattr(evaluator, "OUT", forward / "strategy_policy_v2_eval_outcomes.jsonl")
    monkeypatch.setattr(evaluator, "RUN_MANIFEST", forward / "strategy_policy_v2_run_manifests_v2.jsonl")
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(config_path))
    monkeypatch.setattr(evaluator, "sync_outcomes_to_journal", lambda: None)

    candidate = {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "event_id": "candidate-external-config-001",
        "candidate_event_id": "candidate-external-config-001",
        "candidate_time": candidate_time,
        "observed_at": "2023-11-14T22:13:20+00:00",
        "policy_version": "test-policy-v1",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "direction": "LONG",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 105.0,
        "preapproval_paper_eligible": True,
        "final_gate_decision": "NO_TRADE",
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": "family-v1",
        "strategy_family_activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
        "execution_enabled": False,
        "orders_placed": False,
        "source_hashes": {},
    }
    evaluator.CAND.write_text(json.dumps(candidate) + "\n", encoding="utf-8")

    ledger_path = forward / "paper_positions.jsonl"
    ledger = evaluator.PaperPositionLedgerV1(ledger_path)
    assert ledger.record_open(
        event_id="open-external-config-001",
        position_id="position-external-config-001",
        opened_at="2023-11-14T22:13:21+00:00",
        symbol="BTC_USDT",
        timeframe="15m",
        side="LONG",
        quantity="10",
        entry_price="100.05",
        stop_price="99",
        take_profit="105",
        entry_fee="1.10055",
        estimated_exit_cost="1.584",
        source_event_id="candidate-external-config-001",
    )
    assert ledger.record_close(
        event_id="close-external-config-001",
        position_id="position-external-config-001",
        closed_at="2023-11-14T22:28:20+00:00",
        exit_price="104.95",
        exit_fee="1.15445",
        reason="TAKE_PROFIT",
    )

    result = evaluator.sync_paper_ledger_outcomes_to_canonical()

    assert result["status"] == "VERIFIED"
    assert result["projected_records"] == 1
    assert result["new_records_appended"] == 1
    assert result["costs_verified"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
    projected = json.loads(evaluator.OUT.read_text(encoding="utf-8").splitlines()[0])
    assert projected["paper_fill_confirmed"] is True
    assert projected["cost_model_status"] == "CONSERVATIVE_STRESS_NOT_VERIFIED"
    assert projected["costs_verified"] is False
    assert projected["fee_schedule_sha256"] is None
    assert projected["slippage_evidence_sha256"] is None
    assert projected["performance_eligible"] is False
    assert json.loads(release_config.read_text(encoding="utf-8")) == immutable_config


def test_outcome_projection_fails_closed_when_external_config_is_missing(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    forward = data_root / "forward"
    forward.mkdir(parents=True)
    release_root = tmp_path / "immutable-release"
    (release_root / "forward").mkdir(parents=True)
    release_config = release_root / "forward" / "paper_risk_context_v1.json"
    release_config.write_text(json.dumps({"paper_lifecycle_bridge": {"enabled": False}}), encoding="utf-8")
    missing_config = forward / "missing-paper-config.json"
    monkeypatch.setattr(evaluator, "DATA_ROOT", data_root)
    monkeypatch.setattr(evaluator, "CODE_ROOT", release_root)
    monkeypatch.setattr(evaluator, "BASE", forward)
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(missing_config))

    result = evaluator.sync_paper_ledger_outcomes_to_canonical()

    assert result["status"] == "BLOCKED"
    assert result["projected_records"] == 0
    assert result["new_records_appended"] == 0
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_paper_config_path_rejects_symlink_even_when_target_is_inside_data_root(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    forward = data_root / "forward"
    forward.mkdir(parents=True)
    target = forward / "trusted.json"
    target.write_text("{}", encoding="utf-8")
    configured = forward / "paper.json"
    configured.symlink_to(target)
    monkeypatch.setattr(evaluator, "DATA_ROOT", data_root)
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(configured))

    with pytest.raises(ValueError, match="PAPER_CONFIG_OVERRIDE_SYMLINK_FORBIDDEN"):
        evaluator.paper_lifecycle_config_path()


def test_paper_config_path_rejects_existing_non_regular_override(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    configured = data_root / "forward"
    configured.mkdir(parents=True)
    monkeypatch.setattr(evaluator, "DATA_ROOT", data_root)
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(configured))

    with pytest.raises(ValueError, match="PAPER_CONFIG_OVERRIDE_NOT_REGULAR_FILE"):
        evaluator.paper_lifecycle_config_path()


def test_mother_paper_cost_loader_rejects_symlink_inside_data_root(tmp_path, monkeypatch):
    from core.orchestration.mother_runtime_specialists_v1 import LiveMarketContextV1

    data_root = tmp_path / "data"
    forward = data_root / "forward"
    forward.mkdir(parents=True)
    trusted = forward / "trusted.json"
    trusted.write_text(json.dumps({
        "fee_fraction_per_side": 0.001,
        "slippage_fraction_per_side": 0.0005,
    }), encoding="utf-8")
    configured = forward / "paper_risk_context_v1.json"
    configured.symlink_to(trusted)
    monkeypatch.setenv("HES_PAPER_RISK_CONTEXT_PATH", str(configured))

    market = LiveMarketContextV1(data_root=data_root)
    with pytest.raises(ValueError, match="PAPER_CONFIG_OVERRIDE_SYMLINK_FORBIDDEN"):
        market._paper_cost_assumptions()
