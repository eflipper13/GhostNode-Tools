"""Regression checks for the system-level staking collector unit template."""

from pathlib import Path


COLLECTOR_UNIT = (
    Path(__file__).resolve().parents[1]
    / "deploy"
    / "ghostnode-intelligence-collector@.service"
)


def test_collector_unit_uses_instance_user_paths_and_private_storage():
    unit = COLLECTOR_UNIT.read_text(encoding="utf-8")

    assert "User=%i" in unit
    assert "Group=%i" in unit
    # In a system unit, %h is the manager's home, not the instance user's.
    assert "%h" not in unit

    expected_paths = (
        "WorkingDirectory=/home/%i/ghostnode-tools",
        "EnvironmentFile=/home/%i/.config/ghostnode-tools/%i.env",
        "ExecStart=/home/%i/ghostnode-tools/.venv/bin/python -m ghostnode collector",
        "ReadWritePaths=/home/%i/.local/share/ghostnode-tools",
    )
    for entry in expected_paths:
        assert entry in unit

    rendered = unit.replace("%i", "testoperator")
    assert "/home/testoperator/" in rendered
    assert "/root/" not in rendered
    # Production collector storage must not be writable in the source tree.
    assert "ReadWritePaths=/home/%i/ghostnode-tools/data" not in unit


def test_collector_unit_does_not_depend_on_a_hardcoded_ghost_service():
    unit = COLLECTOR_UNIT.read_text(encoding="utf-8")

    assert "Requires=ghost.service" not in unit
    assert "After=ghost.service" not in unit
    assert "After=network-online.target" in unit
    assert "Wants=network-online.target" in unit
    assert "Restart=on-failure" in unit
    assert "ProtectSystem=strict" in unit
    assert "ProtectHome=read-only" in unit
    assert "NoNewPrivileges=true" in unit
