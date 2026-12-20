import json
from pathlib import Path
ROOT=Path(__file__).parents[2]
def read(name):return json.loads((ROOT/"reports/research"/name).read_text())
def test_entry_timing_study_is_research_only_and_2025_locked():
 names=["INDICATOR_ENTRY_TIMING_DIAGNOSTIC_V1_2026-12-20.json","INDICATOR_ENTRY_FILTER_REPLICATION_V1_2026-12-20.json","INDICATOR_BREAKOUT_RETEST_ENTRY_EXPERIMENT_V1_2026-12-20.json","INDICATOR_TREND_EMA_PULLBACK_ENTRY_EXPERIMENT_V1_2026-12-20.json"]
 for name in names:
  d=read(name)
  assert "2025" in d.get("status","") or d.get("holdout_2025")=="NOT READ, NOT FEATURED, NOT SCORED"
  assert d["safety"]["research_only"] is True
  assert d["safety"]["orders_placed"] is False
  assert d["safety"]["risk_gate_bypassed"] is False
def test_no_entry_variant_is_accepted():
 f=read("INDICATOR_ENTRY_FILTER_REPLICATION_V1_2026-12-20.json")
 for family in f["results"].values():
  for split in family["splits"].values():
   assert split["filtered"]["mean_net_r"]<0
   assert split["filtered"]["net_profit_factor"]<1
 for name in ["INDICATOR_BREAKOUT_RETEST_ENTRY_EXPERIMENT_V1_2026-12-20.json","INDICATOR_TREND_EMA_PULLBACK_ENTRY_EXPERIMENT_V1_2026-12-20.json"]:
  d=read(name)
  for split in d["results"].values():
   assert split["delayed_entry_model"]["mean_net_r"]<0
   assert split["delayed_entry_model"]["net_profit_factor"]<1
