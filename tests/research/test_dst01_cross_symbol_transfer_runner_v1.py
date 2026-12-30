from scripts.run_dst01_cross_symbol_transfer_v1 import _summary, _split_trade_sets, UNIVERSE, MONTHS


def trade(symbol, timestamp, direction, gross, net):
    return {
        "symbol": symbol, "entry_time": timestamp, "direction": direction,
        "gross_r": gross, "net_r_by_cost_bps": {"20": net, "32": net, "40": net, "50": net},
    }


def test_transfer_universe_is_fixed_and_excludes_btc():
    assert len(UNIVERSE) == 14
    assert "BTC_USDT" not in UNIVERSE
    assert len(MONTHS) == 24
    assert MONTHS[0] == "202301" and MONTHS[-1] == "202412"


def test_summary_is_deterministic_and_reports_zero_trade_state():
    empty = _summary([], 32, tuple(f"2023-{m:02d}" for m in range(1, 13)), 1)
    assert empty["n"] == 0
    assert empty["mean_net_r"] is None
    assert empty["month_block_bootstrap_95_ci"] is None


def test_month_cluster_bootstrap_is_deterministic():
    import datetime
    trades = []
    for month in range(1, 13):
        stamp = int(datetime.datetime(2023, month, 15, tzinfo=datetime.timezone.utc).timestamp())
        trades.append(trade("ETH_USDT", stamp, "LONG" if month % 2 else "SHORT", 0.6, 0.4))
    months = tuple(f"2023-{m:02d}" for m in range(1, 13))
    first = _summary(trades, 32, months, 99)
    second = _summary(trades, 32, months, 99)
    assert first == second
    assert first["n"] == 12
    assert first["active_months"] == 12
    assert first["month_block_bootstrap_95_ci"] is not None


def test_sparse_month_bootstrap_uses_actual_valid_replication_count():
    import datetime
    trades = []
    for month in (1, 2, 3):
        stamp = int(datetime.datetime(2023, month, 15, tzinfo=datetime.timezone.utc).timestamp())
        trades.append(trade("ETH_USDT", stamp, "LONG", 0.6, 0.4))
    months = tuple(f"2023-{m:02d}" for m in range(1, 13))
    result = _summary(trades, 32, months, 99)
    assert result["n"] == 3
    assert result["month_block_bootstrap_95_ci"] is not None


def test_pooled_scope_contains_both_canonical_split_cohorts():
    dev = trade("ETH_USDT", 1672531200, "LONG", 0.6, 0.4)
    dev["split_id"] = "DEVELOPMENT_2023"
    exp = trade("BNB_USDT", 1704067200, "SHORT", 0.5, 0.3)
    exp["split_id"] = "EXPLORATORY_2024"
    cohorts = _split_trade_sets([dev, exp])
    assert len(cohorts["DEVELOPMENT_2023"]) == 1
    assert len(cohorts["EXPLORATORY_2024"]) == 1
    assert len(cohorts["ALL_2023_2024"]) == 2
    assert {item["split_id"] for item in cohorts["ALL_2023_2024"]} == {"DEVELOPMENT_2023", "EXPLORATORY_2024"}
