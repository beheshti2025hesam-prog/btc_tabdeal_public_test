import hashlib
import json
from pathlib import Path

import pytest

from forward.forward_tabdeal_event_ingestion_v1 import ingest_trade_events
from forward.sequence_integrity_diagnostic_journal_v1 import SequenceIntegrityDiagnosticJournalV1
from forward.sequence_semantics_v1 import SequenceIntegrityV2, TABDEAL_TRADE_SEQUENCE_KEY
from tests.sequence_registry_fixtures import verified_tabdeal_test_registry

CAPS = verified_tabdeal_test_registry().resolve_tabdeal_trade_sequence()


def test_conflicting_duplicate_reports_payload_hashes_for_explicit_test_capability():
    guard = SequenceIntegrityV2(CAPS)
    first = {
        "source": "synthetic_test_feed",
        "symbol": "BTC_USDT",
        "price": "100",
        "amount": "0.1",
        "side": "buy",
        "source_updated": "2026-10-09T17:00:00+00:00",
        "sequence": 41627925358,
        "sequence_contract_key": TABDEAL_TRADE_SEQUENCE_KEY,
    }
    conflicting = {**first, "price": "101"}

    assert guard.observe(first).status == "ACCEPTED"
    event = guard.observe(conflicting)

    assert event.status == "REJECT_STREAM"
    assert event.reason == "CONFLICTING_DUPLICATE_IDENTITY"
    assert event.diagnostic["previous_payload_sha256"] != event.diagnostic["conflicting_payload_sha256"]


def test_repeated_tabdeal_sequence_metadata_does_not_deduplicate_events():
    as_of = __import__("datetime").datetime(2026, 12, 31, 12, 0, tzinfo=__import__("datetime").timezone.utc)

    def event(price, ordinal):
        return {
            "source": "tabdeal_ws_forward_v1",
            "symbol": "BTC_USDT",
            "price": price,
            "amount": "0.01",
            "side": "buy",
            "source_updated": "2026-12-31T11:30:00+00:00",
            "sequence": 5,
            "receive_ordinal": ordinal,
        }

    candles, gaps = ingest_trade_events([event("100", 1), event("101", 2)], as_of=as_of)
    assert gaps == ()
    assert len(candles) == 1
    assert candles[0].trade_count == 2
    assert str(candles[0].open) == "100"
    assert str(candles[0].close) == "101"


def test_diagnostic_journal_hash_chain_and_fail_closed_corruption(tmp_path: Path):
    path = tmp_path / "diagnostics.jsonl"
    journal = SequenceIntegrityDiagnosticJournalV1(path)
    event = {"sequence_metadata": 7, "status": "ANOMALY", "reason": "OPAQUE_METADATA_ONLY"}

    first = journal.append_blocked_run(
        run_id="OBS-1",
        observed_at_utc="2026-10-09T17:00:00+00:00",
        reason="SEQUENCE_UNSAFE",
        diagnostics=[event],
    )
    second = journal.append_blocked_run(
        run_id="OBS-2",
        observed_at_utc="2026-10-09T17:01:00+00:00",
        reason="SEQUENCE_UNSAFE",
        diagnostics=[event],
    )

    assert first is not None and second is not None
    assert second["previous_record_sha256"] == first["record_sha256"]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    payload = json.loads(lines[1])
    digest = payload.pop("record_sha256")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == digest

    path.write_text(path.read_text(encoding="utf-8") + "{broken}\\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="invalid JSON"):
        journal.append_blocked_run(
            run_id="OBS-3",
            observed_at_utc="2026-10-09T17:02:00+00:00",
            reason="SEQUENCE_UNSAFE",
            diagnostics=[event],
        )
