import json
from pathlib import Path
ROOT=Path(__file__).parents[2]
def test_preregistered_1h_15m_rule_is_rejected_if_net_edge_fails():
 d=json.loads((ROOT/"reports/research/INDICATOR_1H_TREND_15M_PULLBACK_RESULTS_V1_2026-12-20.json").read_text())
 assert d["status"]=="RESEARCH_ONLY_2025_UNTOUCHED"
 assert d["holdout_2025"]=="NOT READ, NOT FEATURED, NOT SCORED"
 assert d["safety"]["orders_placed"] is False
 for split in ("DEV_2021_2023","EXPLORATORY_2024"):
  x=d["results"][split]["new_rule"]
  assert x["n"]>=100
  assert x["directions"]["LONG"]>=100
  assert x["directions"]["SHORT"]>=100
  assert x["mean_net_r"]<0
  assert x["net_profit_factor"]<1
  assert x["fee_only_20bps_theoretical_lower_bound"]["mean_net_r"]<0
