from decimal import Decimal
from scripts.audit_gateio_orderbook_depth_v1 import epoch_unit, normalize_epoch, replay_sample


def test_epoch_unit_and_normalization_are_explicit_and_lossless_to_seconds():
    assert epoch_unit([1627776001, 1627776002]) == 'seconds'
    assert epoch_unit([1733011201411, 1733011202411]) == 'milliseconds'
    assert normalize_epoch(1733011201411, 'milliseconds') == 1733011201
    assert normalize_epoch(1627776001, 'seconds') == 1627776001


def test_replay_uses_same_side_take_and_merged_terminal_id():
    initial = {
        1: {Decimal(str(101+i)): Decimal('5') for i in range(20)},
        2: {Decimal(str(99-i)): Decimal('6') for i in range(20)},
    }
    updates = [
        (11, 2, 1, 'take', Decimal('101'), Decimal('2'), 1.1),
        (13, 1, 2, 'make', Decimal('100'), Decimal('3'), 1.2),
    ]
    asks1 = [['101','3']] + [[str(101+i),'5'] for i in range(1,20)]
    bids1 = [[str(99-i),'6'] for i in range(20)]
    bids2 = [['100','3']] + bids1[:19]
    snapshots = [
        {'id': 12, 'asks': asks1, 'bids': bids1},
        {'id': 13, 'asks': asks1, 'bids': bids2},
    ]
    result = replay_sample(initial, updates, snapshots, sample_limit=130)
    assert result['exact_top20_snapshots'] == 2
    assert result['exact_match_rate'] == 1.0
    assert result['side_semantics'].startswith('make adds and take subtracts on the same side')


def test_snapshot_sample_does_not_claim_more_than_twenty_levels():
    initial = {1: {Decimal('101'): Decimal('5')}, 2: {Decimal('99'): Decimal('6')}}
    result = replay_sample(initial, [], [{'id': 1, 'asks': [['101','5']], 'bids': [['99','6']]}])
    assert result['compared_levels'] == 40
    assert result['exact_top20_snapshots'] == 0


def test_frozen_audit_report_keeps_2024_compatibility_blocked():
    import json
    from pathlib import Path
    report = Path(__file__).resolve().parents[2] / 'reports/research/SDE_03_GATEIO_DEPTH_AUDIT_V1_2026-12-21.json'
    data = json.loads(report.read_text())
    by_hour = {row['hour_utc']: row for row in data['hours']}
    assert by_hour['2021080100']['replay']['exact_top20_snapshots'] == 130
    assert by_hour['2022040100']['replay']['exact_top20_snapshots'] == 129
    assert by_hour['2024120100']['replay']['exact_top20_snapshots'] == 2
    assert by_hour['2024120101']['replay']['exact_top20_snapshots'] == 4
    assert data['decision'] == 'PARTIAL_VALIDATION_2021_2022_2024_BLOCKED'
    assert 'no OFI scoring authorized' in data['gate']
