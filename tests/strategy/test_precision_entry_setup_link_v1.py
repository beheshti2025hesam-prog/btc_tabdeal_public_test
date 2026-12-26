from forward.precision_entry_setup_link_v1 import resolve_precision_setup_context
from forward.strategy_entry_context_v1 import build_entry_context


NOW = 1_800_003_600
RUN = {
    "run_id": "HESV2-test-run-0001",
    "code_release_id": "release-test",
    "run_manifest_sha256": "b" * 64,
}


def gate(direction="LONG", regime="UPTREND"):
    return {
        "risk": {"state": "RISK_APPROVED"},
        "confirmation": {"state": "CONFIRMED_" + direction},
        "structure": {"status": "OBSERVED", "regime": regime},
        "strategy_run_provenance": dict(RUN),
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "final_decision": "NO_TRADE",
    }


def fixture(direction="LONG", regime="UPTREND"):
    source_gate = gate(direction, regime)
    context = build_entry_context(
        source="gateio_public_spot", symbol="BTC_USDT",
        candidate_time=NOW, policy_version="test-policy-v1",
        direction=direction, entry=100.0,
        stop=99.0 if direction == "LONG" else 101.0,
        target=103.0 if direction == "LONG" else 97.0,
        gate_evidence=source_gate,
    )
    source_gate["entry_context"] = context
    row = {
        "candidate_event_id": f"hes-v2-candidate-BTC_USDT-15m-{NOW}",
        "candidate_time": NOW, "source": "gateio_public_spot",
        "symbol": "BTC_USDT", "preapproval_paper_eligible": True,
        "final_gate_decision": "NO_TRADE",
        "entry_context": context, "gate_evidence": source_gate,
    }
    view = {
        "closed_15m_candle_time": NOW,
        "latest_gate_evidence": gate(direction, regime),
    }
    return row, view, context


def test_exact_immutable_setup_context_is_linked_even_if_dashboard_context_is_absent():
    row, view, context = fixture()
    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result == context
    assert reason == "EXACT_IMMUTABLE_15M_SETUP_LINKED"


def test_context_hash_mismatch_is_rejected():
    row, view, _ = fixture()
    row["entry_context"] = dict(row["entry_context"], target_price=104.0)
    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason.startswith("IMMUTABLE_15M_SETUP_CONTEXT_INVALID:")


def test_setup_from_another_15m_candle_is_not_reused():
    row, view, _ = fixture()
    view["closed_15m_candle_time"] = NOW + 900
    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason == "IMMUTABLE_15M_SETUP_NOT_FOUND"


def test_current_risk_confirmation_and_structure_gates_still_veto():
    for path, value, expected in [
        ("risk", "RISK_REJECTED", "CURRENT_RISK_GATE_NOT_APPROVED"),
        ("confirmation", "UNCONFIRMED", "CURRENT_CONFIRMATION_NOT_VALID"),
        ("structure", "RANGE", "CURRENT_STRUCTURE_NOT_ALIGNED"),
    ]:
        row, view, _ = fixture()
        if path == "structure":
            view["latest_gate_evidence"][path]["regime"] = value
        else:
            view["latest_gate_evidence"][path]["state"] = value
        result, reason = resolve_precision_setup_context(
            setup_rows=[row], strategy_view=view, now_s=NOW + 60
        )
        assert result is None
        assert reason == expected


def test_evaluator_run_change_invalidates_old_setup_context():
    row, view, _ = fixture()
    view["latest_gate_evidence"]["strategy_run_provenance"]["run_id"] = "HESV2-new-run"
    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason == "STRATEGY_RUN_PROVENANCE_MISMATCH"


def test_ambiguous_same_candle_setup_rows_fail_closed():
    row, view, _ = fixture()
    duplicate = dict(row)
    result, reason = resolve_precision_setup_context(
        setup_rows=[row, duplicate], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason == "AMBIGUOUS_IMMUTABLE_15M_SETUP"


def test_final_policy_gate_must_remain_closed_for_preapproval_context():
    row, view, _ = fixture()
    row["final_gate_decision"] = "LONG"
    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason == "FINAL_POLICY_GATE_NOT_CLOSED"


def test_family_paper_projection_at_same_candle_is_not_an_ambiguous_precision_setup():
    row, view, context = fixture()
    family_projection = {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "candidate_event_id": "family-paper:mother-lane-001",
        "candidate_time": NOW,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "preapproval_paper_eligible": True,
        "final_gate_decision": "NO_TRADE",
        "family_candidate_origin": "MOTHER_STRATEGY_FAMILY_PAPER_LANE",
        "entry_context": {
            "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
            "fill_model": "15M_CLOSED_REFERENCE_NOT_EXECUTION_FILL",
        },
        "gate_evidence": {"confirmation": {"state": "CONFIRMED_LONG"}},
    }
    result, reason = resolve_precision_setup_context(
        setup_rows=[family_projection, row], strategy_view=view, now_s=NOW + 60
    )
    assert result == context
    assert reason == "EXACT_IMMUTABLE_15M_SETUP_LINKED"


def test_family_paper_projection_alone_cannot_authorize_precision_setup():
    _, view, _ = fixture()
    family_projection = {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "candidate_event_id": "family-paper:mother-lane-002",
        "candidate_time": NOW,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "preapproval_paper_eligible": True,
        "final_gate_decision": "NO_TRADE",
        "family_candidate_origin": "MOTHER_STRATEGY_FAMILY_PAPER_LANE",
        "entry_context": {"entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL"},
        "gate_evidence": {"confirmation": {"state": "CONFIRMED_LONG"}},
    }
    result, reason = resolve_precision_setup_context(
        setup_rows=[family_projection], strategy_view=view, now_s=NOW + 60
    )
    assert result is None
    assert reason == "IMMUTABLE_15M_SETUP_NOT_FOUND"


def test_mutable_dashboard_gate_digest_drift_keeps_original_immutable_context():
    row, view, context = fixture()
    original_context_digest = context["evidence_sha256"]
    original_gate_digest = context["gate_evidence_sha256"]

    # Re-evaluating the same 15m candle changes the dashboard's current gate
    # payload and therefore the context it would build from that mutable view.
    # Keep direction, risk, confirmation, structure and run provenance valid:
    # this is digest drift, not a genuine gate veto or a new strategy run.
    dashboard_gate = gate()
    dashboard_gate["dynamic_poll_snapshot"] = {
        "poll_sequence": 2,
        "report_observed_at": "2026-11-16T06:01:00+00:00",
    }
    dashboard_context = build_entry_context(
        source="gateio_public_spot", symbol="BTC_USDT",
        candidate_time=NOW, policy_version="test-policy-v1",
        direction="LONG", entry=100.0, stop=99.0, target=103.0,
        gate_evidence=dashboard_gate,
    )
    assert dashboard_context["gate_evidence_sha256"] != original_gate_digest
    assert dashboard_context["evidence_sha256"] != original_context_digest

    # Model the historical dashboard projection consumed by the old worker.
    # The resolver must ignore this mutable projection and return only the
    # independently verified context attached to the canonical 15m ledger row.
    view["latest_gate_evidence"] = dashboard_gate
    view["paper_setup"] = {"context": dashboard_context}

    result, reason = resolve_precision_setup_context(
        setup_rows=[row], strategy_view=view, now_s=NOW + 60
    )
    assert result == context
    assert result["evidence_sha256"] == original_context_digest
    assert result["gate_evidence_sha256"] == original_gate_digest
    assert reason == "EXACT_IMMUTABLE_15M_SETUP_LINKED"



def test_real_1m_worker_emits_event_and_candidate_with_canonical_digest_after_dashboard_drift(tmp_path):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import patch

    from scripts import run_precision_entry_journal_v1 as worker

    row, view, canonical_context = fixture()
    dashboard_gate = gate()
    dashboard_gate["dynamic_poll_snapshot"] = {
        "poll_sequence": 2,
        "report_observed_at": "2026-11-16T06:01:00+00:00",
    }
    dashboard_context = build_entry_context(
        source="gateio_public_spot", symbol="BTC_USDT",
        candidate_time=NOW, policy_version="test-policy-v1",
        direction="LONG", entry=100.0, stop=99.0, target=103.0,
        gate_evidence=dashboard_gate,
    )
    assert dashboard_context["gate_evidence_sha256"] != canonical_context["gate_evidence_sha256"]
    assert dashboard_context["evidence_sha256"] != canonical_context["evidence_sha256"]

    # Recreate the historical dashboard projection: same setup/run and valid
    # gates, but the mutable latest gate payload now carries a different digest.
    strategy = {
        **view,
        "latest_gate_evidence": dashboard_gate,
        "paper_setup": {
            "validated": True,
            "direction": "LONG",
            "context": dashboard_context,
        },
    }

    # Closed, gap-free 1m candles make the real precision engine return READY.
    bars = []
    start = NOW + 60 - 60 * 60
    for index in range(59):
        open_price = 99.50 + index * 0.007
        close_price = open_price + 0.002
        bars.append({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "1m",
            "open_time": start + index * 60,
            "close_time": start + (index + 1) * 60,
            "open": str(open_price),
            "high": str(close_price + 0.003),
            "low": str(open_price - 0.003),
            "close": str(close_price),
            "volume": "10",
            "quote_volume": "1000",
            "closed": True,
        })
    last_open = 99.94
    bars.append({
        "schema": "hes_global_candle_v1",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "1m",
        "open_time": start + 59 * 60,
        "close_time": start + 60 * 60,
        "open": str(last_open),
        "high": "99.98",
        "low": "99.93",
        "close": "99.97",
        "volume": "20",
        "quote_volume": "2000",
        "closed": True,
    })
    current = datetime.fromtimestamp(NOW + 60, timezone.utc)
    appended = []
    data_dir = tmp_path / "data" / "forward"

    with (
        patch.object(worker, "DATA_ROOT", tmp_path),
        patch.object(worker, "DATA", data_dir),
        patch.object(worker, "EVENTS", SimpleNamespace(path=data_dir / "precision_entry_events_v1.jsonl")),
        patch.object(worker, "CANDIDATES", SimpleNamespace(path=data_dir / "precision_entry_candidates_v1.jsonl")),
        patch.object(worker, "OUTCOMES", SimpleNamespace(path=data_dir / "precision_entry_outcomes_v1.jsonl")),
        patch.object(worker, "read_closed_candles", return_value=bars),
        patch.object(worker, "read_strategy_v2_dashboard", return_value=strategy),
        patch.object(
            worker, "_read_jsonl",
            side_effect=lambda path: [row] if path.name == "strategy_policy_v2_eval_candidates.jsonl" else [],
        ),
        patch.object(worker, "append_immutable_event", side_effect=lambda _journal, record: appended.append(dict(record)) or True),
        patch.object(worker, "_atomic_report"),
    ):
        report = worker.run_cycle(now=current)

    assert report["setup_context_link_status"] == "EXACT_IMMUTABLE_15M_SETUP_LINKED"
    assert report["latest_engine_state"] == "READY"
    assert len(appended) == 2
    event, candidate = appended
    for emitted in (event, candidate):
        assert emitted["setup_context_sha256"] == canonical_context["evidence_sha256"]
        assert emitted["setup_context"]["evidence_sha256"] == canonical_context["evidence_sha256"]
        assert emitted["setup_context_sha256"] != dashboard_context["evidence_sha256"]
        assert emitted["execution_enabled"] is False
        assert emitted["orders_placed"] is False
    assert event["schema"] == "hes_precision_entry_event_v1"
    assert candidate["schema"] == "hes_precision_entry_paper_candidate_v1"
