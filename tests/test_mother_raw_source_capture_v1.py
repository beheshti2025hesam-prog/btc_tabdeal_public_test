from __future__ import annotations

import json

import pytest

from forward.mother_raw_source_capture_v1 import (
    RawSourceCaptureError,
    capture_mother_raw_sources_v1,
)


def test_raw_source_capture_fails_closed_on_sealed_segments(tmp_path):
    source = tmp_path / "data/forward/global_market_candles_v1.jsonl"
    source.parent.mkdir(parents=True)
    source.write_text('{"schema":"hes_global_candle_v1"}\n', encoding="utf-8")
    segment_dir = source.with_name(source.name + ".segments")
    segment_dir.mkdir()
    (segment_dir / "manifest.json").write_text(
        json.dumps({
            "schema": "hes_jsonl_segment_manifest_v1",
            "version": 1,
            "source_name": source.name,
            "segments": [{"seq": 1, "file": "segment-00000001.jsonl.zst"}],
        }),
        encoding="utf-8",
    )
    provenance = {
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframes": {
            "15m": {"input_batch_sha256": "a" * 64},
            "1h": {"input_batch_sha256": "b" * 64},
            "4h": {"input_batch_sha256": "c" * 64},
        },
    }
    with pytest.raises(RawSourceCaptureError, match="SEGMENTED_CAPTURE_NOT_YET_SUPPORTED"):
        capture_mother_raw_sources_v1(
            data_root=tmp_path,
            market_data_provenance=provenance,
            news_context={"status": "READY", "snapshot_sha256": "d" * 64, "brief_sha256": "e" * 64},
        )
