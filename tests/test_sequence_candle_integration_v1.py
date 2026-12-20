from datetime import datetime, timezone
from forward.sequence_candle_integration_v1 import SequenceAwareCandleIngestionV1
ASOF = datetime(2026, 10, 7, 7, 0, tzinfo=timezone.utc)

def rec(seq, ts="2026-10-07T06:30:00+00:00", price="100"):
    return {"source":"tabdeal_ws_forward_v1","symbol":"BTC_USDT","price":price,
            "amount":"1","side":"buy","source_updated":ts,"sequence":seq}

def test_opaque_sequence_cannot_authorize_candle_formation():
    result = SequenceAwareCandleIngestionV1().ingest([rec(1), rec(2)], as_of=ASOF)
    assert result.safe_for_decision is False
    assert result.candles == ()
    assert result.events[0].reason == "OPAQUE_SEQUENCE_UNSUPPORTED_FOR_CANDLE_AGGREGATION"

def test_equal_sequence_is_not_used_to_deduplicate_trades():
    result = SequenceAwareCandleIngestionV1().ingest([rec(1), rec(1, price="101")], as_of=ASOF)
    assert result.safe_for_decision is False
    assert result.candles == ()
    assert result.events[0].reason == "OPAQUE_SEQUENCE_UNSUPPORTED_FOR_CANDLE_AGGREGATION"

def test_regression_and_missing_sequence_do_not_authorize_candles():
    for rows in ([rec(12), rec(10)], [{"symbol":"BTC_USDT","price":"100"}]):
        result = SequenceAwareCandleIngestionV1().ingest(rows, as_of=ASOF)
        assert result.safe_for_decision is False
        assert result.candles == ()
