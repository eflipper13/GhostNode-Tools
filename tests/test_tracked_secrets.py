"""Unit tests for the tracked-secret scanner.

Secret-like strings are assembled from fragments at runtime so this file
does not itself contain literals the scanner would flag.
"""
from pathlib import Path

from scripts.check_tracked_secrets import (
    find_pattern_hits,
    scan_root,
    scan_staged_files,
    scan_tracked_files,
)

ROOT = Path(__file__).resolve().parents[1]


def _names(text):
    return {name for _, name in find_pattern_hits(text)}


def test_detects_known_token_prefix():
    line = "value = '" + "gh" + "p_" + "Ab3dEf7Gh9" * 3 + "'"
    assert "known-prefix" in _names(line)


def test_detects_authorization_literal():
    line = "Author" + "ization: Bear" + "er " + "Ab3dEf7Gh9" * 3
    assert "authorization-literal" in _names(line)


def test_detects_quoted_secret_assignment():
    keyword = "api" + "_" + "key"
    line = keyword + ' = "s3cr3t' + '-value-' + '1234567890"'
    assert "assignment-value" in _names(line)


def test_detects_private_key_header():
    line = "-----BEGIN PRIV" + "ATE KEY-----"
    assert "private-key" in _names(line)


def test_detects_hex_secret_next_to_keyword():
    line = "Tok" + "en: " + "0123456789abcdef" * 2 + "01234567"
    assert "hex-with-keyword" in _names(line)


def test_detects_env_assignment_with_secret_value():
    line = "GIT" + "EA_TOKEN=" + "Ab3dEf7Gh9" * 4
    assert "env-assignment" in _names(line)


def test_allows_env_var_reference_and_placeholders():
    keyword = "tok" + "en"
    assert find_pattern_hits("GIT" + "EA_TOKEN=$" + "{GIT" + "EA_TOKEN}") == []
    assert find_pattern_hits(keyword + ' = "test-' + 'token"') == []
    assert find_pattern_hits(keyword + ' = "synthetic-' + 'value-123456789"') == []
    assert find_pattern_hits(keyword + ' = "' + "0" * 24 + '"') == []


def test_allows_plain_hex_without_keyword_and_path_settings():
    assert find_pattern_hits("commit " + "f" * 40) == []
    path_line = "SOME_" + "TOKEN_FILE=/private/path/example.token"
    assert find_pattern_hits(path_line) == []


def test_scan_root_reports_file_line_and_pattern(tmp_path):
    secret_line = "value = '" + "gh" + "o_" + "Ab3dEf7Gh9" * 3 + "'"
    (tmp_path / "leak.txt").write_text(secret_line + "\n")
    assert scan_root(tmp_path) == ["leak.txt:1:known-prefix"]


def test_tracked_tree_passes_secret_scan():
    assert scan_tracked_files(ROOT) == []


def test_detects_real_chain_identifier_hex64():
    import hashlib

    txid = hashlib.sha256(b"not-a-real-transaction").hexdigest()
    assert "chain-identifier-hex64" in _names(f'"txid": "{txid}"')


def test_allows_synthetic_hex64_and_lockfile_hashes():
    import hashlib

    assert find_pattern_hits('"hash": "' + "a1" * 32 + '"') == []
    assert find_pattern_hits('"hash": "' + "f" * 64 + '"') == []
    digest = hashlib.sha256(b"dependency").hexdigest()
    assert find_pattern_hits(f"--hash=sha256:{digest}", "requirements.lock") == []
    assert "chain-identifier-hex64" in _names(f"--hash=sha256:{digest}")


def test_detects_personal_identifiers():
    host = "pi" + "-server-" + "7"
    user = "etc" + "mc"
    assert "personal-hostname" in _names(f"host {host} is up")
    assert "operator-username" in _names(f"run as {user} please")
    assert "email-address" in _names("mail " + "someone" + "@" + "private-mail.example.org".replace(".example.org", ".org"))
    assert "tailnet-ip" in _names("addr " + "100." + "101.2.3")
    assert "lan-ip" in _names("addr " + "192.168." + "1.55")
    assert "home-path" in _names("path /" + "home/" + "realuser" + "/data")
    address = "G" + "1" * 33
    assert "wallet-address" in _names(f"stake {address}")


def test_allows_documented_examples():
    assert find_pattern_hits("addr " + "192.168." + "1.100") == []
    assert find_pattern_hits("path /" + "home/" + "testoperator" + "/data") == []
    assert find_pattern_hits("mail " + "dev" + "@" + "example.com") == []


def test_scan_staged_files_flags_staged_leak(tmp_path):
    import hashlib
    import subprocess

    subprocess.check_call(["git", "init", "-q"], cwd=tmp_path)
    txid = hashlib.sha256(b"staged-leak").hexdigest()
    (tmp_path / "fixture.json").write_text(f'{{"txid": "{txid}"}}\n')
    subprocess.check_call(["git", "add", "fixture.json"], cwd=tmp_path)
    assert scan_staged_files(tmp_path) == ["fixture.json:1:chain-identifier-hex64"]


def test_pre_commit_hooks_are_wired():
    config = (ROOT / ".pre-commit-config.yaml").read_text()
    assert "check_tracked_secrets.py --staged" in config
    assert "check_tracked_artifacts.py --staged" in config
    hook = ROOT / ".githooks" / "pre-commit"
    assert hook.stat().st_mode & 0o111
    assert "--staged" in hook.read_text()
