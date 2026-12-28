"""Reject tracked text files containing secret-like literals.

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
_PATTERNS = (
    ("private-key", re.compile(_PRIVATE_KEY)),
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


def find_pattern_hits(content: str) -> list[tuple[int, str]]:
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
    return [f"{display}:{line}:{label}" for line, label in find_pattern_hits(content)]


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="scan an unpacked tree instead of tracked files")
    args = parser.parse_args(argv)
    if args.root is not None:
        issues = scan_root(args.root)
    else:
        issues = scan_tracked_files(Path(__file__).resolve().parents[1])
    if issues:
        print("Secret-like literals in tracked text files:", file=sys.stderr)
        # codeql[py/clear-text-logging-sensitive-data] issues hold only path, line and pattern label, never matched values
        print("\n".join(issues), file=sys.stderr)
        return 1
    print("Tracked secret scan: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
