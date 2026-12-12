# Offline recovery

Reinstall or recover GhostNode Tools from a reviewed ARM64 commit in a new
source directory. Keep runtime configuration and production data outside the
source checkout.

1. Check out the exact reviewed 40-character commit SHA and verify
   `git rev-parse HEAD`.
2. On Raspberry Pi ARM64 / Debian 13, create a Python 3.13 virtual environment.
3. Install `requirements.lock` with `--require-hashes` and the explicit PyPI
   index as described in `docs/INSTALLATION.md`.
4. Validate the clean source checkout and run `pip check`, the test suite and
   `compileall` before reviewing service activation.
5. For an existing installation, verify a private SQLite API backup and
   recovery plan before starting any database-writing service.

Do not copy production SQLite, wallet files, cookies, `ghost.conf`, locks, or
runtime reports into the release tree. Production migration and service
activation require a separate approved runbook.
