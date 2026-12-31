"""Convert fresh Tabdeal trade frames without relying on trade.sequence semantics."""
from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable
from .candle_normalizer_v1 import TradeObservation, Candle15m, IntervalGap, normalize_trades

SOURCE = "tabdeal_ws_forward_v1"

def ingest_trade_events(records: Iterable[dict[str, Any]], *, as_of: datetime) -> tuple[tuple[Candle15m, ...], tuple[IntervalGap, ...]]:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    trades: list[TradeObservation] = []
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict) or record.get("source") != SOURCE:
            raise ValueError("unsupported ingestion source")
        if record.get("symbol") != "BTC_USDT":
            raise ValueError("unsupported symbol")
        try:
            updated = datetime.fromisoformat(str(record["source_updated"]).replace("Z", "+00:00"))
            if updated.tzinfo is None or updated.utcoffset() is None:
                raise ValueError("source_updated must be timezone-aware")
            updated = updated.astimezone(timezone.utc)
            price = Decimal(str(record["price"]))
            amount = Decimal(str(record["amount"]))
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError("invalid trade observation") from exc
        if not price.is_finite() or not amount.is_finite() or price <= 0 or amount < 0:
            raise ValueError("invalid trade numeric values")
        ordinal = record.get("receive_ordinal", index)
        if type(ordinal) is not int or ordinal < 0:
            raise ValueError("invalid local receive ordinal")
        sequence = record.get("sequence")
        if type(sequence) not in (str, int):
            sequence = None
        trades.append(TradeObservation(
            symbol="BTC_USDT", price=price, amount=amount,
            side=str(record.get("side", "UNKNOWN")), updated=updated,
            sequence=sequence, receive_ordinal=ordinal,
        ))
    return normalize_trades(trades, as_of=as_of, expected_symbol="BTC_USDT")
