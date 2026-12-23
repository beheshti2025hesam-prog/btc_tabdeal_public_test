from __future__ import annotations

import csv
import gzip
import io
from decimal import Decimal

import pytest

import research.gateio_spot_historical_orderbook_cost_v1 as cost_module

from research.gateio_spot_historical_orderbook_cost_v1 import (
    CostEvidenceError,
    download_gateio_orderbook_archive,
    build_gateio_orderbook_archive_url,
    build_spot_cost_evidence,
    fetch_historical_orderbook_snapshots,
    parse_hourly_orderbook_archive,
    sweep_base_quantity,
)


HOUR = 1_704_067_200  # 2024-01-01 00:00:00 UTC


def _archive(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows)
    return gzip.compress(buffer.getvalue().encode("utf-8"), mtime=0)


def _valid_rows():
    return [
        [HOUR, "2", "set", "99", "2", "100", "0"],
        [HOUR, "2", "set", "98", "3", "100", "0"],
        [HOUR, "1", "set", "101", "2", "100", "0"],
        [HOUR, "1", "set", "102", "3", "100", "0"],
        [HOUR + 1, "1", "take", "101", "0.5", "101", "1"],
        [HOUR + 2, "2", "make", "99", "1", "102", "1"],
        [HOUR + 3, "1", "make", "100.5", "0.5", "103", "1"],
        [HOUR + 4, "2", "take", "98", "1", "104", "1"],
    ]


def test_archive_url_is_utc_hourly_and_symbol_bounded():
    assert build_gateio_orderbook_archive_url(HOUR) == (
        "https://download.gatedata.org/spot/orderbooks/202401/BTC_USDT-2024010100.csv.gz"
    )
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_SYMBOL_NOT_ALLOWLISTED"):
        build_gateio_orderbook_archive_url(HOUR, symbol="ETH_USDT")


class _FakeResponse:
    def __init__(self, raw, *, declared_length=None, chunk_size=7):
        self.raw = raw
        self.headers = {"Content-Length": str(
            len(raw) if declared_length is None else declared_length
        )}
        self.status = 200
        self.chunk_size = chunk_size
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size):
        size = min(size, self.chunk_size)
        chunk = self.raw[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk


def test_downloader_reads_all_bounded_chunks_and_checks_content_length(monkeypatch):
    raw = _archive(_valid_rows())
    response = _FakeResponse(raw, chunk_size=5)
    monkeypatch.setattr(cost_module.urllib.request, "urlopen", lambda *_a, **_k: response)
    url = build_gateio_orderbook_archive_url(HOUR)
    assert download_gateio_orderbook_archive(url) == raw


def test_downloader_rejects_truncated_content_length(monkeypatch):
    raw = _archive(_valid_rows())
    response = _FakeResponse(raw, declared_length=len(raw) + 1, chunk_size=11)
    monkeypatch.setattr(cost_module.urllib.request, "urlopen", lambda *_a, **_k: response)
    url = build_gateio_orderbook_archive_url(HOUR)
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_ARCHIVE_TRUNCATED"):
        download_gateio_orderbook_archive(url)


def test_downloader_rejects_2025_archive_url_before_network(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("2025 archive access must be blocked before network")

    monkeypatch.setattr(cost_module.urllib.request, "urlopen", forbidden)
    url = "https://download.gatedata.org/spot/orderbooks/202501/BTC_USDT-2025010100.csv.gz"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_2025_ACCESS_PROHIBITED"):
        download_gateio_orderbook_archive(url)


def test_archive_url_rejects_pre_coverage_and_2025_without_network():
    with pytest.raises(CostEvidenceError, match="BOOK_DATA_UNAVAILABLE"):
        build_gateio_orderbook_archive_url(1_627_775_999)
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_2025_ACCESS_PROHIBITED"):
        build_gateio_orderbook_archive_url(1_735_689_600)


def test_parser_reconstructs_snapshot_and_updates_with_exact_sequence():
    snapshots, metadata = parse_hourly_orderbook_archive(
        _archive(_valid_rows()), target_timestamps=[HOUR, HOUR + 2, HOUR + 4]
    )
    at_start = snapshots[HOUR]
    at_two = snapshots[HOUR + 2]
    at_four = snapshots[HOUR + 4]

    assert at_start.best_bid == Decimal("99")
    assert at_start.best_ask == Decimal("101")
    assert at_two.asks[Decimal("101")] == Decimal("1.5")
    assert at_two.bids[Decimal("99")] == Decimal("3")
    assert at_four.asks[Decimal("100.5")] == Decimal("0.5")
    assert at_four.bids[Decimal("98")] == Decimal("2")
    assert metadata["snapshot_levels"] == 4
    assert metadata["update_count"] == 4
    assert metadata["sequence_gap_count"] == 0
    assert metadata["timestamp_order_errors"] == 0


def test_update_id_sequence_uses_previous_merged_count():
    rows = _valid_rows()
    rows[4][6] = "2"
    rows[5][5] = "103"
    rows[6][5] = "104"
    rows[7][5] = "105"
    snapshots, metadata = parse_hourly_orderbook_archive(
        _archive(rows), target_timestamps=[HOUR + 4]
    )
    assert metadata["sequence_gap_count"] == 0
    assert snapshots[HOUR + 4].best_bid == Decimal("99")


def test_parser_fails_closed_on_update_sequence_gap():
    rows = _valid_rows()
    rows[5][5] = "103"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_UPDATE_SEQUENCE_GAP"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR + 2])


def test_parser_fails_closed_on_missing_snapshot():
    rows = [row for row in _valid_rows() if row[2] != "set"]
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_INITIAL_SNAPSHOT_MISSING"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR + 2])


def test_parser_fails_closed_on_snapshot_id_conflict():
    rows = _valid_rows()
    rows[1][5] = "101"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_SNAPSHOT_ID_CONFLICT"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR])


def test_parser_fails_closed_on_missing_take_level():
    rows = _valid_rows()
    rows[4][3] = "100.75"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_TAKE_LEVEL_MISSING"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR + 2])


def test_parser_fails_closed_when_take_exceeds_available_quantity():
    rows = _valid_rows()
    rows[4][4] = "3"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_TAKE_EXCEEDS_LEVEL"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR + 2])


def test_parser_fails_closed_on_non_monotonic_timestamps():
    rows = _valid_rows()
    rows[6][0] = HOUR
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_TIMESTAMP_ORDER_INVALID"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR + 2])


def test_parser_fails_closed_on_crossed_book():
    rows = _valid_rows()
    rows[0][3] = "102"
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_CROSSED_OR_EMPTY"):
        parse_hourly_orderbook_archive(_archive(rows), target_timestamps=[HOUR])


def test_parser_rejects_target_outside_requested_utc_hour():
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_TARGET_OUTSIDE_HOUR"):
        parse_hourly_orderbook_archive(_archive(_valid_rows()), target_timestamps=[HOUR + 3600])


def test_buy_and_sell_sweeps_use_decimal_vwap_and_mid_slippage():
    snapshots, _ = parse_hourly_orderbook_archive(
        _archive(_valid_rows()), target_timestamps=[HOUR + 2]
    )
    book = snapshots[HOUR + 2]
    buy = sweep_base_quantity(book, side="BUY", base_quantity=Decimal("2"))
    sell = sweep_base_quantity(book, side="SELL", base_quantity=Decimal("2"))

    assert buy.vwap == Decimal("101.25")
    assert buy.levels_consumed == 2
    assert buy.slippage_bps == Decimal("125")
    assert sell.vwap == Decimal("99")
    assert sell.levels_consumed == 1
    assert sell.slippage_bps == Decimal("100")


def test_sweep_fails_closed_when_depth_is_insufficient():
    snapshots, _ = parse_hourly_orderbook_archive(
        _archive(_valid_rows()), target_timestamps=[HOUR + 2]
    )
    with pytest.raises(CostEvidenceError, match="ORDERBOOK_INSUFFICIENT_DEPTH"):
        sweep_base_quantity(
            snapshots[HOUR + 2], side="BUY", base_quantity=Decimal("99")
        )


def test_long_spot_cost_evidence_reuses_base_quantity_and_keeps_fees_unverified():
    snapshots, _ = parse_hourly_orderbook_archive(
        _archive(_valid_rows()), target_timestamps=[HOUR + 2]
    )
    evidence = build_spot_cost_evidence(
        entry_book=snapshots[HOUR + 2],
        exit_book=snapshots[HOUR + 2],
        quote_notional_usdt=Decimal("200"),
    )
    assert evidence["base_quantity"] == "2"
    assert evidence["entry"]["vwap"] == "101.25"
    assert evidence["exit"]["vwap"] == "99"
    assert evidence["market_impact_quote"] == "4.5"
    assert evidence["fee_evidence_status"] == "UNVERIFIED"
    assert evidence["all_in_cost_verified"] is False


def test_short_spot_cost_is_explicitly_unsupported():
    snapshots, _ = parse_hourly_orderbook_archive(
        _archive(_valid_rows()), target_timestamps=[HOUR + 2]
    )
    with pytest.raises(CostEvidenceError, match="SPOT_SHORT_UNSUPPORTED"):
        build_spot_cost_evidence(
            entry_book=snapshots[HOUR + 2],
            exit_book=snapshots[HOUR + 2],
            quote_notional_usdt=Decimal("200"),
            direction="SHORT",
        )


def test_fetch_groups_same_hour_and_does_not_download_2025():
    raw = _archive(_valid_rows())
    calls = []

    def downloader(url):
        calls.append(url)
        return raw

    snapshots, metadata = fetch_historical_orderbook_snapshots(
        [HOUR, HOUR + 2, HOUR + 4], downloader=downloader
    )
    assert len(calls) == 1
    assert len(snapshots) == 3
    assert metadata["archive_count"] == 1
    assert metadata["source_sha256_by_hour"]

    def forbidden(_url):
        raise AssertionError("2025 access must fail before network")

    with pytest.raises(CostEvidenceError, match="ORDERBOOK_2025_ACCESS_PROHIBITED"):
        fetch_historical_orderbook_snapshots([1_735_689_600], downloader=forbidden)
