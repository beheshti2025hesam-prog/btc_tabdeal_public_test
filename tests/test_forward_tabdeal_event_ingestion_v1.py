from datetime import datetime, timezone
from forward.forward_tabdeal_event_ingestion_v1 import ingest_trade_events

AS_OF = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)

def event(seq, price, ordinal, timestamp='2026-12-31T11:30:00Z'):
    return {
        'source': 'tabdeal_ws_forward_v1', 'symbol': 'BTC_USDT',
        'price': price, 'amount': '0.01', 'side': 'buy',
        'source_updated': timestamp, 'sequence': seq,
        'receive_ordinal': ordinal,
    }

def test_equal_sequence_values_are_retained_as_independent_events():
    candles, gaps = ingest_trade_events([event(5, '100', 1), event(5, '101', 2)], as_of=AS_OF)
    assert not gaps
    assert len(candles) == 1
    assert candles[0].trade_count == 2
    assert str(candles[0].open) == '100'
    assert str(candles[0].close) == '101'

def test_sequence_jump_is_not_a_gap_detector():
    candles, gaps = ingest_trade_events([event(100, '100', 1), event(102, '101', 2)], as_of=AS_OF)
    assert not gaps
    assert candles[0].trade_count == 2

def test_sequence_is_optional():
    row = event(None, '100', 1)
    row.pop('sequence')
    candles, gaps = ingest_trade_events([row], as_of=AS_OF)
    assert not gaps
    assert candles[0].trade_count == 1
