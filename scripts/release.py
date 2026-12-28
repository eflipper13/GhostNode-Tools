"""Validate release metadata and build checksummed source archives."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import subprocess
import sys
import tarfile
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


ROOT = Path(__file__).resolve().parents[1]
HASH_PATTERN = re.compile(r"--hash=sha256:[0-9a-f]{64}\Z")
LOCK_PATTERN = re.compile(
    r"(?P<name>[A-Za-z0-9_.-]+)==(?P<version>[^\s]+)"
    r"(?P<hashes>(?:\s+--hash=sha256:[0-9a-f]{64})+)\Z"
)
STABLE_HEADING = re.compile(r"^## (?P<version>[0-9]+\.[0-9]+\.[0-9]+)\s*$", re.M)


@dataclass(frozen=True)
class ReleaseMetadata:
    package_version: str
    stable_version: str
    locked_packages: int


def parse_lock(text: str) -> dict[str, Version]:
    """Return exact, hash-locked package versions or reject the lock file."""
    locked: dict[str, Version] = {}
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = LOCK_PATTERN.fullmatch(line)
        if match is None:
            raise ValueError(f"requirements.lock line {line_number} is not exactly pinned with SHA-256 hashes")
        hashes = re.findall(r"--hash=sha256:[0-9a-f]{64}", match.group("hashes"))
        if not hashes or any(HASH_PATTERN.fullmatch(item) is None for item in hashes):
            raise ValueError(f"requirements.lock line {line_number} has invalid hashes")
        name = canonicalize_name(match.group("name"))
        if name in locked:
            raise ValueError(f"requirements.lock contains duplicate package {name}")
        locked[name] = Version(match.group("version"))
    if not locked:
        raise ValueError("requirements.lock is empty")
    return locked


def validate_version_policy(
    package_version: str,
    module_version: str,
    changelog_stable_version: str,
    readme_stable_version: str,
) -> None:
    """Ensure package, module, latest changelog, and README lifecycle agree."""
    if package_version != module_version:
        raise ValueError("pyproject.toml and ghostnode.__version__ do not match")
    package = Version(package_version)
    stable = Version(changelog_stable_version)
    readme_stable = Version(readme_stable_version)
    if stable != readme_stable:
        raise ValueError("README stable release reference does not match the latest stable changelog section")
    if package.is_devrelease or package.is_prerelease:
        if package <= stable or Version(package.base_version) <= stable:
            raise ValueError("development or candidate package version must be newer than the latest stable release")
    elif package != stable:
        raise ValueError("stable package version must match the latest stable changelog section")


def _validate_requirements(requirements: list[str], locked: dict[str, Version], source: str) -> None:
    for requirement_text in requirements:
        requirement = Requirement(requirement_text)
        name = canonicalize_name(requirement.name)
        version = locked.get(name)
        if version is None:
            raise ValueError(f"{source} requirement {requirement.name} is missing from requirements.lock")
        if requirement.specifier and version not in requirement.specifier:
            raise ValueError(f"requirements.lock pins {requirement.name}={version}, outside {requirement.specifier}")


def validate_metadata(root: Path = ROOT) -> ReleaseMetadata:
    """Check project versions, stable release references, and locked dependencies."""
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    package_version = project["version"]
    module_text = (root / "ghostnode" / "__init__.py").read_text(encoding="utf-8")
    module_match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']\s*$', module_text, re.M)
    if module_match is None:
        raise ValueError("ghostnode.__version__ declaration is missing")

    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## (Unreleased|[0-9]+\.[0-9]+\.[0-9]+)\s*$", changelog, re.M)
    if not headings or headings[0] != "Unreleased":
        raise ValueError("CHANGELOG.md must begin with an Unreleased section")
    stable_versions = [heading for heading in headings[1:] if heading != "Unreleased"]
    if not stable_versions:
        raise ValueError("CHANGELOG.md has no stable release section")

    readme = (root / "README.md").read_text(encoding="utf-8")
    stable_match = re.search(r"^Latest published stable release: `v([^`]+)`$", readme, re.M)
    if stable_match is None:
        raise ValueError("README.md must identify the latest published stable release")
    validate_version_policy(package_version, module_match.group(1), stable_versions[0], stable_match.group(1))

    install = (root / "INSTALL.md").read_text(encoding="utf-8")
    if f"The latest published stable release is `v{stable_match.group(1)}`" not in install:
        raise ValueError("INSTALL.md stable release reference does not match README")

    locked = parse_lock((root / "requirements.lock").read_text(encoding="utf-8"))
    _validate_requirements(project.get("dependencies", []), locked, "project")
    build_system = pyproject.get("build-system", {})
    if build_system.get("build-backend") != "setuptools.build_meta":
        raise ValueError("build backend must be setuptools.build_meta")
    _validate_requirements(build_system.get("requires", []), locked, "build-system")
    if any(canonicalize_name(Requirement(item).name) == "playwright" for item in project.get("dependencies", [])):
        raise ValueError("Playwright must remain isolated from application runtime dependencies")
    return ReleaseMetadata(package_version, stable_versions[0], len(locked))


def _is_forbidden_archive_path(path: PurePosixPath) -> bool:
    name = path.name.lower()
    if any(part.lower() in {".git", ".venv", "venv", "node_modules", "test-results", ".playwright-browsers"} for part in path.parts):
        return True
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if name.endswith((".sqlite", ".sqlite3", ".db", ".wal", ".shm", ".pem", ".key", ".cookie", ".bak")):
        return True
    if name.endswith(".lock") and name not in {"requirements.lock", "requirements-browser.lock"}:
        return True
    return name in {"wallet.dat", "rpcauth", "sha256sums"}


def validate_archive_bytes(archive_bytes: bytes, expected_root: str) -> int:
    """Reject unsafe/private paths and verify core source files are present."""
    root = PurePosixPath(expected_root)
    found: set[str] = set()
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as archive:
        members = archive.getmembers()
        if not members:
            raise ValueError("source archive is empty")
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != root.name:
                raise ValueError(f"unsafe archive path: {member.name}")
            if _is_forbidden_archive_path(path):
                raise ValueError(f"private or generated path in source archive: {member.name}")
            if member.issym() or member.islnk():
                target = PurePosixPath(member.linkname)
                if target.is_absolute() or ".." in target.parts:
                    raise ValueError(f"unsafe archive link: {member.name}")
            if member.isfile():
                found.add(str(path.relative_to(root)))
    required = {"README.md", "LICENSE", "pyproject.toml", "requirements.lock", "ghostnode/__init__.py"}
    missing = required - found
    if missing:
        raise ValueError("source archive is missing required files: " + ", ".join(sorted(missing)))
    return len(members)


def source_archive_bytes(commit_sha: str, root: Path = ROOT, version: str | None = None) -> tuple[bytes, str]:
    """Create deterministic gzip-compressed git-archive bytes for one commit."""
    if re.fullmatch(r"[0-9a-f]{40}", commit_sha) is None:
        raise ValueError("commit must be a full 40-character lowercase SHA")
    metadata = validate_metadata(root)
    version = version or metadata.package_version
    if version != metadata.package_version:
        raise ValueError("archive version must match package metadata")
    resolved = subprocess.check_output(
        ["git", "rev-parse", "--verify", f"{commit_sha}^{{commit}}"], cwd=root, text=True
    ).strip()
    if resolved != commit_sha:
        raise ValueError("requested source SHA did not resolve exactly")

    archive_root = f"ghostnode-tools-{version}-src-{commit_sha[:12]}"
    tar_bytes = subprocess.check_output(
        ["git", "archive", "--format=tar", f"--prefix={archive_root}/", commit_sha], cwd=root
    )
    validate_archive_bytes(tar_bytes, archive_root)
    output = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
        compressed.write(tar_bytes)
    compressed_bytes = output.getvalue()
    validate_archive_bytes(gzip.decompress(compressed_bytes), archive_root)
    return compressed_bytes, archive_root


def build_source_archive(commit_sha: str, output_dir: Path, root: Path = ROOT) -> tuple[Path, Path, str]:
    """Build a clean-checkout source candidate and SHA256SUMS outside the repo."""
    output_dir = output_dir.expanduser().resolve()
    repository = root.resolve()
    if output_dir == repository or repository in output_dir.parents:
        raise ValueError("release output directory must be outside the source checkout")
    current_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if current_sha != commit_sha:
        raise ValueError("working checkout HEAD does not match the requested release SHA")
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=root, text=True
    )
    if dirty:
        raise ValueError("release source checkout is not clean")
    archive_bytes, archive_root = source_archive_bytes(commit_sha, root)
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / f"{archive_root}.tar.gz"
    manifest_path = output_dir / "SHA256SUMS"
    digest = hashlib.sha256(archive_bytes).hexdigest()
    expected_manifest = f"{digest}  {archive_path.name}\n"
    if archive_path.exists() and archive_path.read_bytes() != archive_bytes:
        raise ValueError(f"refusing to overwrite different candidate artifact: {archive_path.name}")
    if manifest_path.exists() and manifest_path.read_text(encoding="utf-8") != expected_manifest:
        raise ValueError("refusing to overwrite a different SHA256SUMS manifest")
    archive_path.write_bytes(archive_bytes)
    manifest_path.write_text(expected_manifest, encoding="utf-8")
    verified = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    if verified != digest:
        raise ValueError("candidate archive checksum verification failed")
    return archive_path, manifest_path, digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="validate package, stable-release, and dependency metadata")
    archive_parser = commands.add_parser("archive", help="build a SHA-256 verified source candidate")
    archive_parser.add_argument("--commit", required=True, help="exact full commit SHA")
    archive_parser.add_argument("--output-dir", required=True, type=Path, help="output directory outside the checkout")
    args = parser.parse_args(argv)
    try:
        metadata = validate_metadata()
        if args.command == "validate":
            print(f"Release metadata: PASS (package={metadata.package_version}, stable={metadata.stable_version}, locked={metadata.locked_packages})")
            return 0
        archive, manifest, digest = build_source_archive(args.commit, args.output_dir)
        print(f"Source candidate: {archive}")
        print(f"SHA256SUMS: {manifest}")
        print(f"sha256={digest}")
        return 0
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        print(f"Release validation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
