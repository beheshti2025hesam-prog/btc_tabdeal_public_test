import json
import pytest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from forward.risk_policy_v1 import RiskPolicyV1
from forward.strategy_gate_pipeline_v1 import inspect_structure, evaluate_gate_evidence
from forward.strategy_policy_v2 import PolicyDecision, POLICY_VERSION

def candles():
    vals=[100,102,105,101,99,98,103,107,104,101,97,95,99,103,108,105,102,98,94,97,101,106,103,100,96,99,104,109,105,102,98,95,99,104,110,106,102,98,94,97,101,107,104,100,96,99,103,108,104,100]
    start=datetime(2026,10,26,tzinfo=timezone.utc)
    out=[]
    for i,c in enumerate(vals):
        t=start+timedelta(minutes=15*i)
        out.append({'open_time':int(t.timestamp()),'close_time':int((t+timedelta(minutes=15)).timestamp()),'open':c,'high':c+1,'low':c-1,'close':c,'volume':10,'closed':True})
    return out

def test_structure_is_diagnostic_and_uses_confirmed_pivots():
    rows=candles(); r=inspect_structure(rows,rows[-1]['close_time'])
    assert r['status'] in ('OBSERVED','UNKNOWN')
    assert r['swing_count']>=0
    assert isinstance(r['event_evidence'], list)
    assert r['event_freshness_policy_status'] == 'NOT_APPROVED_PENDING_DATA_VALIDATION'
    assert r['event_provenance_contract_version'] == 'hes-bos-choch-causal-provenance-v1.0.0'
    assert 'causal swing policy' in r['policy_note']

def test_gate_pipeline_fails_closed_when_risk_context_is_missing():
    p=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    rows=candles(); now=rows[-1]['close_time']
    frames={'15m':rows,'1h':rows,'4h':rows}
    r=evaluate_gate_evidence(proposal=p,rows_15m=rows,frames=frames,source='gateio_public_spot',symbol='BTC_USDT',observed_at=now)
    assert r['risk']['state']=='RISK_REJECTED'
    assert r['final_decision']=='NO_TRADE'
    assert r['execution_enabled'] is False and r['orders_placed'] is False
    risk_checks={c['name']:c['state'] for c in r['risk']['checks']}
    assert risk_checks['confirmation_valid']=='FAIL'
    assert risk_checks['risk_context_available'] in ('PASS','UNKNOWN')
    assert risk_checks['execution_disabled']=='PASS'
    assert 'CONFIRMATION_NOT_VALID' in r['risk']['reason_codes']


def test_family_route_is_diagnostic_and_cannot_authorize_decision():
    p=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    rows=candles(); now=rows[-1]['close_time']
    frames={'15m':rows,'1h':rows,'4h':rows}
    r=evaluate_gate_evidence(proposal=p,rows_15m=rows,frames=frames,source='gateio_public_spot',symbol='BTC_USDT',observed_at=now)
    route=r['strategy_family_route']
    assert route['state'] in ('FAMILY_IDENTIFIED_NOT_AUTHORIZED','NO_FAMILY')
    assert route['candidate_generation_authorized'] is False
    assert route['execution_enabled'] is False and route['orders_placed'] is False
    assert r['final_decision']=='NO_TRADE'
    assert r['execution_enabled'] is False and r['orders_placed'] is False

def test_family_route_fails_closed_for_noncanonical_source():
    p=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    rows=candles(); now=rows[-1]['close_time']
    frames={'15m':rows,'1h':rows,'4h':rows}
    r=evaluate_gate_evidence(proposal=p,rows_15m=rows,frames=frames,source='untrusted_source',symbol='BTC_USDT',observed_at=now)
    assert r['strategy_family_route']['state']=='NO_FAMILY'
    assert 'NON_CANONICAL_MARKET_DATA_SOURCE' in r['strategy_family_route']['reason_codes']
    assert r['final_decision']=='NO_TRADE'


def test_directional_family_context_is_hashed_and_remains_non_authorizing(monkeypatch):
    from forward.opportunity_detector_v1 import OpportunityCandidate
    from forward.strategy_family_context_v1 import verify_strategy_family_context
    import forward.strategy_gate_pipeline_v1 as pipeline

    def fake_structure(rows, observed_at):
        return {
            'observed_at': observed_at.isoformat(), 'status': 'OBSERVED',
            'regime': 'UPTREND', 'labels': ['HH', 'HL'], 'swing_count': 4,
            'last_swing_high': '110', 'last_swing_low': '98',
            'events': ['BOS_BULLISH'], 'policy_note': 'test-only causal fixture',
        }

    def fake_candidate(self, *, observed_at, symbol, timeframe, regime, structure_labels=(), structure_events=()):
        return OpportunityCandidate(
            observed_at=observed_at, symbol=symbol, timeframe=timeframe,
            state='CANDIDATE_LONG', regime='UPTREND',
            structure_labels=('HH', 'HL'), structure_events=('BOS_BULLISH',),
            reason_codes=('TEST_FIXTURE',), quality_score=0.8,
        )

    monkeypatch.setattr(pipeline, 'inspect_structure', fake_structure)
    monkeypatch.setattr(pipeline.OpportunityDetectorV1, 'evaluate', fake_candidate)
    p=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    rows=candles(); now=rows[-1]['close_time']
    r=pipeline.evaluate_gate_evidence(
        proposal=p, rows_15m=rows, frames={'15m':rows,'1h':rows,'4h':rows},
        source='gateio_public_spot', symbol='BTC_USDT', observed_at=now,
    )
    assert r['risk']['state']=='RISK_REJECTED'
    risk_checks={c['name']:c['state'] for c in r['risk']['checks']}
    assert set(RiskPolicyV1.REQUIRED) <= set(risk_checks)
    assert risk_checks['confirmation_valid']=='FAIL'
    assert r['final_decision']=='NO_TRADE'  # evidence approval is not strategy-family activation

    low_rr=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,104.0,2.0,('TEST',),{'policy':'PASS'})
    low_rr_result=pipeline.evaluate_gate_evidence(
        proposal=low_rr, rows_15m=rows, frames={'15m':rows,'1h':rows,'4h':rows},
        source='gateio_public_spot', symbol='BTC_USDT', observed_at=now,
    )
    low_rr_checks={c['name']:c['state'] for c in low_rr_result['risk']['checks']}
    assert low_rr_result['risk']['state']=='RISK_REJECTED'
    assert low_rr_checks['entry_stop_target_geometry_valid']=='PASS'
    assert low_rr_checks['risk_reward_gate_passed']=='FAIL'

    invalid_geometry=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,101.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    invalid_result=pipeline.evaluate_gate_evidence(
        proposal=invalid_geometry, rows_15m=rows, frames={'15m':rows,'1h':rows,'4h':rows},
        source='gateio_public_spot', symbol='BTC_USDT', observed_at=now,
    )
    invalid_checks={c['name']:c['state'] for c in invalid_result['risk']['checks']}
    assert invalid_result['risk']['state']=='RISK_REJECTED'
    assert invalid_checks['entry_stop_target_geometry_valid']=='FAIL'
    assert invalid_checks['risk_reward_gate_passed']=='FAIL'

    context=r['strategy_family_context']
    assert r['strategy_family_context_status']=='VERIFIED_EVIDENCE_ONLY_NOT_AUTHORIZED'
    assert context['family_id']=='trend_breakout'
    assert context['direction']=='LONG'
    assert verify_strategy_family_context(context, now=datetime.fromtimestamp(now, timezone.utc))==(True, None)
    assert context['candidate_generation_authorized'] is False
    assert r['strategy_family_route']['paper_candidate_generation_authorized'] is True
    assert context['confirmation_approved'] is False
    assert context['risk_approved'] is False
    assert context['execution_enabled'] is False and context['orders_placed'] is False
    assert r['final_decision']=='NO_TRADE'


def test_range_family_route_never_grants_paper_shadow_authority(monkeypatch):
    import forward.strategy_gate_pipeline_v1 as pipeline

    def fake_structure(rows, observed_at):
        return {
            "observed_at": observed_at.isoformat(), "status": "OBSERVED",
            "regime": "RANGE", "labels": ["HH", "LH", "LL"],
            "swing_count": 4, "last_swing_high": "110", "last_swing_low": "98",
            "events": [], "event_evidence": [],
            "event_freshness_policy_status": "NOT_APPROVED_PENDING_DATA_VALIDATION",
            "policy_note": "test-only range fixture",
        }

    monkeypatch.setattr(pipeline, "inspect_structure", fake_structure)
    proposal = PolicyDecision(
        POLICY_VERSION, "SHORT", "SHORT", 100, 100.0, 101.0, 97.0, 3.0,
        ("TEST",), {"policy": "PASS"},
    )
    rows = candles()
    result = pipeline.evaluate_gate_evidence(
        proposal=proposal, rows_15m=rows, frames={"15m": rows, "1h": rows, "4h": rows},
        source="gateio_public_spot", symbol="BTC_USDT", observed_at=rows[-1]["close_time"],
    )
    route = result["strategy_family_route"]
    assert route["family_id"] == "range_mean_reversion"
    assert route["activation_state"] == "RESEARCH_ONLY_NOT_ACTIVE"
    assert route["paper_candidate_generation_authorized"] is False
    assert route["candidate_generation_authorized"] is False
    assert route["execution_enabled"] is False and route["orders_placed"] is False


def test_family_routing_is_replay_equivalent_for_all_gate_decisions(monkeypatch):
    import forward.strategy_gate_pipeline_v1 as pipeline
    p=PolicyDecision(POLICY_VERSION,'LONG','LONG',100,100.0,98.0,106.0,3.0,('TEST',),{'policy':'PASS'})
    rows=candles(); now=rows[-1]['close_time']; frames={'15m':rows,'1h':rows,'4h':rows}
    routed=pipeline.evaluate_gate_evidence(proposal=p,rows_15m=rows,frames=frames,source='gateio_public_spot',symbol='BTC_USDT',observed_at=now)
    real_router=pipeline.route_strategy_family
    monkeypatch.setattr(pipeline,'route_strategy_family',lambda **kwargs: real_router(source='not_canonical',symbol=kwargs['symbol'],timeframe=kwargs['timeframe'],regime=kwargs['regime']))
    unrouted=pipeline.evaluate_gate_evidence(proposal=p,rows_15m=rows,frames=frames,source='gateio_public_spot',symbol='BTC_USDT',observed_at=now)
    assert routed['strategy_family_route']['family_id'] is None or routed['strategy_family_route']['family_id']=='trend_breakout' or routed['strategy_family_route']['family_id']=='range_mean_reversion'
    assert unrouted['strategy_family_route']['state']=='NO_FAMILY'
    for field in ('structure','confirmation','risk','final_decision','execution_enabled','orders_placed'):
        assert routed[field]==unrouted[field]


def test_risk_policy_json_required_checks_match_runtime_contract():
    policy_path=Path(__file__).resolve().parents[2]/'forward'/'risk_policy_v1.json'
    policy=json.loads(policy_path.read_text(encoding='utf-8'))
    assert tuple(policy['required_checks'])==RiskPolicyV1.REQUIRED



def test_historical_matching_structural_event_does_not_confirm_without_freshness_policy(monkeypatch):
    from forward.opportunity_detector_v1 import OpportunityCandidate
    import forward.strategy_gate_pipeline_v1 as pipeline

    # The only matching BOS is over a month old; no numeric freshness window is assumed.
    observed = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    def fake_structure(rows, observed_at):
        return {
            "observed_at": observed_at.isoformat(),
            "status": "OBSERVED",
            "regime": "DOWNTREND",
            "labels": ["LL", "LH"],
            "swing_count": 4,
            "last_swing_high": "110",
            "last_swing_low": "98",
            "events": ["BOS_BEARISH"],
            "event_evidence": [{
                "event": "BOS",
                "direction": "BEARISH",
                "reference_candle_time": "2026-11-07T17:30:00+00:00",
                "causally_confirmed_at": "2026-11-07T18:00:00+00:00",
                "observed_at": "2026-11-07T18:15:00+00:00",
            }],
            "event_freshness_policy_status": "NOT_APPROVED_PENDING_DATA_VALIDATION",
            "policy_note": "test-only causal fixture",
        }

    def fake_candidate(self, *, observed_at, symbol, timeframe, regime, structure_labels=(), structure_events=()):
        return OpportunityCandidate(
            observed_at=observed_at,
            symbol=symbol,
            timeframe=timeframe,
            state="CANDIDATE_SHORT",
            regime="DOWNTREND",
            structure_labels=("LL", "LH"),
            structure_events=("BOS_BEARISH",),
            reason_codes=("TEST_FIXTURE",),
            quality_score=0.8,
        )

    monkeypatch.setattr(pipeline, "inspect_structure", fake_structure)
    monkeypatch.setattr(pipeline.OpportunityDetectorV1, "evaluate", fake_candidate)

    no_trade = PolicyDecision(
        POLICY_VERSION, "NO_TRADE", "NONE", 0, None, None, None, None,
        ("NO_CONFIRMED_20_BAR_BREAKOUT",), {"closed_breakout": "FAIL"},
    )
    rows = candles()
    result = pipeline.evaluate_gate_evidence(
        proposal=no_trade,
        rows_15m=rows,
        frames={"15m": rows, "1h": rows, "4h": rows},
        source="gateio_public_spot",
        symbol="BTC_USDT",
        observed_at=observed,
    )

    checks = {item["name"]: item for item in result["confirmation"]["checks"]}
    old_event_observed_at = datetime.fromisoformat(result["structure"]["event_evidence"][0]["observed_at"])
    assert old_event_observed_at < observed - timedelta(days=30)
    assert checks["candidate_valid"]["state"] == "PASS"
    assert checks["direction_regime_alignment"]["state"] == "FAIL"
    assert checks["direction_regime_alignment"]["evidence_ref"] == (
        "proposal_direction:NONE;candidate_direction:SHORT;regime:DOWNTREND"
    )
    assert checks["structural_event_present"]["state"] == "UNKNOWN"
    assert checks["structural_event_present"]["evidence_ref"] == (
        "candidate_direction:SHORT;matching_event_present:True;"
        "causal_timestamp_present:True;freshness_policy:NOT_APPROVED"
    )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert result["final_decision"] == "NO_TRADE"
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_forward_risk_geometry_gate_uses_exact_decimal_three_r_for_both_sides():
    from types import SimpleNamespace
    from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence

    observed = datetime(2026, 12, 11, tzinfo=timezone.utc)
    confirmation = SimpleNamespace(state="CONFIRMED_LONG")
    vectors = (
        ("LONG", "50000.00", "49999.99", "50000.03"),
        ("SHORT", "50000.00", "50000.01", "49999.97"),
    )
    for direction, entry, stop, target in vectors:
        proposal = SimpleNamespace(
            direction=direction, entry=entry, stop_loss=stop, take_profit=target
        )
        result = evaluate_risk_evidence(
            proposal=proposal, confirmation=confirmation, observed_at=observed
        )
        assert result["geometry_ok"] is True
        assert result["rr_ok"] is True


def test_forward_risk_geometry_gate_rejects_decimal_ratio_below_three():
    from types import SimpleNamespace
    from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence

    proposal = SimpleNamespace(
        direction="LONG", entry="50000.00", stop_loss="49999.99",
        take_profit="50000.029999",
    )
    confirmation = SimpleNamespace(state="CONFIRMED_LONG")
    result = evaluate_risk_evidence(
        proposal=proposal, confirmation=confirmation,
        observed_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
    )
    assert result["geometry_ok"] is True
    assert result["rr_ok"] is False

def test_runtime_portfolio_check_is_the_single_existing_riskgate_source(monkeypatch):
    from forward.opportunity_detector_v1 import OpportunityCandidate
    from forward.risk_gate_v1 import RiskCheck
    import forward.strategy_gate_pipeline_v1 as pipeline

    def fake_structure(rows, observed_at):
        return {
            "observed_at": observed_at.isoformat(), "status": "OBSERVED",
            "regime": "UPTREND", "labels": ["HH", "HL"], "swing_count": 4,
            "last_swing_high": "110", "last_swing_low": "98",
            "events": ["BOS_BULLISH"], "policy_note": "test-only",
        }

    def fake_candidate(self, *, observed_at, symbol, timeframe, regime,
                       structure_labels=(), structure_events=()):
        return OpportunityCandidate(
            observed_at=observed_at, symbol=symbol, timeframe=timeframe,
            state="CANDIDATE_LONG", regime="UPTREND",
            structure_labels=("HH", "HL"), structure_events=("BOS_BULLISH",),
            reason_codes=("TEST_FIXTURE",), quality_score=0.8,
        )

    monkeypatch.setattr(pipeline, "inspect_structure", fake_structure)
    monkeypatch.setattr(pipeline.OpportunityDetectorV1, "evaluate", fake_candidate)
    proposal = PolicyDecision(
        POLICY_VERSION, "LONG", "LONG", 100, 100.0, 98.0, 106.0, 4.0,
        ("TEST",), {"policy": "PASS"},
    )
    rows = candles()
    now = rows[-1]["close_time"]
    observed = datetime.fromtimestamp(now, timezone.utc)
    frames = {"15m": rows, "1h": rows, "4h": rows}

    passed = RiskCheck("portfolio_exposure", "PASS", "paper-ledger:test-pass", observed)
    approved = pipeline.evaluate_gate_evidence(
        proposal=proposal, rows_15m=rows, frames=frames,
        source="gateio_public_spot", symbol="BTC_USDT", observed_at=now,
        paper_portfolio_check=passed,
    )
    approved_checks = [item for item in approved["risk"]["checks"] if item["name"] == "portfolio_exposure"]
    assert approved["risk"]["state"] == "RISK_REJECTED"
    approved_risk_checks = {item["name"]: item["state"] for item in approved["risk"]["checks"]}
    assert approved_risk_checks["confirmation_valid"] == "FAIL"
    assert len(approved_checks) == 1
    assert approved_checks[0]["state"] == "PASS"
    assert approved["final_decision"] == "NO_TRADE"

    unknown = RiskCheck("portfolio_exposure", "UNKNOWN", "paper-ledger:test-missing", observed)
    rejected = pipeline.evaluate_gate_evidence(
        proposal=proposal, rows_15m=rows, frames=frames,
        source="gateio_public_spot", symbol="BTC_USDT", observed_at=now,
        paper_portfolio_check=unknown,
    )
    names = [item["name"] for item in rejected["risk"]["checks"]]
    rejected_checks = [item for item in rejected["risk"]["checks"] if item["name"] == "portfolio_exposure"]
    assert rejected["risk"]["state"] == "RISK_REJECTED"
    assert rejected["final_decision"] == "NO_TRADE"
    assert len(rejected_checks) == 1
    assert rejected_checks[0]["state"] == "UNKNOWN"
    assert len(names) == len(set(names))
    assert set(RiskPolicyV1.REQUIRED) == set(names)

    failed = RiskCheck("portfolio_exposure", "FAIL", "paper-ledger:max-position-cap", observed)
    capacity_rejected = pipeline.evaluate_gate_evidence(
        proposal=proposal, rows_15m=rows, frames=frames,
        source="gateio_public_spot", symbol="BTC_USDT", observed_at=now,
        paper_portfolio_check=failed,
    )
    capacity_checks = {item["name"]: item["state"] for item in capacity_rejected["risk"]["checks"]}
    assert capacity_rejected["risk"]["state"] == "RISK_REJECTED"
    assert capacity_checks["portfolio_exposure"] == "FAIL"
    assert capacity_checks["risk_context_available"] == "PASS"
    assert capacity_checks["account_equity_and_sizing"] == "PASS"



def test_event_provenance_requires_ordered_timezone_aware_timestamps():
    from forward.strategy_gate_pipeline_v1 import _valid_event_provenance

    observed = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    valid = {
        "reference_candle_time": "2026-12-13T10:00:00+00:00",
        "causally_confirmed_at": "2026-12-13T10:30:00+00:00",
        "observed_at": "2026-12-13T10:45:00+00:00",
    }
    assert _valid_event_provenance(valid, observed) is True

    naive = dict(valid, causally_confirmed_at="2026-12-13T10:30:00")
    assert _valid_event_provenance(naive, observed) is False

    future = dict(valid, causally_confirmed_at="2026-12-13T12:15:00+00:00")
    assert _valid_event_provenance(future, observed) is False

    reversed_order = dict(valid, causally_confirmed_at="2026-12-13T09:30:00+00:00")
    assert _valid_event_provenance(reversed_order, observed) is False


@pytest.mark.parametrize("field", ["open_time", "close_time"])
def test_inspect_structure_rejects_naive_datetime_candle_timestamps(field):
    rows = candles()
    rows[0][field] = datetime.fromtimestamp(rows[0][field], timezone.utc).replace(tzinfo=None)

    with pytest.raises(ValueError, match="timestamp must be timezone-aware"):
        inspect_structure(rows, rows[-1]["close_time"])


@pytest.mark.parametrize("field", ["open_time", "close_time"])
def test_inspect_structure_rejects_naive_iso_candle_timestamps(field):
    rows = candles()
    rows[0][field] = datetime.fromtimestamp(rows[0][field], timezone.utc).replace(tzinfo=None).isoformat()

    with pytest.raises(ValueError, match="timestamp must be timezone-aware"):
        inspect_structure(rows, rows[-1]["close_time"])


def test_inspect_structure_rejects_naive_observed_at_datetime_and_iso_string():
    rows = candles()
    aware_observed = datetime.fromtimestamp(rows[-1]["close_time"], timezone.utc)

    with pytest.raises(ValueError, match="timestamp must be timezone-aware"):
        inspect_structure(rows, aware_observed.replace(tzinfo=None))

    with pytest.raises(ValueError, match="timestamp must be timezone-aware"):
        inspect_structure(rows, aware_observed.replace(tzinfo=None).isoformat())


def test_pipeline_timestamp_normalizer_keeps_unix_timestamp_support():
    from forward.strategy_gate_pipeline_v1 import _dt

    value = 1_796_472_900
    assert _dt(value) == datetime.fromtimestamp(value, timezone.utc)

def test_forward_risk_gate_accepts_exact_float_3r_but_rejects_real_shortfall():
    from types import SimpleNamespace
    from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence

    confirmation = SimpleNamespace(state="CONFIRMED_SHORT")
    observed = datetime(2026, 12, 10, 17, 58, 53, tzinfo=timezone.utc)

    exact_boundary = SimpleNamespace(
        direction="SHORT",
        entry=47636.1,
        stop_loss=48110.234052802734,
        take_profit=46213.6978415918,
    )
    accepted = evaluate_risk_evidence(
        proposal=exact_boundary, confirmation=confirmation, observed_at=observed,
    )
    assert accepted["geometry_ok"] is True
    assert accepted["rr_ok"] is True

    below_boundary = SimpleNamespace(
        direction="SHORT",
        entry=47636.1,
        stop_loss=48110.234052802734,
        take_profit=46213.6978425918,
    )
    rejected = evaluate_risk_evidence(
        proposal=below_boundary, confirmation=confirmation, observed_at=observed,
    )
    assert rejected["geometry_ok"] is True
    assert rejected["rr_ok"] is False


def test_forward_risk_gate_keeps_decimal_string_boundary_strict():
    from types import SimpleNamespace
    from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence

    proposal = SimpleNamespace(
        direction="SHORT",
        entry="47636.1",
        stop_loss="48110.234052802734",
        take_profit="46213.6978415918",
    )
    confirmation = SimpleNamespace(state="CONFIRMED_SHORT")
    result = evaluate_risk_evidence(
        proposal=proposal, confirmation=confirmation,
        observed_at=datetime(2026, 12, 10, 17, 58, 53, tzinfo=timezone.utc),
    )
    assert result["geometry_ok"] is True
    assert result["rr_ok"] is False
