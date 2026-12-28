from pathlib import Path

from scripts.check_tracked_artifacts import forbidden_paths

ROOT = Path(__file__).resolve().parents[1]


def test_approved_dependency_lockfile_is_allowed():
    assert forbidden_paths(["requirements.lock"]) == []


def test_runtime_sqlite_is_rejected():
    assert forbidden_paths(["data/example.sqlite3"]) == ["data/example.sqlite3"]


def test_runtime_lock_is_rejected():
    assert forbidden_paths(["data/example.lock"]) == ["data/example.lock"]


def test_environment_file_is_rejected():
    assert forbidden_paths([".env"]) == [".env"]


def test_environment_template_remains_allowed():
    assert forbidden_paths([".env.example"]) == []


def test_wallet_and_rpc_credential_files_are_rejected():
    for path in ("wallet.dat", "data/wallet.dat", "WALLET.DAT", "ghost.conf", "rpcauth"):
        assert forbidden_paths([path]) == [path], path


def test_key_cookie_and_certificate_files_are_rejected():
    for path in ("rpc.cookie", ".cookie", "cert.pem", "node.key", "TLS.KEY"):
        assert forbidden_paths([path]) == [path], path


def test_dependency_lockfile_still_allowed_despite_lock_patterns():
    assert forbidden_paths(["requirements.lock"]) == []
    assert forbidden_paths(["config/requirements.lock"]) == []
    assert forbidden_paths(["requirements-browser.lock"]) == []


def test_ci_workflow_runs_tracked_secret_scan():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "python scripts/check_tracked_secrets.py" in workflow
    assert workflow.index("check_tracked_artifacts.py") < workflow.index("check_tracked_secrets.py")
