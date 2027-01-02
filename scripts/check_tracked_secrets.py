"""Reject tracked text files containing secret-like or personal literals.

Beyond credentials this catches personal identifiers that must never
reach the public repository: operator hostname/username, email
addresses, tailnet and LAN addresses, home-directory paths, wallet
addresses and real chain identifiers (64-hex block hashes / txids
outside the hash-pinned dependency lockfiles). Synthetic fixture
identifiers built from a short repeating hex unit are allowed.

Reports only ``path:line:pattern-name`` pairs, never matched values.
Pattern fragments are assembled at runtime so this file does not itself
contain the literals it searches for.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_PREFIXES = (
    "gh" + "p_[A-Za-z0-9]{20,}",
    "gh" + "o_[A-Za-z0-9]{20,}",
    "gh" + "u_[A-Za-z0-9]{20,}",
    "gh" + "s_[A-Za-z0-9]{20,}",
    "gh" + "r_[A-Za-z0-9]{20,}",
    "gith" + "ub_pat_[A-Za-z0-9_]{20,}",
    "gl" + "pat-[A-Za-z0-9_\\-]{20,}",
    "xo" + "x[baprs]-[A-Za-z0-9-]{10,}",
    "AK" + "IA[0-9A-Z]{16}",
)
_PRIVATE_KEY = "-----BEGIN [A-Z0-9 ]*PRIV" + "ATE KEY-----"
_AUTH = "Author" + "ization:\\s*(?:token|Bearer)\\s+(\\S+)"
_KEYWORD = "tok" + "en|pass" + "word|pass" + "wd|sec" + "ret|api[_-]?key"
_KEYWORD_UPPER = ("TOK" + "EN", "PASS" + "WORD", "PASS" + "WD", "SEC" + "RET", "API")
_HEX_WORDS = (
    "tok" + "en",
    "pass" + "word",
    "pass" + "wd",
    "sec" + "ret",
    "api" + "_key",
    "api" + "-key",
    "author" + "ization",
    "credential",
    "bearer",
    "git" + "ea",
)
_HEX40 = re.compile(r"\b[0-9a-f]{40}\b")
_HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
_TAILNET_IP = re.compile(r"\b100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.\d{1,3}\.\d{1,3}\b")
_LAN_IP = re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b")
_HOME_PATH = re.compile(r"/home/([A-Za-z0-9._-]+)/")
_WALLET_ADDRESS = re.compile(r"\bG[1-9A-HJ-NP-Za-km-z]{33}\b")
_PERSONAL_HOST = "pi" + "-server-" + r"\d+"
_OPERATOR_USER = "etc" + "mc"
_EXAMPLE_LAN_IPS = {"192.168.1.100", "192.168.10.2"}
_EXAMPLE_HOME_USERS = {"testoperator", "user", "example", "operator"}
_EXAMPLE_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com"}
_HEX64_ALLOWLIST_FILES = {"requirements.lock", "requirements-browser.lock"}
_PATTERNS = (
    ("private-key", re.compile(_PRIVATE_KEY)),
    ("personal-hostname", re.compile(r"\b" + _PERSONAL_HOST + r"\b")),
    ("operator-username", re.compile(r"\b" + _OPERATOR_USER + r"\b")),
    ("known-prefix", re.compile("|".join(_PREFIXES))),
    ("authorization-literal", re.compile(_AUTH, re.IGNORECASE)),
    (
        "assignment-value",
        re.compile(r"\b(?:" + _KEYWORD + r")\b\s*[:=]\s*[\"']([^\"']{16,})[\"']", re.IGNORECASE),
    ),
)
_ENV_LINE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*([^\s\"'()]{16,})")
_BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".gz", ".zip", ".whl", ".so", ".bin"}


def _is_placeholder(value: str) -> bool:
    raw = value.strip().strip("\"'`,;")
    lowered = raw.lower()
    if raw.startswith("$") or "${" in raw:
        return True
    if lowered.startswith(("test-", "test_", "synthetic", "example", "placeholder", "changeme")):
        return True
    if any(marker in lowered for marker in ("synthetic", "example", "placeholder", "changeme")):
        return True
    if raw.startswith("<") and raw.endswith(">"):
        return True
    if raw and set(raw) <= {"0"}:
        return True
    return bool(raw) and set(lowered) <= {"x", "*"}


def _is_synthetic_hex64(value: str) -> bool:
    """True for obvious fixture identifiers built from a repeating unit."""
    return any(value == value[:unit] * (64 // unit) for unit in (1, 2, 4))


def find_pattern_hits(content: str, path: str = "") -> list[tuple[int, str]]:
    """Return sorted (line_number, pattern_name) hits for one blob."""
    hits: set[tuple[int, str]] = set()
    for number, line in enumerate(content.splitlines(), 1):
        for label, pattern in _PATTERNS:
            for match in pattern.finditer(line):
                value = match.group(1) if match.groups() else match.group(0)
                if label in ("authorization-literal", "assignment-value") and _is_placeholder(value):
                    continue
                if label == "known-prefix" and _is_placeholder(match.group(0)):
                    continue
                hits.add((number, label))
                break
        env_match = _ENV_LINE.match(line)
        if env_match:
            env_name, value = env_match.group(1), env_match.group(2)
            is_path_setting = env_name.endswith(("_FILE", "_PATH", "_DIR"))
            if (
                not is_path_setting
                and any(word in env_name for word in _KEYWORD_UPPER)
                and not _is_placeholder(value)
            ):
                hits.add((number, "env-assignment"))
        if _HEX40.search(line) and any(word in line.lower() for word in _HEX_WORDS):
            hits.add((number, "hex-with-keyword"))
        if Path(path).name not in _HEX64_ALLOWLIST_FILES:
            if any(not _is_synthetic_hex64(m.group(0)) for m in _HEX64.finditer(line)):
                hits.add((number, "chain-identifier-hex64"))
        for match in _EMAIL.finditer(line):
            if match.group(1).lower() not in _EXAMPLE_EMAIL_DOMAINS:
                hits.add((number, "email-address"))
                break
        if _TAILNET_IP.search(line):
            hits.add((number, "tailnet-ip"))
        if any(m.group(0) not in _EXAMPLE_LAN_IPS for m in _LAN_IP.finditer(line)):
            hits.add((number, "lan-ip"))
        if any(m.group(1) not in _EXAMPLE_HOME_USERS for m in _HOME_PATH.finditer(line)):
            hits.add((number, "home-path"))
        if _WALLET_ADDRESS.search(line):
            hits.add((number, "wallet-address"))
    return sorted(hits)


def _read_content(path: Path) -> str | None:
    if path.suffix.lower() in _BINARY_SUFFIXES:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _scan_file(path: Path, display: str) -> list[str]:
    content = _read_content(path)
    if content is None:
        return []
    return [f"{display}:{line}:{label}" for line, label in find_pattern_hits(content, display)]


def scan_tracked_files(root: Path) -> list[str]:
    root = root.resolve()
    output = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    issues: list[str] = []
    for relative in output.decode().split("\0"):
        if relative:
            issues.extend(_scan_file(root / relative, relative))
    return sorted(issues)


def scan_root(root: Path) -> list[str]:
    root = root.resolve()
    issues: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.relative_to(root).parts:
            continue
        issues.extend(_scan_file(path, str(path.relative_to(root))))
    return sorted(issues)


def scan_staged_files(root: Path) -> list[str]:
    """Scan the staged blobs (pre-commit): exactly what would be committed."""
    root = root.resolve()
    output = subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", "-z", "--diff-filter=ACM"], cwd=root
    )
    issues: list[str] = []
    for relative in output.decode().split("\0"):
        if not relative or Path(relative).suffix.lower() in _BINARY_SUFFIXES:
            continue
        blob = subprocess.check_output(["git", "show", f":{relative}"], cwd=root)
        try:
            content = blob.decode("utf-8")
        except UnicodeDecodeError:
            continue
        issues.extend(
            f"{relative}:{line}:{label}" for line, label in find_pattern_hits(content, relative)
        )
    return sorted(issues)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="scan an unpacked tree instead of tracked files")
    parser.add_argument("--staged", action="store_true", help="scan staged blobs (pre-commit hook)")
    args = parser.parse_args(argv)
    if args.staged:
        issues = scan_staged_files(Path.cwd())
    elif args.root is not None:
        issues = scan_root(args.root)
    else:
        issues = scan_tracked_files(Path(__file__).resolve().parents[1])
    if issues:
        print("Secret-like or personal literals in text files:", file=sys.stderr)
        # codeql[py/clear-text-logging-sensitive-data] issues hold only path, line and pattern label, never matched values
        print("\n".join(issues), file=sys.stderr)
        return 1
    print("Secret and privacy scan: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
