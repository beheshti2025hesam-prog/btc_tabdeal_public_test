import json
from pathlib import Path
from forward.strategy_entry_context_v1 import build_entry_context, verify_entry_context

NOW=1_800_003_600

def evidence(direction="LONG",regime=None):
    return {"risk":{"state":"RISK_APPROVED"},
            "confirmation":{"state":"CONFIRMED_"+direction},
            "structure":{"status":"OBSERVED","regime":regime or ("UPTREND" if direction=="LONG" else "DOWNTREND")},
            "source":"gateio_public_spot","symbol":"BTC_USDT","timeframe":"15m","final_decision":"NO_TRADE"}

def context(direction="LONG",gate=None):
    gate=gate or evidence(direction)
    return build_entry_context(source="gateio_public_spot",symbol="BTC_USDT",candidate_time=NOW,
        policy_version="test-policy-v1",direction=direction,entry=100.0,
        stop=99.0 if direction=="LONG" else 101.0,
        target=103.0 if direction=="LONG" else 97.0,gate_evidence=gate)

def test_valid_context_is_provenance_bound_and_time_limited():
    gate=evidence(); ctx=context(gate=gate)
    assert ctx["planned_entry_price"] == 100.0
    assert ctx["entry_zone_policy"] == "FAVORABLE_SIDE_RISK_FRACTION_V1"
    assert ctx["entry_zone_fraction_of_risk"] == 0.25
    assert ctx["entry_zone_low"] == 99.75
    assert ctx["entry_zone_high"] == 100.0
    assert verify_entry_context(ctx,gate_evidence=gate,now_s=NOW,expected_direction="LONG")== (True,None)
    assert verify_entry_context(ctx,gate_evidence=gate,now_s=NOW+900,expected_direction="LONG")== (True,None)

def test_expired_context_is_rejected():
    gate=evidence(); ctx=context(gate=gate)
    ok,reason=verify_entry_context(ctx,gate_evidence=gate,now_s=NOW+901)
    assert not ok and reason=="ENTRY_CONTEXT_EXPIRED_OR_FUTURE"

def test_context_tampering_is_rejected():
    gate=evidence(); ctx=context(gate=gate); ctx["target_price"]=104.0
    ok,reason=verify_entry_context(ctx,gate_evidence=gate,now_s=NOW)
    assert not ok and reason=="ENTRY_CONTEXT_DIGEST_MISMATCH"

def test_gate_evidence_mismatch_is_rejected():
    gate=evidence(); ctx=context(gate=gate); changed=evidence(); changed["structure"]["regime"]="DOWNTREND"
    ok,reason=verify_entry_context(ctx,gate_evidence=changed,now_s=NOW)
    assert not ok and reason=="ENTRY_CONTEXT_GATE_EVIDENCE_MISMATCH"

def test_risk_or_confirmation_not_approved_cannot_build_context():
    gate=evidence(); gate["risk"]["state"]="RISK_REJECTED"
    try: context(gate=gate)
    except ValueError as exc: assert str(exc)=="ENTRY_CONTEXT_RISK_NOT_APPROVED"
    else: raise AssertionError("risk rejected context must not be built")

def test_wrong_structure_direction_cannot_build_context():
    gate=evidence("LONG","DOWNTREND")
    try: context("LONG",gate)
    except ValueError as exc: assert str(exc)=="ENTRY_CONTEXT_STRUCTURE_DIRECTION_MISMATCH"
    else: raise AssertionError("contradictory structure context must not be built")


def test_short_context_zone_is_only_on_the_favorable_side():
    ctx=context("SHORT")
    assert ctx["entry_zone_low"] == 100.0
    assert ctx["entry_zone_high"] == 100.25
    assert verify_entry_context(ctx,now_s=NOW,expected_direction="SHORT") == (True,None)


def test_entry_zone_policy_tampering_is_rejected():
    ctx=context();ctx["entry_zone_high"]=100.1
    ok,reason=verify_entry_context(ctx,now_s=NOW)
    assert not ok and reason=="ENTRY_CONTEXT_DIGEST_MISMATCH"


def test_precision_entry_zone_policy_is_locked_and_advisory_only():
    lock=json.loads((Path(__file__).resolve().parents[2]/"forward"/"strategy_lock_v2_20261026.json").read_text())
    policy=lock["precision_entry"]
    assert policy["entry_zone_policy"]=="FAVORABLE_SIDE_RISK_FRACTION_V1"
    assert policy["entry_zone_fraction_of_risk"]==0.25
    assert policy["minimum_reward_to_risk"]==3.0
    assert policy["authority"]=="ADVISORY_ONLY"
    assert policy["execution_enabled"] is False
    assert policy["orders_placed"] is False


def test_entry_context_carries_exact_evaluator_run_manifest():
    gate=evidence()
    gate["strategy_run_provenance"]={
        "run_id":"HESV2-test-run-0001",
        "service_name":"strategy_policy_v2_forward_evaluator",
        "code_release_id":"release-test",
        "run_manifest_sha256":"b"*64,
    }
    ctx=context(gate=gate)
    assert ctx["strategy_run_provenance"]["run_id"]=="HESV2-test-run-0001"
    assert ctx["strategy_run_provenance"]["run_manifest_sha256"]=="b"*64
    assert verify_entry_context(ctx,gate_evidence=gate,now_s=NOW,expected_direction="LONG")== (True,None)

def test_invalid_evaluator_run_manifest_reference_is_rejected():
    gate=evidence()
    gate["strategy_run_provenance"]={"run_id":"not-a-run","code_release_id":"release-test","run_manifest_sha256":"x"}
    try:
        context(gate=gate)
    except ValueError as exc:
        assert str(exc)=="ENTRY_CONTEXT_RUN_PROVENANCE_INVALID"
    else:
        raise AssertionError("invalid run provenance must not enter the setup context")


def test_decimal_exact_three_r_context_is_accepted_for_both_directions():
    for direction, stop, target in (
        ("LONG", "49999.99", "50000.03"),
        ("SHORT", "50000.01", "49999.97"),
    ):
        gate = evidence(direction)
        ctx = build_entry_context(
            source="gateio_public_spot", symbol="BTC_USDT", candidate_time=NOW,
            policy_version="decimal-boundary-test", direction=direction,
            entry="50000.00", stop=stop, target=target, gate_evidence=gate,
        )
        assert ctx["planned_rr"] == 3.0
        assert verify_entry_context(
            ctx, gate_evidence=gate, now_s=NOW, expected_direction=direction
        ) == (True, None)


def test_decimal_just_below_three_r_context_is_rejected():
    gate = evidence("LONG")
    try:
        build_entry_context(
            source="gateio_public_spot", symbol="BTC_USDT", candidate_time=NOW,
            policy_version="decimal-boundary-test", direction="LONG",
            entry="50000.00", stop="49999.99", target="50000.029999",
            gate_evidence=gate,
        )
    except ValueError as exc:
        assert str(exc) == "ENTRY_CONTEXT_RR_BELOW_MINIMUM"
    else:
        raise AssertionError("sub-3R geometry must remain rejected")


def test_decimal_exact_three_r_context_rejects_bool_and_non_finite_values():
    for bad in (True, float("nan"), float("inf")):
        try:
            build_entry_context(
                source="gateio_public_spot", symbol="BTC_USDT", candidate_time=NOW,
                policy_version="decimal-boundary-test", direction="LONG",
                entry=100.0, stop=bad, target=103.0, gate_evidence=evidence(),
            )
        except ValueError as exc:
            assert str(exc) == "ENTRY_CONTEXT_GEOMETRY_INVALID"
        else:
            raise AssertionError("invalid geometry must be rejected")

def test_float_exact_three_r_geometry_survives_context_build_and_verify():
    gate = evidence("SHORT")
    ctx = build_entry_context(
        source="gateio_public_spot", symbol="BTC_USDT", candidate_time=NOW,
        policy_version="float-boundary-test", direction="SHORT",
        entry=47636.1, stop=48110.234052802734, target=46213.6978415918,
        gate_evidence=gate,
    )
    assert ctx["planned_rr"] >= 3.0 - 1e-12
    assert verify_entry_context(
        ctx, gate_evidence=gate, now_s=NOW, expected_direction="SHORT"
    ) == (True, None)


def test_float_geometry_materially_below_three_r_stays_rejected():
    gate = evidence("SHORT")
    try:
        build_entry_context(
            source="gateio_public_spot", symbol="BTC_USDT", candidate_time=NOW,
            policy_version="float-boundary-test", direction="SHORT",
            entry=47636.1, stop=48110.234052802734,
            target=46213.6988415918, gate_evidence=gate,
        )
    except ValueError as exc:
        assert str(exc) == "ENTRY_CONTEXT_RR_BELOW_MINIMUM"
    else:
        raise AssertionError("materially sub-3R float geometry must remain rejected")
