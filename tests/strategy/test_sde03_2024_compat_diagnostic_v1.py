import json
from pathlib import Path


def test_2024_compat_diagnostic_covers_two_dates_and_adjacent_hours():
    report = Path(__file__).resolve().parents[2] / 'reports/research/SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1_2026-12-21.json'
    data = json.loads(report.read_text())
    by_hour = {row['hour_utc']: row for row in data['hours']}
    assert set(by_hour) == {'2024120100', '2024120101', '2024121500', '2024121501'}
    assert data['root_cause'] == 'UNRESOLVED'
    assert data['decision'] == '2024_DEPTH_ARCHIVE_QUARANTINED_NO_OFI'
    assert 'no tested alternative reconciles' in data['conclusion']


def test_2024_first_snapshot_does_not_match_initial_set_book():
    report = Path(__file__).resolve().parents[2] / 'reports/research/SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1_2026-12-21.json'
    data = json.loads(report.read_text())
    for row in data['hours']:
        match = row['first_snapshot']['initial_set_vs_snapshot_top20']
        assert match['compared_levels'] == 40
        assert match['price_matches'] < 40
        assert match['price_quantity_matches'] <= match['price_matches']


def test_alternate_alignment_and_take_side_are_diagnostic_only():
    report = Path(__file__).resolve().parents[2] / 'reports/research/SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1_2026-12-21.json'
    data = json.loads(report.read_text())
    for hour in ('2024120100', '2024121500'):
        variants = data['hours'][next(i for i, x in enumerate(data['hours']) if x['hour_utc'] == hour)]['alignment_and_take_semantics_sensitivity']
        assert len(variants) == 6
        assert {x['alignment'] for x in variants} == {'id', 'current', 'update'}
        assert {x['take_side'] for x in variants} == {'same', 'opposite'}
        assert all(x['sampled_snapshots'] <= 30 for x in variants)
    assert 'score OFI' in data['conclusion']
