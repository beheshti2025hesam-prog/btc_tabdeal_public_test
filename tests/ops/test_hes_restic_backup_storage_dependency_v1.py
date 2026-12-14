from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy" / "systemd"
OPS = ROOT / "scripts" / "ops"


def test_restic_backup_runs_after_optional_storage_preflight_not_hard_dependency():
    dropin = (
        DEPLOY
        / "hes-restic-incremental-backup.service.d"
        / "20-smart-storage-preflight.conf"
    ).read_text()

    assert "[Unit]" in dropin
    assert "Wants=hes-smart-storage-maintenance.service" in dropin
    assert "After=hes-smart-storage-maintenance.service" in dropin
    assert "Requires=hes-smart-storage-maintenance.service" not in dropin


def test_backup_has_independent_health_and_free_space_gates():
    backup = (OPS / "hes_restic_incremental_backup_v1.sh").read_text()

    assert "/usr/local/sbin/hes-operational-healthcheck" in backup
    assert "MIN_FREE_BYTES=" in backup
    assert "RESTIC_DISK_GUARD_BLOCK" in backup
