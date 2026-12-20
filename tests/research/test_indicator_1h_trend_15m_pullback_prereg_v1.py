import json
from pathlib import Path
ROOT=Path(__file__).parents[2]
def test_preregistration_is_fixed_and_safe():
 d=json.loads((ROOT/"reports/research/INDICATOR_1H_TREND_15M_PULLBACK_PREREG_V1_2026-12-20.json").read_text())
 assert d["status"]=="PREREGISTERED_BEFORE_SCORING"
 assert d["holdout_2025"]=="Do not read, feature, score, or inspect until the rule is frozen and all preconditions pass"
 assert d["signal"]["target"]=="3R from entry."
 assert d["safety"]["orders_placed"] is False
