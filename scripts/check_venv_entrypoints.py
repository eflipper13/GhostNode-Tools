"""Verify installed console entry points refer to the current venv location."""
from __future__ import annotations

import argparse
import os
from pathlib import Path


def invalid_entrypoints(venv: Path) -> list[str]:
    venv = venv.resolve()
    scripts = venv / "bin"
    if not scripts.is_dir():
        raise ValueError(f"missing virtual environment bin directory: {scripts}")
    invalid = []
    for path in scripts.iterdir():
        if not path.is_file() or path.is_symlink():
            continue
        try:
            first = path.open("rb").readline(4096)
        except OSError:
            invalid.append(path.name)
            continue
        if not first.startswith(b"#!"):
            continue
        command = first[2:].decode("utf-8", "replace").strip().split()
        interpreter = Path(command[0]) if command else Path("")
        if not interpreter.is_absolute() or not interpreter.exists() or not interpreter.is_relative_to(scripts):
            invalid.append(path.name)
    return sorted(invalid)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("venv", type=Path)
    args = parser.parse_args()
    invalid = invalid_entrypoints(args.venv)
    if invalid:
        print("Invalid venv entry points: " + ", ".join(invalid))
        return 1
    print("Virtual environment entry points: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
