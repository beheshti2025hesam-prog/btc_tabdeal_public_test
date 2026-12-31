# Forward Tabdeal Collector v1

A branch-safe, observation-only WebSocket collector for fresh BTC_USDT trades.

## Hard boundaries
- Disabled by default.
- No Git operations.
- No push/checkpoint.
- No writes to main.
- No historical CSV/archive import.
- No order execution.
- Order-shaped events are ignored.
- Every received trade is retained independently; `trade.sequence` is opaque metadata only.
- Sequence equality never deduplicates; numeric jumps never prove a data gap.
- Receive ordinal is local connection evidence, not venue ordering.
- Writes append-only JSONL with fsync, including raw payload hash, receive/event timestamps, connection epoch and local receive ordinal.

This collector is intentionally separate from the legacy
`tabdeal_futures_ws_test.py`, whose checkpoint path can push to
`origin/main`.

The Broadcast channel has no documented replay or gap recovery. Reconnect and
resubscribe only; REST reconciliation is an approximate snapshot, not guaranteed
recovery. Depth sequence is independent from trade.sequence. All resulting candles
remain non-decision-grade while source completeness is unknown.

Before VPS activation, the runtime should be executed under a dedicated
forward systemd/service identity and verified with the observation-run record.
