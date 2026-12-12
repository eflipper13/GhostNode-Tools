# Installation

GhostNode Tools supports Raspberry Pi ARM64 (aarch64) running Debian 13 with
Python 3.13. It uses read-only Ghost Core integration and does not unlock
wallets, create transactions, or change node settings.

The latest published stable release is `v0.3.2`. The newer `0.3.3.dev0`
version on `main` is an unpublished development snapshot. Install only an exact
reviewed commit with successful CI, as described below; do not treat a branch
tip or development version as a stable release.

## Install a reviewed revision

Choose the exact 40-character commit SHA that has passed review and required
CI. Do not install an unspecified branch tip.

```bash
GHOSTNODE_TOOLS_SHA='<reviewed-40-character-commit-sha>'
test "${#GHOSTNODE_TOOLS_SHA}" -eq 40
mkdir -p "$HOME"
git clone --no-checkout \
  https://github.com/eflipper13/GhostNode-Tools.git \
  "$HOME/ghostnode-tools"
git -C "$HOME/ghostnode-tools" checkout --detach "$GHOSTNODE_TOOLS_SHA"
cd "$HOME/ghostnode-tools"
test "$(git rev-parse HEAD)" = "$GHOSTNODE_TOOLS_SHA"
python3.13 -m venv .venv
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL
export PIP_CONFIG_FILE=/dev/null
.venv/bin/python -m pip install --no-cache-dir \
  --index-url https://pypi.org/simple \
  --require-hashes -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

The longer [installation and operations guide](docs/INSTALLATION.md) covers
private configuration, direct LAN dashboard access, systemd templates,
collector review, SQLite API backups, upgrades and rollback.

Keep the database, environment files, Ghost Core datadir, wallet files, RPC
credentials, tokens and backups outside the repository. Never restart Ghost
Core or change wallet/staking settings as part of GhostNode Tools installation.
