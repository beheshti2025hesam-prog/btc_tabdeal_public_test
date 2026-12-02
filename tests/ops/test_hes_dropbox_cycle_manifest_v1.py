import hashlib
import json
from pathlib import Path
import pytest
from scripts.ops.hes_dropbox_cycle_manifest_v1 import build_manifest, capacity


def test_build_manifest_binds_restore_and_candidate_hash(tmp_path):
    report={
        'archive_sha256':'a'*64,'archive_bytes':123,'checks':{'gpg_decrypt':'PASS'},
        'release_results':[{'files_verified':2}], 'release_files_verified':2,
        'research_branch_ref':'refs/heads/feat/strategy-opportunity-diagnostic-v1',
        'research_branch_commit':'b'*40,'unsafe_paths':0,
        'evidence_sample':'srv/hes-evidence/a.json','evidence_sha256':'c'*64,
    }
    rp=tmp_path/'report.json'; rp.write_text(json.dumps(report))
    candidate=tmp_path/'candidate.gpg'; candidate.write_bytes(b'candidate-payload')
    output=tmp_path/'core.json'
    build_manifest(str(rp),str(candidate),str(output))
    got=json.loads(output.read_text())
    assert got['status']=='RESTORE_TESTED'
    assert got['archive_sha256']=='a'*64
    assert got['candidate_sidecar']['sha256']==hashlib.sha256(b'candidate-payload').hexdigest()


def _capacity_fixture(tmp_path, existing_total=1000):
    remote=tmp_path/'remote.json'
    rows=[{'Path':'hes-recovery-core-latest.tar.zst.gpg','Size':400},
          {'Path':'hes-nongit-candidate-content-latest.tar.zst.gpg','Size':100},
          {'Path':'unknown.md','Size':500}]
    remote.write_text(json.dumps(rows))
    archive=tmp_path/'core.gpg'; archive.write_bytes(b'new-core')
    Path(str(archive)+'.sha256').write_text('a'*64)
    Path(str(archive)+'.manifest.txt').write_text('manifest')
    candidate=tmp_path/'candidate.gpg'; candidate.write_bytes(b'candidate')
    Path(str(candidate)+'.sha256').write_text('b'*64)
    Path(str(candidate)+'.manifest.json').write_text('{}')
    core_json=tmp_path/'core.json'; core_json.write_text('{}')
    return remote,archive,candidate,core_json


def test_capacity_counts_replacement_not_duplicate_generation(tmp_path):
    remote,archive,candidate,core_json=_capacity_fixture(tmp_path)
    got=capacity(str(remote),'hes-recovery-core-latest.tar.zst.gpg',
        'hes-nongit-candidate-content-latest.tar.zst.gpg',str(archive),str(candidate),str(core_json),2000)
    assert got['existing_replaced_bytes']==500
    assert got['projected_bytes'] < got['current_bytes']


def test_capacity_fails_closed_when_projection_exceeds_cap(tmp_path):
    remote,archive,candidate,core_json=_capacity_fixture(tmp_path)
    with pytest.raises(SystemExit):
        capacity(str(remote),'hes-recovery-core-latest.tar.zst.gpg',
            'hes-nongit-candidate-content-latest.tar.zst.gpg',str(archive),str(candidate),str(core_json),500)
