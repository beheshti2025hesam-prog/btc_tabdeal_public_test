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
