import subprocess
from pathlib import Path

from waler21.config import get_project_root


def test_backup_script_dry_run(tmp_path: Path):
    root = get_project_root()
    script = root / "scripts" / "backup.ps1"
    assert script.exists()
    dest = tmp_path / "ssd-backup"
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-To",
            str(dest),
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert "[DryRun]" in proc.stdout
    assert not dest.exists()


def test_all_portability_scripts_present():
    root = get_project_root()
    for rel in (
        "scripts/setup.ps1",
        "scripts/backup.ps1",
        "scripts/rebuild.ps1",
        "scripts/build_release.ps1",
        "scripts/doctor.ps1",
        "scripts/uninstall.ps1",
        "waler.21.cmd",
        "scripts/posix/setup.sh",
        "scripts/posix/backup.sh",
        "scripts/posix/rebuild.sh",
        "scripts/posix/doctor.sh",
        "scripts/posix/uninstall.sh",
        "models/manifest.json",
        "uv.lock",
    ):
        assert (root / rel).exists(), f"Missing portability artifact: {rel}"
