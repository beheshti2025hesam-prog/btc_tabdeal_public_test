#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
PATH=/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin
ROOT=/opt/hes-trade-agent
OUT=/var/backups/hes-trade-agent/offsite-staging
KEY=/root/.config/hes-backup/passphrase
REMOTE='hesdropbox:HES Trade Agent Backups'
CORE_NAME='hes-recovery-core-latest.tar.zst.gpg'
CAND_NAME='hes-nongit-candidate-content-latest.tar.zst.gpg'
STRATEGY_REF='refs/heads/feat/strategy-opportunity-diagnostic-v1'
MARKER=/srv/hes-evidence/operations/storage-lifecycle/dropbox/core-restore-verification.json
EVIDENCE_SAMPLE='srv/hes-evidence/operations/storage-lifecycle/2026-11-22T0842Z/audit-manifest.json'
LOCK=/run/lock/hes-dropbox-offsite-cycle.lock
mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo 'OFFSITE_CYCLE_ALREADY_RUNNING; no action'; exit 0; }
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
LOG="$OUT/offsite-cycle-$STAMP.log"
exec > >(tee -a "$LOG") 2>&1

need() { command -v "$1" >/dev/null 2>&1 || { echo "MISSING_COMMAND=$1"; exit 80; }; }
for c in rclone python3 sha256sum flock awk grep stat git; do need "$c"; done
[[ -s "$KEY" && -d "$ROOT" && -d /srv/hes-evidence ]] || { echo 'OFFSITE_PREFLIGHT_REQUIRED_INPUT_MISSING'; exit 81; }
RESTORE_TMP="$OUT/restore-tmp"
mkdir -p "$RESTORE_TMP"

# Hard gate: include both HES Dropbox roots and every retained file revision.
# Reserve the full worst-case staged generation (core + candidate + sidecars).
# An incomplete revision inventory or over-cap footprint stops before any remote write.
CAP_REPORT="$OUT/dropbox-retained-footprint-preflight-$STAMP.json"
if ! /usr/bin/python3 "$ROOT/scripts/ops/hes_dropbox_smart_retention_v1.py" \
  --assert-write-cap --reserve-bytes 380010000 --output "$CAP_REPORT"; then
  echo "DROPBOX_WRITE_BLOCKED retained-footprint gate failed; report=$CAP_REPORT"
  exit 90
fi
chmod 0700 "$RESTORE_TMP"

# Secondary canonical-folder projection gate; the global retained-version gate above is authoritative.
prebuild_capacity_check() {
  local snapshot="$OUT/remote-prebuild-capacity-$STAMP.json"
  rclone lsjson "$REMOTE" --recursive --files-only > "$snapshot"
  python3 - "$snapshot" <<'PY_CAP'
import json,sys
items=json.load(open(sys.argv[1])); sizes={x.get('Path'):int(x.get('Size',0)) for x in items if not x.get('IsDir')}
core='hes-recovery-core-latest.tar.zst.gpg'
if core not in sizes: raise SystemExit('REMOTE_CANONICAL_CORE_MISSING; fail closed before build')
current=sum(sizes.values()); projected=current-sizes[core]+360_000_000+10_000
print(f'PREBUILD_REMOTE_CAPACITY current_bytes={current} projected_worst_case_bytes={projected} cap_bytes=400000000')
if projected>400_000_000: raise SystemExit(30)
PY_CAP
}
if ! prebuild_capacity_check; then
  echo 'PREBUILD_CAPACITY_REQUIRES_KNOWN_OBJECT_RETENTION; using previously restore-verified canonical core'
  /usr/local/sbin/hes-dropbox-smart-retention-apply
  prebuild_capacity_check || { echo 'PREBUILD_REMOTE_CAPACITY_REJECTED'; exit 91; }
fi

if [[ "${HES_OFFSITE_CYCLE_USE_EXISTING:-0}" == 1 ]]; then
  ARCHIVE=${HES_OFFSITE_CYCLE_ARCHIVE:?set HES_OFFSITE_CYCLE_ARCHIVE when reusing a tested archive}
  [[ -s "$ARCHIVE" && -s "$ARCHIVE.manifest.txt" ]] || { echo 'EXISTING_ARCHIVE_OR_MANIFEST_MISSING'; exit 82; }
  echo "CYCLE_MODE=VERIFY_EXISTING archive=$ARCHIVE"
else
  BUILD_LOG="$OUT/build-$STAMP.log"
  echo "CYCLE_MODE=BUILD_NEW build_log=$BUILD_LOG"
  bash "$ROOT/scripts/ops/hes_dropbox_offsite_build_v2.sh" > "$BUILD_LOG" 2>&1 || { tail -n 100 "$BUILD_LOG"; exit 83; }
  BUILD_LINE=$(grep '^BUILD_OK file=' "$BUILD_LOG" | tail -n 1)
  [[ -n "$BUILD_LINE" ]] || { tail -n 100 "$BUILD_LOG"; echo 'BUILD_OK_MARKER_MISSING'; exit 84; }
  ARCHIVE=${BUILD_LINE#BUILD_OK file=}; ARCHIVE=${ARCHIVE%% *}
  [[ -s "$ARCHIVE" && -s "$ARCHIVE.manifest.txt" && -s "$ARCHIVE.sha256" ]] || { echo 'BUILDER_OUTPUT_INCOMPLETE'; exit 85; }
fi

MANIFEST="$ARCHIVE.manifest.txt"
manifest_value() { awk -v key="$1" 'index($0,key ": ")==1 {print substr($0,length(key)+3); exit}' "$MANIFEST"; }
ACTIVE=$(manifest_value 'Active release')
ROLLBACK=$(manifest_value 'Rollback release')
DASHBOARD=$(manifest_value 'Dashboard release')
PRECISION=$(manifest_value 'Precision release')
DIFF_REL=$(manifest_value 'Differential worktree snapshot')
[[ -n "$ACTIVE" && -n "$ROLLBACK" && -n "$DASHBOARD" && -n "$PRECISION" && -n "$DIFF_REL" ]] || { echo 'ARCHIVE_MANIFEST_MISSING_REQUIRED_REFERENCES'; exit 86; }
INV="/$DIFF_REL/non-git-candidates.json"
[[ -s "$INV" ]] || { echo "CANDIDATE_INVENTORY_MISSING=$INV"; exit 87; }
STRATEGY_COMMIT=$(git -C "$ROOT" rev-parse "$STRATEGY_REF")
[[ "$STRATEGY_COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo 'STRATEGY_REF_INVALID'; exit 88; }

# Rebuild a content-addressed sidecar from the exact differential inventory included in this core.
CAND="$OUT/$CAND_NAME"
python3 "$ROOT/scripts/ops/hes_nongit_candidate_bundle_v1.py" create --inventory "$INV" --output "$CAND" --key-file "$KEY"
CAND_RESTORE=$(mktemp -d "$RESTORE_TMP/hes-candidate-cycle-XXXXXX")
python3 "$ROOT/scripts/ops/hes_nongit_candidate_bundle_v1.py" restore --archive "$CAND" --key-file "$KEY" --target "$CAND_RESTORE"
# Restored candidate directory modes/owners are preserved for fidelity.
# This service intentionally lacks CAP_DAC_OVERRIDE; make only the disposable
# isolated restore tree root-owned, then grant root directory access before removal.
find "$CAND_RESTORE" -type d -exec chown root:root {} +
find "$CAND_RESTORE" -type d -exec chmod u+rwx {} +
rm -rf "$CAND_RESTORE"
test ! -e "$CAND_RESTORE"

# Real isolated full restore of the new core is mandatory before any remote replacement or pruning.
REPORT="$OUT/$(basename "$ARCHIVE").restore-report.json"
EVIDENCE_SHA=$(sha256sum "/$EVIDENCE_SAMPLE" | awk '{print $1}')
python3 "$ROOT/scripts/ops/hes_dropbox_core_restore_drill_v1.py" verify \
  --archive "$ARCHIVE" --key-file "$KEY" \
  --active-release "$ACTIVE" --rollback-release "$ROLLBACK" --dashboard-release "$DASHBOARD" --precision-release "$PRECISION" \
  --evidence-sample "$EVIDENCE_SAMPLE" --evidence-sha256 "$EVIDENCE_SHA" \
  --strategy-commit "$STRATEGY_COMMIT" --report "$REPORT" --temp-parent "$RESTORE_TMP"

# Build the machine-readable manifest and calculate exact remote folder projection before transfer.
CORE_SHA=$(sha256sum "$ARCHIVE" | awk '{print $1}')
CORE_BYTES=$(stat -c %s "$ARCHIVE")
CORE_SHA_FILE="$OUT/$CORE_NAME.sha256"
printf '%s  %s\n' "$CORE_SHA" "$CORE_NAME" > "$CORE_SHA_FILE"
CAND_SHA=$(sha256sum "$CAND" | awk '{print $1}')
CAND_BYTES=$(stat -c %s "$CAND")
CORE_JSON="$OUT/$CORE_NAME.manifest.json"
python3 "$ROOT/scripts/ops/hes_dropbox_cycle_manifest_v1.py" build-manifest --report "$REPORT" --candidate "$CAND" --output "$CORE_JSON"

REMOTE_LIST="$OUT/remote-preflight-$STAMP.json"
rclone lsjson "$REMOTE" --recursive --files-only > "$REMOTE_LIST"
python3 "$ROOT/scripts/ops/hes_dropbox_cycle_manifest_v1.py" capacity --remote-list "$REMOTE_LIST" --core-name "$CORE_NAME" --candidate-name "$CAND_NAME" --archive "$ARCHIVE" --candidate "$CAND" --core-json "$CORE_JSON" --cap 400000000


# Stage the new encrypted objects OUTSIDE the capped canonical folder. A full
# download + isolated restore from Dropbox staging must pass before promotion.
# The existing canonical generation remains untouched until this remote test passes.
STAGING_ROOT='hesdropbox:HES Trade Agent Backup Staging'
STAGE_DIR="$STAGING_ROOT/$STAMP"
STAGE_BYTES=$((CORE_BYTES + CAND_BYTES + $(stat -c %s "$CORE_SHA_FILE") + $(stat -c %s "$ARCHIVE.manifest.txt") + $(stat -c %s "$CORE_JSON") + $(stat -c %s "$CAND.sha256") + $(stat -c %s "$CAND.manifest.json")))
QUOTA_JSON="$OUT/dropbox-account-quota-$STAMP.json"
rclone about hesdropbox: --json > "$QUOTA_JSON"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); free=int(d.get("free",0)); need=int(sys.argv[2]); reserve=100_000_000; print(f"DROPBOX_ACCOUNT_PREFLIGHT free_bytes={free} stage_bytes={need} reserve_bytes={reserve}"); sys.exit(0 if free>=need+reserve else 31)' "$QUOTA_JSON" "$STAGE_BYTES"
rclone mkdir "$STAGE_DIR"

# Upload all required artifacts into the isolated staging directory.
rclone copyto "$CAND" "$STAGE_DIR/$CAND_NAME" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$CAND.manifest.json" "$STAGE_DIR/$CAND_NAME.manifest.json" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$CAND.sha256" "$STAGE_DIR/$CAND_NAME.sha256" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$ARCHIVE" "$STAGE_DIR/$CORE_NAME" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$CORE_SHA_FILE" "$STAGE_DIR/$CORE_NAME.sha256" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$ARCHIVE.manifest.txt" "$STAGE_DIR/$CORE_NAME.manifest.txt" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$CORE_JSON" "$STAGE_DIR/$CORE_NAME.manifest.json" --ignore-times --dropbox-chunk-size 64M --stats=0

REMOTE_ARCHIVE="$OUT/.remote-restore-$STAMP-$CORE_NAME"
REMOTE_CAND="$OUT/.remote-restore-$STAMP-$CAND_NAME"
REMOTE_REPORT="$OUT/$(basename "$ARCHIVE").remote-restore-$STAMP.json"
rclone copyto "$STAGE_DIR/$CORE_NAME" "$REMOTE_ARCHIVE" --ignore-times --stats=0
rclone copyto "$STAGE_DIR/$CAND_NAME" "$REMOTE_CAND" --ignore-times --stats=0
REMOTE_CORE_SHA=$(sha256sum "$REMOTE_ARCHIVE" | awk '{print $1}')
REMOTE_CAND_SHA=$(sha256sum "$REMOTE_CAND" | awk '{print $1}')
[[ "$REMOTE_CORE_SHA" == "$CORE_SHA" ]] || { echo 'REMOTE_STAGING_CORE_SHA_MISMATCH'; exit 92; }
[[ "$REMOTE_CAND_SHA" == "$CAND_SHA" ]] || { echo 'REMOTE_STAGING_CANDIDATE_SHA_MISMATCH'; exit 93; }

REMOTE_CAND_RESTORE=$(mktemp -d "$RESTORE_TMP/hes-candidate-remote-cycle-XXXXXX")
python3 "$ROOT/scripts/ops/hes_nongit_candidate_bundle_v1.py" restore --archive "$REMOTE_CAND" --key-file "$KEY" --target "$REMOTE_CAND_RESTORE"
find "$REMOTE_CAND_RESTORE" -type d -exec chown root:root {} + -exec chmod u+rwx {} +
rm -rf "$REMOTE_CAND_RESTORE"
test ! -e "$REMOTE_CAND_RESTORE"
python3 "$ROOT/scripts/ops/hes_dropbox_core_restore_drill_v1.py" verify \
  --archive "$REMOTE_ARCHIVE" --key-file "$KEY" \
  --active-release "$ACTIVE" --rollback-release "$ROLLBACK" --dashboard-release "$DASHBOARD" --precision-release "$PRECISION" \
  --evidence-sample "$EVIDENCE_SAMPLE" --evidence-sha256 "$EVIDENCE_SHA" \
  --strategy-commit "$STRATEGY_COMMIT" --report "$REMOTE_REPORT" --temp-parent "$RESTORE_TMP"

# Capture the current canonical generation locally for rollback before promotion.
ROLLBACK_TMP="$OUT/.rollback-$STAMP"
mkdir -m 0700 "$ROLLBACK_TMP"
ROLLBACK_NAMES=("$CORE_NAME" "$CORE_NAME.sha256" "$CORE_NAME.manifest.txt" "$CORE_NAME.manifest.json" "$CAND_NAME" "$CAND_NAME.sha256" "$CAND_NAME.manifest.json")
for name in "${ROLLBACK_NAMES[@]}"; do
  rclone copyto "$REMOTE/$name" "$ROLLBACK_TMP/$name" --ignore-times --stats=0
done
OLD_CORE_SHA=$(sha256sum "$ROLLBACK_TMP/$CORE_NAME" | awk '{print $1}')
printf '%s  %s\n' "$OLD_CORE_SHA" "$CORE_NAME" > "$ROLLBACK_TMP/$CORE_NAME.sha256"
OLD_CAND_SHA=$(sha256sum "$ROLLBACK_TMP/$CAND_NAME" | awk '{print $1}')
python3 - "$MARKER" "$ROLLBACK_TMP/$CORE_NAME.manifest.json" "$OLD_CORE_SHA" "$OLD_CAND_SHA" <<'PY_MARKER'
import json,sys
marker=json.load(open(sys.argv[1])); manifest=json.load(open(sys.argv[2])); old_core,old_candidate=sys.argv[3:5]
if marker.get('status')!='PASS' or marker.get('archive_sha256')!=old_core: raise SystemExit('CURRENT_CANONICAL_CORE_NOT_MATCHED_BY_VERIFIED_MARKER')
if manifest.get('archive_sha256')!=old_core: raise SystemExit('CURRENT_CORE_MANIFEST_HASH_MISMATCH')
if manifest.get('candidate_sidecar',{}).get('sha256')!=old_candidate: raise SystemExit('CURRENT_CANDIDATE_SIDECAR_NOT_BOUND_TO_CORE_MANIFEST')
PY_MARKER

# Controlled validation mode: complete local + remote staging restore checks,
# retain the staged generation and rollback copy, but do not alter canonical Dropbox files.
if [[ "${HES_OFFSITE_CYCLE_STOP_BEFORE_PROMOTION:-0}" == 1 ]]; then
  rm -f "$REMOTE_ARCHIVE" "$REMOTE_CAND"
  echo "REMOTE_STAGING_RESTORE=PASS STOP_BEFORE_PROMOTION=PASS canonical=UNCHANGED staging=$STAGE_DIR rollback=$ROLLBACK_TMP"
  exit 0
fi

rollback_remote() {
  echo 'PROMOTION_FAILED; restoring previous canonical Dropbox generation'
  for name in "${ROLLBACK_NAMES[@]}"; do
    rclone copyto "$ROLLBACK_TMP/$name" "$REMOTE/$name" --ignore-times --dropbox-chunk-size 64M --stats=0
  done
  [[ "$(rclone cat "$REMOTE/$CORE_NAME" | sha256sum | awk '{print $1}')" == "$OLD_CORE_SHA" ]]
  [[ "$(rclone cat "$REMOTE/$CAND_NAME" | sha256sum | awk '{print $1}')" == "$OLD_CAND_SHA" ]]
  echo 'CANONICAL_ROLLBACK_VERIFIED=PASS'
}

# Promote only after both remote staging downloads have passed real restoration.
# Candidate files move first; the core manifest/archive move last to bind the pair.
for name in "$CAND_NAME" "$CAND_NAME.manifest.json" "$CAND_NAME.sha256" "$CORE_NAME.sha256" "$CORE_NAME.manifest.txt" "$CORE_NAME.manifest.json" "$CORE_NAME"; do
  if ! rclone moveto "$STAGE_DIR/$name" "$REMOTE/$name" --ignore-times --stats=0; then
    rollback_remote || { echo 'CRITICAL: canonical rollback failed; preserve staging and rollback files'; exit 94; }
    exit 95
  fi
done
if [[ "$(rclone cat "$REMOTE/$CORE_NAME" | sha256sum | awk '{print $1}')" != "$CORE_SHA" || "$(rclone cat "$REMOTE/$CAND_NAME" | sha256sum | awk '{print $1}')" != "$CAND_SHA" ]]; then
  rollback_remote || { echo 'CRITICAL: canonical rollback failed after post-promotion hash mismatch'; exit 96; }
  exit 97
fi
# The temporary remote staging directory is now empty; remove only that exact run directory.
rclone rmdir "$STAGE_DIR"

# Refresh the small bootstrap helper only after the canonical archive is accepted.
sha256sum "$ROOT/scripts/hes-offsite-decompress.py" > "$OUT/hes-offsite-decompress.py.sha256"
rclone copyto "$ROOT/scripts/hes-offsite-decompress.py" "$REMOTE/hes-offsite-decompress.py" --ignore-times --dropbox-chunk-size 64M --stats=0
rclone copyto "$OUT/hes-offsite-decompress.py.sha256" "$REMOTE/hes-offsite-decompress.py.sha256" --ignore-times --dropbox-chunk-size 64M --stats=0

MARKER=/srv/hes-evidence/operations/storage-lifecycle/dropbox/core-restore-verification.json
python3 "$ROOT/scripts/ops/hes_dropbox_core_restore_drill_v1.py" finalize \
  --archive "$REMOTE_ARCHIVE" --report "$REMOTE_REPORT" --remote-path "$REMOTE/$CORE_NAME" \
  --archive-name "$CORE_NAME" --marker "$MARKER"
/usr/local/sbin/hes-dropbox-smart-retention-apply

FINAL_PLAN="$OUT/final-retention-$STAMP.json"
python3 "$ROOT/scripts/ops/hes_dropbox_smart_retention_v1.py" > "$FINAL_PLAN"
python3 - "$FINAL_PLAN" "$CORE_SHA" "$CAND_SHA" <<'PY'
import json,sys
p=json.load(open(sys.argv[1])); core,cand=sys.argv[2:4]
if p['current_total_bytes']>400_000_000: raise SystemExit('POST_PUBLISH_CAP_BREACH')
if p['class_counts']['PRUNE_AFTER_VERIFIED_CORE']!=0: raise SystemExit('POST_PUBLISH_REDUNDANT_OBJECTS_REMAIN')
print(json.dumps({'status':'PASS','total_bytes':p['current_total_bytes'],'under_400mb':True,'retained_unknown_count':p['class_counts']['KEEP_UNKNOWN'],'remaining_prune_count':p['class_counts']['PRUNE_AFTER_VERIFIED_CORE'],'core_sha256':core,'candidate_sha256':cand},sort_keys=True))
PY
rm -f "$REMOTE_ARCHIVE" "$REMOTE_CAND"
rm -rf "$ROLLBACK_TMP"
echo "OFFSITE_CYCLE_OK core=$CORE_NAME core_bytes=$CORE_BYTES candidate=$CAND_NAME candidate_bytes=$CAND_BYTES core_sha256=$CORE_SHA candidate_sha256=$CAND_SHA remote_restore=PASS"
