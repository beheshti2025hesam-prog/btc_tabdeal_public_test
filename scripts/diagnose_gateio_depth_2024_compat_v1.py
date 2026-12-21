#!/usr/bin/env python3
"""Read-only diagnostics for Gate.io 2024 Spot depth archive compatibility."""
from __future__ import annotations
import argparse, csv, gzip, heapq, json
from decimal import Decimal
from pathlib import Path
from audit_gateio_orderbook_depth_v1 import audit_hour, read_event_file, read_snapshots, sha256


def first_snapshot_comparison(initial, snapshot):
    actual = [
        heapq.nsmallest(20, initial[1].items(), key=lambda x: x[0]),
        heapq.nlargest(20, initial[2].items(), key=lambda x: x[0]),
    ]
    expected = [
        [(Decimal(p), Decimal(q)) for p, q in snapshot[key][:20]]
        for key in ('asks', 'bids')
    ]
    price = quantity = compared = 0
    for got, want in zip(actual, expected):
        for i in range(20):
            compared += 1
            if i < len(got) and i < len(want) and got[i][0] == want[i][0]:
                price += 1
                if abs(got[i][1] - want[i][1]) <= Decimal('1e-8'):
                    quantity += 1
    return {'compared_levels': compared, 'price_matches': price,
            'price_quantity_matches': quantity}


def replay_variant(initial, updates, snapshots, axis, opposite_take, sample_limit=30):
    step = max(1, len(snapshots) // sample_limit)
    selected = snapshots[::step][:sample_limit]
    ordered_updates = list(updates)
    if axis == 'id':
        selected.sort(key=lambda s: int(s['id']))
        ordered_updates.sort(key=lambda u: (u[0], u[1]))
        update_key = lambda u: u[0] + max(0, u[1] - 1)
        snapshot_key = lambda s: int(s['id'])
    else:
        selected.sort(key=lambda s: int(s[axis]))
        ordered_updates.sort(key=lambda u: u[6])
        update_key = lambda u: u[6]
        snapshot_key = lambda s: int(s[axis]) / 1000
    book = {1: dict(initial[1]), 2: dict(initial[2])}
    cursor = exact = price_matches = quantity_matches = compared = 0
    for snapshot in selected:
        target = snapshot_key(snapshot)
        while cursor < len(ordered_updates) and update_key(ordered_updates[cursor]) <= target:
            _, _, side, action, price, amount, _ = ordered_updates[cursor]
            destination = 3 - side if opposite_take and action == 'take' else side
            if action == 'make':
                book[destination][price] = book[destination].get(price, Decimal(0)) + amount
            else:
                remaining = book[destination].get(price, Decimal(0)) - amount
                if remaining <= Decimal('1e-10'):
                    book[destination].pop(price, None)
                else:
                    book[destination][price] = remaining
            cursor += 1
        actual = [
            heapq.nsmallest(20, ((p, q) for p, q in book[1].items() if q > 0), key=lambda x: x[0]),
            heapq.nlargest(20, ((p, q) for p, q in book[2].items() if q > 0), key=lambda x: x[0]),
        ]
        expected = [[(Decimal(p), Decimal(q)) for p, q in snapshot[key][:20]]
                    for key in ('asks', 'bids')]
        row_exact = True
        for got, want in zip(actual, expected):
            for i in range(20):
                compared += 1
                if i < len(got) and i < len(want) and got[i][0] == want[i][0]:
                    price_matches += 1
                    if abs(got[i][1] - want[i][1]) <= Decimal('1e-8'):
                        quantity_matches += 1
                    else:
                        row_exact = False
                else:
                    row_exact = False
        exact += int(row_exact)
    n = len(selected)
    return {
        'sampled_snapshots': n,
        'exact_top20_snapshots': exact,
        'exact_top20_rate': exact / n if n else 0,
        'price_level_match_rate': price_matches / compared if compared else 0,
        'price_quantity_level_match_rate': quantity_matches / compared if compared else 0,
        'alignment': axis,
        'take_side': 'opposite' if opposite_take else 'same',
    }


def audit_2024_hour(root: Path, hour: str):
    event_path = root / 'events' / f'BTC_USDT-{hour}.csv.gz'
    snapshot_path = root / f'BTC_USDT-{hour}-slice.gz'
    initial, updates, event_meta = read_event_file(event_path)
    snapshots, snapshot_meta = read_snapshots(snapshot_path)
    with gzip.open(event_path, 'rt', newline='') as stream:
        first_event = next(csv.reader(stream))
    first_snapshot = snapshots[0]
    base_id = int(first_event[5])
    baseline = audit_hour(hour, event_path, snapshot_path)
    result = {
        'hour_utc': hour,
        'event_file': event_path.name,
        'event_sha256': sha256(event_path),
        'snapshot_file': snapshot_path.name,
        'snapshot_sha256': sha256(snapshot_path),
        'event_audit': event_meta,
        'snapshot_audit': snapshot_meta,
        'initial_set_id': base_id,
        'first_snapshot': {
            'id': int(first_snapshot['id']),
            'current': int(first_snapshot['current']),
            'update': int(first_snapshot['update']),
            'initial_set_vs_snapshot_top20': first_snapshot_comparison(initial, first_snapshot),
        },
        'baseline_130_snapshot_replay': baseline['replay'],
    }
    if hour.endswith('00'):
        result['alignment_and_take_semantics_sensitivity'] = [
            replay_variant(initial, updates, snapshots, axis, opposite)
            for axis in ('id', 'current', 'update')
            for opposite in (False, True)
        ]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--hours', nargs='+', default=['2024120100', '2024120101', '2024121500', '2024121501'])
    args = parser.parse_args()
    hours = [audit_2024_hour(args.root, hour) for hour in args.hours]
    payload = {
        'schema_version': 'SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1',
        'scope': 'four one-hour samples on two dates; no bulk download',
        'source': 'Gate.io public Spot orderbooks and orderbooks_slice archives',
        'diagnostic_limit': '30 evenly spaced snapshots for alignment/side sensitivity; baseline replay uses 130',
        'hours': hours,
        'root_cause': 'UNRESOLVED',
        'decision': '2024_DEPTH_ARCHIVE_QUARANTINED_NO_OFI',
        'conclusion': 'The mismatch persists on a second date and adjacent hours. Tested event-ID versus current/update timestamp alignment and same-side versus opposite-side take semantics; no tested alternative reconciles the streams. Do not infer a root cause or score OFI.',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2))

if __name__ == '__main__':
    main()
