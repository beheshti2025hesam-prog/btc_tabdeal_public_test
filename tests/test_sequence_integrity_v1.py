from forward.sequence_integrity_v1 import SequenceIntegrityV1

def rec(seq, price="100"):
    return {"sequence": seq, "symbol": "BTC_USDT", "price": price}

def test_sequence_is_preserved_as_opaque_metadata():
    guard = SequenceIntegrityV1()
    event = guard.observe(rec("not-a-counter"))
    assert event.status == "ACCEPTED"
    assert event.sequence == "not-a-counter"

def test_equal_sequence_with_different_trade_payloads_are_not_deduplicated():
    guard = SequenceIntegrityV1()
    assert guard.observe(rec(10, "100")).status == "ACCEPTED"
    assert guard.observe(rec(10, "101")).status == "ACCEPTED"

def test_sequence_regression_is_not_rejected_or_reordered():
    guard = SequenceIntegrityV1()
    assert guard.observe(rec(12)).status == "ACCEPTED"
    assert guard.observe(rec(10)).status == "ACCEPTED"

def test_missing_sequence_is_allowed():
    guard = SequenceIntegrityV1()
    assert guard.observe({"symbol": "BTC_USDT", "price": "100"}).status == "ACCEPTED"

def test_observation_state_bound_is_enforced_without_sequence_semantics():
    guard = SequenceIntegrityV1(max_records=2)
    assert guard.observe(rec(1)).status == "ACCEPTED"
    assert guard.observe(rec(2)).status == "ACCEPTED"
    event = guard.observe(rec(3))
    assert event.status == "REJECT_STREAM"
    assert event.reason == "OBSERVATION_STATE_BOUND_EXCEEDED"
    assert event.diagnostic == {"max_records": 2}

def test_reconnect_resets_only_local_observation_bound():
    guard = SequenceIntegrityV1(max_records=1)
    assert guard.observe(rec(10)).status == "ACCEPTED"
    guard.reset_for_reconnect()
    assert guard.observe(rec(1)).status == "ACCEPTED"
