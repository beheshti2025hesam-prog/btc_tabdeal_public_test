import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/run_msr01_multisymbol_4h1h_pullback_v1.py"
spec = importlib.util.spec_from_file_location("msr01", SCRIPT)
msr01 = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = msr01
spec.loader.exec_module(msr01)

def test_preregistration_is_frozen_long_only_and_holdout_safe():
    d = msr01.load_prereg()
    assert d["status"] == "PREREGISTERED_BEFORE_SCORING"
    assert len(d["universe"]) == 15
    assert len(set(d["universe"])) == 15
    assert d["data"]["start_utc"] == "2023-01-01T00:00:00Z"
    assert d["data"]["end_utc_exclusive"] == "2025-01-01T00:00:00Z"
    assert d["data"]["holdout_2025"] == "DO_NOT_DOWNLOAD_READ_FEATURE_OR_SCORE"
    assert d["rule"]["direction"] == "LONG_ONLY_SPOT"
    assert d["safety"]["orders_placed"] is False

def test_monthly_coverage_validator_requires_every_expected_candle():
    start = int(datetime(2023, 1, 1, tzinfo=timezone.utc).timestamp())
    rows = [{"timestamp": start + i * 3600} for i in range(31 * 24)]
    msr01.validate_monthly_coverage(rows, 2023, 1, 3600)
    try:
        msr01.validate_monthly_coverage(rows[:-1], 2023, 1, 3600)
    except RuntimeError as exc:
        assert "MONTHLY_COVERAGE_MISMATCH" in str(exc)
    else:
        raise AssertionError("missing final candle must fail closed")

def test_latest_closed_htf_join_never_uses_unclosed_future_bar():
    closes = [4 * 3600, 8 * 3600, 12 * 3600]
    assert msr01.latest_closed_htf_index(3 * 3600, closes) == -1
    assert msr01.latest_closed_htf_index(4 * 3600, closes) == 0
    assert msr01.latest_closed_htf_index(7 * 3600, closes) == 0
    assert msr01.latest_closed_htf_index(8 * 3600, closes) == 1

def test_ema_and_wilder_atr_are_deterministic():
    assert msr01.ema([1.0, 2.0, 3.0, 4.0], 3) == [None, None, 2.0, 3.0]
    bars = [{"high": 11.0 + i, "low": 9.0 + i, "close": 10.0 + i} for i in range(15)]
    values = msr01.atr_wilder(bars, 14)
    assert values[:13] == [None] * 13
    assert values[13] is not None and values[14] is not None
    assert values[14] == values[13]

def test_month_block_bootstrap_is_reproducible_and_clustered_by_month():
    rows = []
    for month, vals in [("2023-01", [1.0, -0.5]), ("2023-02", [0.2]), ("2023-03", [-0.1, 0.4])]:
        stamp = int(datetime.fromisoformat(month + "-01").replace(tzinfo=timezone.utc).timestamp())
        for i, val in enumerate(vals):
            rows.append({"entry_timestamp": stamp + i * 3600, "net_r": val})
    a = msr01.month_block_ci(rows, seed=7, reps=500)
    b = msr01.month_block_ci(rows, seed=7, reps=500)
    assert a == b
    assert a["months_with_trades"] == 3
    assert len(a["ci_95"]) == 2

def test_cost_scenarios_are_frozen_round_trip_sensitivities():
    assert sum(msr01.COSTS["20_BPS"]) * 2 == 20
    assert sum(msr01.COSTS["32_BPS"]) * 2 == 32
    assert sum(msr01.COSTS["40_BPS"]) * 2 == 40
    assert sum(msr01.COSTS["50_BPS"]) * 2 == 50

def test_script_requires_explicit_score_flag_and_fails_closed_on_integrity():
    source = SCRIPT.read_text()
    assert 'parser.add_argument("--score", action="store_true"' in source
    assert 'DATA_INTEGRITY_GATE_FAILED' in source
    assert '2025_SOURCE_REFERENCE_FORBIDDEN' in source


def test_scored_results_reject_promotion_and_preserve_2025_holdout():
    import hashlib, json
    report_path = ROOT / "reports/research/MSR_01_MULTISYMBOL_4H1H_PULLBACK_RESULTS_V1_2026-12-20.json"
    manifest_path = ROOT / "reports/research/MSR_01_GATEIO_MULTISYMBOL_DATASET_MANIFEST_V1_2026-12-20.json"
    report = json.loads(report_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    assert report["status"] == "RESEARCH_ONLY_NO_PROMOTION"
    assert report["holdout_2025"] == "NOT_DOWNLOADED_NOT_READ_NOT_FEATURED_NOT_SCORED"
    assert report["dataset_manifest_sha256"] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    assert report["evaluator_script_sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert any("survivorship-bias-free" in item for item in report["interpretation_limitations"])
    assert manifest["integrity_status"] == "PASS"
    assert len(manifest["files"]) == 720
    assert len(report["universe"]) == 15
    assert report["safety"]["orders_placed"] is False
    assert report["safety"]["execution_enabled"] is False
    for split in ("DEV_2023", "EXPLORATORY_2024"):
        result = report["pooled_results"][split]["32_BPS"]
        gate = report["acceptance_gate"][split]
        assert result["n"] >= 100
        assert result["mean_net_r"] < 0
        assert result["net_profit_factor"] < 1
        assert gate["statistical_screen_pass"] is False
        assert gate["symbols_with_at_least_20_positions"] >= 5
