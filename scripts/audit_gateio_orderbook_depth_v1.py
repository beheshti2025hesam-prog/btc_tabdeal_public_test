#!/usr/bin/env python3
"""Read-only SDE-03 sample audit for Gate.io Spot BTC_USDT depth archives."""
from __future__ import annotations
import argparse, csv, gzip, hashlib, heapq, json, statistics
from collections import Counter
from decimal import Decimal
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def epoch_unit(values: list[int]) -> str:
    if not values:
        raise ValueError('empty timestamp series')
    return 'milliseconds' if max(values) >= 100_000_000_000 else 'seconds'


def normalize_epoch(value: int | float, unit: str) -> int:
    return int(value // 1000) if unit == 'milliseconds' else int(value)


def read_event_file(path: Path):
    initial = {1: {}, 2: {}}
    updates = []
    actions, sides = Counter(), Counter()
    malformed = negative_amounts = event_id_backsteps = 0
    prior_id = None
    timestamp_values = []
    with gzip.open(path, 'rt', newline='') as f:
        for line in f:
            try:
                row = next(csv.reader([line]))
                if len(row) != 7:
                    malformed += 1; continue
                ts, side_s, action, price_s, amount_s, begin_s, merged_s = row
                ts, side, price, amount = float(ts), int(side_s), Decimal(price_s), Decimal(amount_s)
                begin, merged = int(begin_s), int(merged_s)
                if side not in (1, 2) or action not in ('set', 'make', 'take') or price <= 0:
                    malformed += 1; continue
                if amount < 0:
                    negative_amounts += 1; malformed += 1; continue
                timestamp_values.append(int(ts))
                actions[action] += 1; sides[str(side)] += 1
                if prior_id is not None and begin < prior_id: event_id_backsteps += 1
                prior_id = begin
                if action == 'set':
                    initial[side][price] = amount
                else:
                    updates.append((begin, merged, side, action, price, amount, ts))
            except (ValueError, StopIteration):
                malformed += 1
    updates.sort(key=lambda x: (x[0], x[1]))
    return initial, updates, {'rows': sum(actions.values()) + malformed, 'malformed_rows': malformed,
        'actions': dict(actions), 'sides': dict(sides), 'negative_amount_rows': negative_amounts,
        'event_id_backsteps': event_id_backsteps, 'timestamp_unit': epoch_unit(timestamp_values),
        'timestamp_min': min(timestamp_values), 'timestamp_max': max(timestamp_values)}


def read_snapshots(path: Path):
    rows = [json.loads(line) for line in gzip.open(path, 'rt') if line.strip()]
    result = {}
    for key in ('current', 'update', 'id'):
        vals = [int(row[key]) for row in rows]
        deltas = [b-a for a,b in zip(vals, vals[1:])]
        result[key] = {'min': min(vals), 'max': max(vals), 'duplicates': sum(d == 0 for d in deltas),
                       'backsteps': sum(d < 0 for d in deltas),
                       'median_delta': statistics.median(deltas) if deltas else None,
                       'unit': epoch_unit(vals) if key != 'id' else 'sequence_or_snapshot_identifier'}
    result['rows'] = len(rows)
    result['median_ask_levels'] = statistics.median(len(x.get('asks', [])) for x in rows)
    result['median_bid_levels'] = statistics.median(len(x.get('bids', [])) for x in rows)
    return rows, result


def replay_sample(initial, updates, snapshots, sample_limit=130):
    step = max(1, len(snapshots) // sample_limit)
    selected = snapshots[::step][:sample_limit]
    book = {1: dict(initial[1]), 2: dict(initial[2])}
    cursor = 0; exact = price_matches = quantity_matches = compared_levels = 0
    for snap in sorted(selected, key=lambda x: int(x['id'])):
        sid = int(snap['id'])
        while cursor < len(updates) and updates[cursor][0] + max(0, updates[cursor][1] - 1) <= sid:
            begin, merged, side, action, price, amount, ts = updates[cursor]
            if action == 'make':
                book[side][price] = book[side].get(price, Decimal(0)) + amount
            else:
                new = book[side].get(price, Decimal(0)) - amount
                if new <= Decimal('1e-10'):
                    book[side].pop(price, None)
                else:
                    book[side][price] = new
            cursor += 1
        asks = heapq.nsmallest(20, ((p,a) for p,a in book[1].items() if a > 0), key=lambda x:x[0])
        bids = heapq.nlargest(20, ((p,a) for p,a in book[2].items() if a > 0), key=lambda x:x[0])
        expected = [[(Decimal(p), Decimal(q)) for p,q in snap[k][:20]] for k in ('asks','bids')]
        actual = [asks, bids]
        row_exact = True
        for got, want in zip(actual, expected):
            for i in range(20):
                compared_levels += 1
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
    return {'sampled_snapshots': n, 'exact_top20_snapshots': exact,
            'exact_match_rate': exact / n if n else 0,
            'price_level_match_rate': price_matches / compared_levels if compared_levels else 0,
            'price_and_quantity_level_match_rate': quantity_matches / compared_levels if compared_levels else 0,
            'compared_levels': compared_levels, 'unapplied_update_rows': len(updates)-cursor,
            'ordering': 'snapshot id ascending; update terminal id = begin-id + merged - 1',
            'side_semantics': 'make adds and take subtracts on the same side (side 1=sell/asks; side 2=buy/bids)'}


def audit_hour(hour: str, event_path: Path, snapshot_path: Path):
    initial, updates, event_meta = read_event_file(event_path)
    snapshots, snapshot_meta = read_snapshots(snapshot_path)
    replay = replay_sample(initial, updates, snapshots)
    return {'hour_utc': hour, 'event_file': event_path.name, 'event_sha256': sha256(event_path),
            'snapshot_file': snapshot_path.name, 'snapshot_sha256': sha256(snapshot_path),
            'event_audit': event_meta, 'snapshot_audit': snapshot_meta, 'replay': replay,
            'initial_set_levels': {'asks': len(initial[1]), 'bids': len(initial[2])}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    rows=[]
    for hour in ('2021080100','2022040100','2024120100','2024120101'):
        ep = args.root / ('events_202204' if hour == '2022040100' else 'events') / f'BTC_USDT-{hour}.csv.gz'
        sp = args.root / f'BTC_USDT-{hour}-slice.gz'
        rows.append(audit_hour(hour, ep, sp))
    payload={'schema_version':'SDE_03_DEPTH_AUDIT_V1','scope':'three representative UTC hours only; no full-history acquisition',
             'source':'Gate.io official historical Spot orderbooks and orderbooks_slice archives',
             'sample_limit_per_hour':130,'hours':rows,
             'decision':'PARTIAL_VALIDATION_2021_2022_2024_BLOCKED',
             'gate':'2021/2022 samples replay strongly; 2024 snapshot/event compatibility unresolved; no OFI scoring authorized'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True)+'\n')
    print(json.dumps(payload, indent=2))

if __name__ == '__main__': main()
