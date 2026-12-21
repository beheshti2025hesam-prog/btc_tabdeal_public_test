import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'reports/research/SDE_02_REPORTED_SIDE_DISCOVERY_RESULTS_V1_2026-12-21.json'
PREREG = ROOT / 'reports/research/SDE_02_REPORTED_SIDE_PREREGISTRATION_V1_2026-12-21.json'
MANIFEST = ROOT / 'reports/research/SDE_02_REPORTED_SIDE_DATA_MANIFEST_V1_2026-12-21.json'


def _read(path):
    return json.loads(path.read_text())


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_frozen_manifest_preregistration_and_result_hashes_match():
    data = _read(REPORT)
    assert REPORT.with_suffix('.json.sha256').read_text().split()[0] == _sha(REPORT)
    assert PREREG.with_suffix('.json.sha256').read_text().split()[0] == _sha(PREREG)
    assert MANIFEST.with_suffix('.json.sha256').read_text().split()[0] == _sha(MANIFEST)
    assert _sha(PREREG) == data['preregistration_sha256']
    assert _sha(MANIFEST) == data['data_manifest_sha256']
    assert data['shared_evaluator_commit'] == '1c7d5e009bb664edef55da9565789808a9f9311a'


def test_every_bar_is_journaled_and_daily_cap_is_never_exceeded():
    data = _read(REPORT)
    journal = ROOT / 'reports/research' / data['journals']['candidate_no_trade']
    assert _sha(journal) == data['journals']['candidate_no_trade_sha256']
    candidate_counts = Counter()
    no_trade_counts = Counter()
    no_trade_reasons = Counter()
    daily_candidates = Counter()
    total = 0
    with gzip.open(journal, 'rt', encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            total += 1
            hid = row['hypothesis_id']
            if row['event_type'] == 'CANDIDATE':
                candidate_counts[hid] += 1
                daily_candidates[(hid, int(row['signal_open_time']) // 86400)] += 1
            else:
                no_trade_counts[hid] += 1
                no_trade_reasons[(hid, row['reason'])] += 1
    assert total == data['journal_record_counts']['candidate_events'] + data['journal_record_counts']['no_trade_events']
    assert set(candidate_counts) == {'RDSI_CONT_01', 'RDSI_INV_01'}
    for hid in candidate_counts:
        assert candidate_counts[hid] == 3932
        assert no_trade_counts[hid] == 130660
        assert candidate_counts[hid] + no_trade_counts[hid] == 134592
        assert max(v for (family, _), v in daily_candidates.items() if family == hid) <= 3
        assert no_trade_reasons[(hid, 'NO_TRADE_SIDE_AMBIGUOUS')] == 1
        assert no_trade_reasons[(hid, 'NO_TRADE_SIDE_VOLUME_RECONCILIATION_FAILED')] == 7
        assert no_trade_reasons[(hid, 'NO_TRADE_DAILY_CAP')] == 27589


def test_all_cost_scenario_outcomes_and_overlap_exclusions_reconcile():
    data = _read(REPORT)
    journal = ROOT / 'reports/research' / data['journals']['all_cost_scenario_outcomes_and_exclusions']
    assert _sha(journal) == data['journals']['all_cost_scenario_outcomes_and_exclusions_sha256']
    counts = Counter()
    with gzip.open(journal, 'rt', encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            counts[(row['cost_scenario'], row['hypothesis_id'], row['event_type'])] += 1
    assert sum(counts.values()) == 39320
    for scenario in ('20bps_RT', '30bps_RT', '32bps_RT', '40bps_RT', '50bps_RT'):
        for hid in ('RDSI_CONT_01', 'RDSI_INV_01'):
            summary = data['cost_scenarios'][hid][scenario]
            assert counts[(scenario, hid, 'OUTCOME')] == summary['resolved'] + summary['censored'] + summary['unscorable']
            assert counts[(scenario, hid, 'OVERLAP_EXCLUSION')] == summary['overlap_exclusions']
            assert summary['resolved'] + summary['overlap_exclusions'] == 3932


def test_both_hypotheses_fail_every_frozen_acceptance_gate():
    data = _read(REPORT)
    assert data['status'] == 'DISCOVERY_SCORED_RESEARCH_ONLY'
    assert data['primary_scenario'] == '40bps_RT'
    for hid in ('RDSI_CONT_01', 'RDSI_INV_01'):
        for scenario in ('20bps_RT', '30bps_RT', '32bps_RT', '40bps_RT', '50bps_RT'):
            result = data['cost_scenarios'][hid][scenario]
            assert result['net_win_rate'] < 0.90
            assert result['wilson_95'][0] < 0.90
            assert result['mean_net_r'] < 0
            assert result['net_profit_factor'] < 1
        primary = data['cost_scenarios'][hid]['40bps_RT']
        bootstrap = primary['month_block_bootstrap']
        assert bootstrap['iterations'] == 10000
        assert bootstrap['seed'] == 20261221
        assert bootstrap['one_sided_p_value'] == 1.0
        assert bootstrap['ci_95_percentile'][1] < 0
        assert primary['resolved'] >= 100
    assert data['interpretation']['promoted'] is False
    assert data['authority']['research_only'] is True
    assert data['authority']['production_authority'] is False
    assert data['authority']['mother_decision_authority'] is False
    assert data['authority']['paper_activation'] is False
    assert data['authority']['execution_enabled'] is False
    assert data['authority']['orders_placed'] is False
