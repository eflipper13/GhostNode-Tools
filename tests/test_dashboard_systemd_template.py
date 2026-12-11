"""Regression checks for the system-level dashboard unit template."""

from pathlib import Path


DASHBOARD_UNIT = (
    Path(__file__).resolve().parents[1]
    / "deploy"
    / "ghostnode-dashboard@.service"
)


def test_dashboard_systemd_template_resolves_instance_user_paths():
    unit = DASHBOARD_UNIT.read_text(encoding="utf-8")

    assert "User=%i" in unit
    assert "Group=%i" in unit
    # In a *system* unit, %h is the manager's home (/root), not User=%i's.
    assert "%h" not in unit

    expected_paths = (
        "WorkingDirectory=/home/%i/ghostnode-tools",
        "EnvironmentFile=-/home/%i/.config/ghostnode-tools/%i.env",
        "ExecStart=/home/%i/ghostnode-tools/.venv/bin/python -m ghostnode web",
        "ReadWritePaths=/home/%i/.local/share/ghostnode-tools",
    )
    for entry in expected_paths:
        assert entry in unit

    # Verify a concrete, non-privileged instance name resolves consistently.
    rendered = unit.replace("%i", "testoperator")
    assert "/home/testoperator/" in rendered
    assert "/root/" not in rendered

def test_dashboard_wal_scoped_path_preserves_hardening_and_readonly_sql():
    unit = DASHBOARD_UNIT.read_text(encoding="utf-8")
    assert "ProtectSystem=strict" in unit
    assert "ProtectHome=read-only" in unit
    assert "NoNewPrivileges=true" in unit
    writes = [line for line in unit.splitlines() if line.startswith("ReadWritePaths=")]
    assert writes == ["ReadWritePaths=/home/%i/.local/share/ghostnode-tools"]
    # SQLite's WAL readers may need to create -shm/-wal support files.
    # The dashboard itself must still open the database as read-only.
    source = (
        Path(__file__).resolve().parents[1]
        / "ghostnode"
        / "intelligence"
        / "views.py"
    ).read_text(encoding="utf-8")
    assert 'sqlite3.connect(f"file:{target}?mode=ro", uri=True)' in source
