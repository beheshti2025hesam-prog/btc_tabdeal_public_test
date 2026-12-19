from datetime import datetime, timezone
import copy

import pytest

from forward.mother_family_result_contract_v1 import (
    build_family_result, validate_family_result, canonical_sha256,
)

HASH = "a" * 64
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def _build(**overrides):
    args = {
        "family_id": "trend_breakout",
        "family_version": "trend-v2",
        "engine_id": "indicator_strategy",
        "engine_version": "indicator-v1",
        "variant_id": "momentum_breakout",
        "parent_family_id": "trend_breakout",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "regime": "DOWNTREND",
        "observed_at": NOW,
        "input_manifest_sha256": HASH,
        "state": "CANDIDATE",
        "direction": "SHORT",
        "first_failure_gate": "NONE",
        "reason_codes": ["DONCHIAN_BREAKOUT", "HTF_ALIGNMENT"],
        "evidence": {"features": {"adx_14": 24.0}, "structure": {"status": "OBSERVED"}},
        "geometry": {"entry": 100.0, "stop_loss": 110.0, "take_profit": 70.0, "rr": 3.0},
    }
    args.update(overrides)
    return build_family_result(**args)


def test_candidate_result_binds_identity_provenance_geometry_and_no_authority():
    result = _build()
    assert result["family_id"] == "trend_breakout"
    assert result["engine_id"] == "indicator_strategy"
    assert result["variant_id"] == "momentum_breakout"
    assert result["input_manifest_sha256"] == HASH
    assert result["geometry"]["rr"] == 3.0
    assert validate_family_result(result) == (True, None)
    for field in ("mother_decision_authority", "confirmation_approved", "risk_approved",
                  "execution_enabled", "orders_placed"):
        assert result[field] is False


def test_no_trade_is_first_class_and_has_no_direction_or_geometry():
    result = _build(
        state="NO_TRADE", direction="NONE", first_failure_gate="SETUP",
        reason_codes=["NO_CONFIRMED_BREAKOUT"], geometry=None,
    )
    assert result["geometry"] is None
    assert result["first_failure_gate"] == "SETUP"
    assert validate_family_result(result) == (True, None)


@pytest.mark.parametrize("direction,geometry", [
    ("LONG", {"entry": 100, "stop_loss": 90, "take_profit": 130, "rr": 3}),
    ("SHORT", {"entry": 100, "stop_loss": 110, "take_profit": 70, "rr": 3}),
])
def test_candidate_directional_geometry_is_enforced(direction, geometry):
    result = _build(direction=direction, regime="UPTREND" if direction == "LONG" else "DOWNTREND",
                    geometry=geometry)
    assert validate_family_result(result) == (True, None)


def test_candidate_rejects_wrong_geometry_and_rr():
    with pytest.raises(ValueError, match="SHORT_GEOMETRY_INVALID"):
        _build(geometry={"entry": 100, "stop_loss": 90, "take_profit": 70, "rr": 3})
    with pytest.raises(ValueError, match="RR_GEOMETRY_MISMATCH"):
        _build(geometry={"entry": 100, "stop_loss": 110, "take_profit": 70, "rr": 2})


def test_candidate_and_no_trade_cannot_misstate_first_failure():
    with pytest.raises(ValueError, match="CANDIDATE_CANNOT_HAVE_FIRST_FAILURE"):
        _build(first_failure_gate="SETUP")
    with pytest.raises(ValueError, match="NO_TRADE_REQUIRES_FIRST_FAILURE_GATE"):
        _build(state="NO_TRADE", direction="NONE", first_failure_gate="NONE",
               geometry=None, reason_codes=["NO_SETUP"])


def test_no_trade_cannot_carry_geometry_or_candidate_direction():
    with pytest.raises(ValueError, match="NO_TRADE_MUST_NOT_HAVE_CANDIDATE_GEOMETRY"):
        _build(state="NO_TRADE", direction="NONE", first_failure_gate="SETUP",
               reason_codes=["NO_SETUP"])
    with pytest.raises(ValueError, match="FAMILY_RESULT_DIRECTION_INVALID"):
        _build(state="NO_TRADE", direction="SHORT", first_failure_gate="SETUP",
               reason_codes=["NO_SETUP"], geometry=None)


def test_rejects_unverified_or_malformed_provenance_and_identity():
    with pytest.raises(ValueError, match="INPUT_MANIFEST_SHA256_INVALID"):
        _build(input_manifest_sha256="not-a-hash")
    with pytest.raises(ValueError, match="ENGINE_ID_REQUIRED"):
        _build(engine_id="")
    with pytest.raises(ValueError, match="OBSERVED_AT_MUST_BE_TIMEZONE_AWARE"):
        _build(observed_at=datetime(2026, 12, 19, 12, 0))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_canonical_digest_rejects_non_finite_evidence(bad):
    with pytest.raises(ValueError, match="FAMILY_RESULT_NOT_CANONICAL_JSON"):
        canonical_sha256({"feature": bad})


def test_tampering_with_evidence_or_authority_is_detected():
    result = _build()
    altered = copy.deepcopy(result)
    altered["evidence"]["features"]["adx_14"] = 99
    assert validate_family_result(altered) == (False, "FAMILY_RESULT_DIGEST_MISMATCH")
    altered = copy.deepcopy(result)
    altered["execution_enabled"] = True
    assert validate_family_result(altered) == (False, "FAMILY_RESULT_DIGEST_MISMATCH")



def test_rehashed_but_semantically_invalid_geometry_is_rejected():
    result = _build()
    result["geometry"]["stop_loss"] = 90.0
    result["result_sha256"] = canonical_sha256({
        key: value for key, value in result.items() if key != "result_sha256"
    })
    assert validate_family_result(result) == (False, "FAMILY_RESULT_SEMANTIC_VALIDATION_FAILED")


def test_rehashed_authority_violation_is_still_rejected():
    result = _build()
    result["execution_enabled"] = True
    result["result_sha256"] = canonical_sha256({
        key: value for key, value in result.items() if key != "result_sha256"
    })
    assert validate_family_result(result) == (False, "FAMILY_RESULT_AUTHORITY_BOUNDARY_VIOLATION")
