
from datetime import datetime, timezone
from scripts.ops.hes_smart_cleanup_manager_v1 import _select_latest_full_snapshot, _classify_restore_evidence
from scripts.ops.hes_restic_retention_plan_v1 import EXPECTED_HOST, EXPECTED_TAG, REQUIRED_FULL_PATHS
NOW=datetime(2026,12,4,12,0,tzinfo=timezone.utc)
def snap(sid,when,paths): return {"id":sid,"time":when,"hostname":EXPECTED_HOST,"tags":[EXPECTED_TAG],"paths":list(paths)}
def test_selects_current_61_root_snapshot_by_shared_contract():
 paths=set(REQUIRED_FULL_PATHS)|{f"/var/lib/extra-{i}" for i in range(61-len(REQUIRED_FULL_PATHS))}; chosen=snap("current-61","2026-12-04T11:16:03Z",paths)
 assert len(chosen["paths"])==61
 assert _select_latest_full_snapshot([snap("old-43","2026-11-20T02:49:47Z",list(REQUIRED_FULL_PATHS)[:43]),chosen],now=NOW)==chosen
def test_rejects_snapshot_missing_required_root_even_if_count_is_61():
 paths=list(REQUIRED_FULL_PATHS); paths.pop(); paths.extend(f"/var/lib/extra-{i}" for i in range(61-len(paths)))
 assert len(paths)==61 and _select_latest_full_snapshot([snap("bad-61","2026-12-04T11:16:03Z",paths)],now=NOW) is None
def test_rejects_wrong_host_tag_and_future_snapshot():
 paths=set(REQUIRED_FULL_PATHS); future=snap("future","2026-12-04T12:10:00Z",paths); bad=dict(future,hostname="other")
 assert _select_latest_full_snapshot([future,bad],now=NOW) is None
def test_current_marker_is_scoped_not_full_restore_proof():
 ev={"schema":"hes_restic_restore_verification_v1","status":"PASS","snapshot_id":"current","checks":{"restic_restore":"PASS"},"restore_space_preflight":{"status":"PASS"},"release_files_verified":3143}
 got=_classify_restore_evidence(ev,"current"); assert got["latest_scoped_restore_matches"] is True and got["scoped_restore_status"]=="PASS"
 assert got["latest_full_restore_matches"] is False and got["full_restore_status"]=="NOT_PROVEN"
def test_old_snapshot_scoped_marker_does_not_match_current():
 ev={"schema":"hes_restic_restore_verification_v1","status":"PASS","snapshot_id":"old","checks":{"restic_restore":"PASS"},"restore_space_preflight":{"status":"PASS"}}
 got=_classify_restore_evidence(ev,"current"); assert not got["latest_scoped_restore_matches"] and not got["latest_full_restore_matches"]
def test_legacy_pass_cannot_be_promoted_to_full_restore():
 ev={"result":"PASS","restic_restore_verify":"PASS","temporary_target_cleanup":"PASS","snapshot_id":"current"}
 got=_classify_restore_evidence(ev,"current"); assert not got["latest_full_restore_matches"] and got["full_restore_status"]=="NOT_PROVEN"


def test_explicit_full_snapshot_proof_must_match_exact_snapshot():
 ev={"schema":"hes_restic_full_snapshot_restore_v1","status":"PASS","full_snapshot_restore":"PASS","temporary_target_cleanup":"PASS","snapshot_id":"current"}
 got=_classify_restore_evidence(ev,"current")
 assert got["latest_full_restore_matches"] is True and got["full_restore_status"]=="PASS"

def test_full_snapshot_proof_for_different_snapshot_is_rejected():
 ev={"schema":"hes_restic_full_snapshot_restore_v1","status":"PASS","full_snapshot_restore":"PASS","temporary_target_cleanup":"PASS","snapshot_id":"older"}
 got=_classify_restore_evidence(ev,"current")
 assert got["latest_full_restore_matches"] is False and got["full_restore_status"]=="NOT_PROVEN"


def test_rejects_near_future_naive_timestamp_and_missing_snapshot_id():
    paths = set(REQUIRED_FULL_PATHS)
    near_future = snap("near-future", "2026-12-04T12:02:00Z", paths)
    naive_time = snap("naive-time", "2026-12-04T11:59:00", paths)
    missing_id = snap("", "2026-12-04T11:59:00Z", paths)
    missing_id.pop("id")
    assert _select_latest_full_snapshot([near_future], now=NOW) is None
    assert _select_latest_full_snapshot([naive_time], now=NOW) is None
    assert _select_latest_full_snapshot([missing_id], now=NOW) is None
