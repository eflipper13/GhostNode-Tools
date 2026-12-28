"""Unit tests for the tracked-secret scanner.

Secret-like strings are assembled from fragments at runtime so this file
does not itself contain literals the scanner would flag.
"""
from pathlib import Path

from scripts.check_tracked_secrets import find_pattern_hits, scan_root, scan_tracked_files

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
