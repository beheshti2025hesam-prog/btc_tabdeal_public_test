import hashlib, json
import pytest
from forward.raw_trade_event_journal_v1 import RawTradeEventJournalV1

def test_raw_event_journal_preserves_payload_and_hash(tmp_path):
    raw=' {"trade":{"sequence":3}} '
    row={'symbol':'BTC_USDT','received_at':'2026-12-31T11:00:00Z',
         'source_updated':'2026-12-31T10:59:59Z','connection_epoch':'epoch-1',
         'receive_ordinal':1,'sequence':3,'raw_payload':raw,
         'raw_payload_sha256':hashlib.sha256(raw.encode()).hexdigest()}
    path=tmp_path/'events.jsonl'
    RawTradeEventJournalV1(path).append(row)
    saved=json.loads(path.read_text().strip())
    assert saved['raw_payload']==raw
    assert saved['raw_payload_sha256']==row['raw_payload_sha256']
    assert saved['trade_sequence_metadata']==3

def test_raw_event_journal_fails_closed_on_hash_mismatch(tmp_path):
    row={'raw_payload':'{}','raw_payload_sha256':'0'*64}
    with pytest.raises(ValueError, match='RAW_WIRE_PAYLOAD_HASH_MISMATCH'):
        RawTradeEventJournalV1(tmp_path/'events.jsonl').append(row)
