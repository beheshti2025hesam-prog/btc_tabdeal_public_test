from datetime import datetime,timezone
import pytest
from forward.tabdeal_readonly_adapter_v1 import parse_trade_frame
ASOF=datetime(2026,12,20,7,0,tzinfo=timezone.utc)
def base(): return {"type":"trade","symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy","sequence":7,"timestamp":1791356400000}
def test_normalizes_frame_and_preserves_sequence_opaque():
 x=base(); x["sequence"]="not-a-counter"
 r=parse_trade_frame(x,as_of=ASOF); assert r["source"]=="tabdeal_ws_forward_v1"; assert r["sequence"]=="not-a-counter"
def test_missing_sequence_is_allowed():
 x=base(); del x["sequence"]
 assert parse_trade_frame(x,as_of=ASOF)["sequence"] is None
def test_rejects_future():
 x=base(); x["timestamp"]=1791356401000
 with pytest.raises(ValueError,match="future"): parse_trade_frame(x,as_of=ASOF)
def test_rejects_scope_and_incomplete():
 x=base(); x["symbol"]="ETH_USDT"
 with pytest.raises(ValueError): parse_trade_frame(x,as_of=ASOF)
 x=base(); del x["price"]
 with pytest.raises(ValueError): parse_trade_frame(x,as_of=ASOF)
def test_rejects_bad_market_values_but_not_sequence_values():
 for key,val in [("price","0"),("amount","-1"),("side","hold")]:
  x=base(); x[key]=val
  with pytest.raises(ValueError): parse_trade_frame(x,as_of=ASOF)
 x=base(); x["sequence"]=-1
 assert parse_trade_frame(x,as_of=ASOF)["sequence"]==-1
