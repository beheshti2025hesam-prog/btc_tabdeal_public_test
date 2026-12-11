from pathlib import Path


def test_mother_dashboard_contains_read_only_paper_portfolio_panel():
    html_source = Path("web/dashboard.py").read_text(encoding="utf-8")
    script_source = Path("web/static/dashboard.js").read_text(encoding="utf-8")
    view_source = Path("web/mother_runtime_dashboard_view.py").read_text(encoding="utf-8")

    assert 'id="motherPaperPortfolio"' in html_source
    assert "j.paper_lifecycle_runtime" in script_source
    assert "realized_pnl" in script_source
    assert "unrealized_pnl" in script_source
    assert "open_positions" in script_source
    assert "Positions unavailable (not verified)" in script_source
    assert "ps.status==='VERIFIED'" in script_source
    assert "max_entries_per_utc_day" in script_source
    assert "_read_paper_lifecycle_runtime_summary" in view_source
    assert "strategy_policy_v2_eval_report.json" in view_source
    assert "execution_enabled" in view_source
    assert "orders_placed" in view_source
