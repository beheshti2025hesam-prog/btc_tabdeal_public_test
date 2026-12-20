import json
from pathlib import Path
def test_entry_filter_replication_report_is_research_only_and_rejects_promotion():
 p=Path(__file__).parents[2]/"reports/research/INDICATOR_ENTRY_FILTER_REPLICATION_V1_2026-12-20.json"
 d=json.loads(p.read_text())
 assert d["status"]=="RESEARCH_ONLY_2025_UNTOUCHED"
 assert d["holdout_2025"]=="NOT READ, NOT FEATURED, NOT SCORED"
 assert d["safety"]["strategy_modified"] is False
 assert d["safety"]["orders_placed"] is False
 for family in ("trend_confirmation","momentum_breakout"):
  for split in ("DEV_2021_2023","VALIDATION_2024"):
   x=d["results"][family]["splits"][split]["filtered"]
   assert x["n"]>=100
   assert x["mean_net_r"]<0
   assert x["net_profit_factor"]<1


def test_simplification_report_uses_tabdeal_professional_leverage_stress_costs():
 p=Path(__file__).parents[2]/"reports/research/INDICATOR_SIMPLIFICATION_ABLATION_V1_2026-12-20.json"
 d=json.loads(p.read_text())
 c=d["cost_model"]
 assert c["instrument_type"]=="PERPETUAL"
 assert c["execution_venue"]=="TABDEAL"
 assert c["fee_bps_per_side"]==11
 assert c["slippage_bps_per_side"]==5
 assert c["round_trip_bps"]==32
