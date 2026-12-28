from __future__ import annotations

import gzip
import hashlib
import io
import subprocess
import tarfile

import pytest

from scripts.release import (
    ROOT,
    _is_forbidden_archive_path,
    parse_lock,
    source_archive_bytes,
    validate_archive_bytes,
    validate_metadata,
    validate_version_policy,
)


def test_current_package_version_and_dependency_lock_are_consistent():
    metadata = validate_metadata(ROOT)

    assert metadata.package_version == "0.3.16"
    assert metadata.stable_version == "0.3.16"
    assert metadata.locked_packages > 0


def test_version_policy_rejects_mismatched_metadata_or_published_release_claims():
    with pytest.raises(ValueError, match="do not match"):
        validate_version_policy("0.3.6.dev0", "0.3.4", "0.3.4", "0.3.4")
    with pytest.raises(ValueError, match="README stable release reference"):
        validate_version_policy("0.3.6.dev0", "0.3.6.dev0", "0.3.4", "0.3.6")
    with pytest.raises(ValueError, match="newer than the latest stable"):
        validate_version_policy("0.3.4.dev0", "0.3.4.dev0", "0.3.4", "0.3.4")


def test_dependency_lock_rejects_unpinned_or_unhashed_entries():
    with pytest.raises(ValueError, match="exactly pinned with SHA-256"):
        parse_lock("fastapi>=0.100\n")
    with pytest.raises(ValueError, match="exactly pinned with SHA-256"):
        parse_lock("fastapi==0.162.5\n")


def test_source_archive_is_deterministic_and_matches_the_selected_git_tree():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    first, archive_root = source_archive_bytes(commit, ROOT)
    second, second_root = source_archive_bytes(commit, ROOT)

    assert first == second
    assert hashlib.sha256(first).digest() == hashlib.sha256(second).digest()
    assert archive_root == second_root
    assert archive_root.startswith("ghostnode-tools-0.3.16-src-")
    assert validate_archive_bytes(gzip.decompress(first), archive_root) > 0

    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(first)), mode="r:") as archive:
        names = {member.name for member in archive.getmembers()}
    assert f"{archive_root}/scripts/release.py" in names
    assert f"{archive_root}/docs/RELEASE_PROCESS.md" in names
    assert not any("/.git/" in name or name.endswith(".sqlite3") for name in names)


def test_source_archive_rejects_local_database_and_environment_paths():
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:") as archive:
        member = tarfile.TarInfo("ghostnode-tools-candidate/.env")
        member.size = 0
        archive.addfile(member, io.BytesIO())

    with pytest.raises(ValueError, match="private or generated path"):
        validate_archive_bytes(stream.getvalue(), "ghostnode-tools-candidate")


def test_browser_lockfile_is_allowed_in_source_archive():
    from pathlib import PurePosixPath

    assert not _is_forbidden_archive_path(PurePosixPath("requirements-browser.lock"))
    assert _is_forbidden_archive_path(PurePosixPath("other.lock"))


def test_project_does_not_add_qa_browser_tools_as_runtime_dependencies():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"playwright"' not in pyproject.lower()
    assert "playwright==1.66.1" in (ROOT / "requirements-browser.txt").read_text(encoding="utf-8")


def test_release_validation_rejects_stale_canonical_install_document(tmp_path):
    import shutil
    for name in ("pyproject.toml", "CHANGELOG.md", "README.md", "INSTALL.md", "requirements.lock", "ghostnode/__init__.py"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    (tmp_path / "INSTALL.md").write_text("The latest published stable release is `v0.0.1`.")
    with pytest.raises(ValueError, match="INSTALL.md stable release reference"):
        validate_metadata(tmp_path)
