# Raspberry Pi ARM64 Installation and Operations

GhostNode Tools is supported and tested on Raspberry Pi ARM64 (aarch64)
running Debian 13 with Python 3.13. It is read-only with respect to Ghost Core
and wallet state. It does not unlock wallets, send transactions, or change node
configuration.

The latest published stable release is `v0.4.11`. Production installs must use
a reviewed, CI-verified commit SHA; an unspecified branch tip is not a stable
release identifier.

## Requirements

- Raspberry Pi 4 or compatible ARM64 Linux hardware;
- Debian 13 (trixie) ARM64 and Python 3.13 with `python3.13-venv`;
- Git and an operator-owned account with a conventional home at `/home/<user>`
  when using the supplied system-level systemd templates;
- Ghost Core and its local `ghost-cli` installed and managed separately when
  live RPC diagnostics or collection are needed.

Verify the architecture and Python runtime:

```bash
uname -m
python3.13 --version
```

Expected architecture is `aarch64`. Install prerequisites through the Debian
package manager when needed:

```bash
sudo apt update
sudo apt install -y git python3.13 python3.13-venv
```

## Install a reviewed commit

Choose the exact 40-character commit SHA that has passed review and required
CI. Do not install an unreviewed branch tip or an unspecified `main` revision.
The system-level service templates below expect the source checkout at
`/home/<user>/ghostnode-tools`; use an account with that conventional home
layout or adapt and verify a local unit outside the public source tree.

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
test -z "$(git status --porcelain)"
```

Create an isolated environment and install only the hash-locked dependencies
from the explicitly selected PyPI index:

```bash
python3.13 -m venv .venv
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL
export PIP_CONFIG_FILE=/dev/null
.venv/bin/python -m pip install --no-cache-dir \
  --index-url https://pypi.org/simple \
  --require-hashes -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps .
.venv/bin/python -m pip check
.venv/bin/python scripts/check_venv_entrypoints.py .venv
.venv/bin/python -m pytest -q
.venv/bin/python -m compileall -q ghostnode scripts
./.venv/bin/ghostnode --version
```

These commands describe a fresh, **non-editable** install from a reviewed source checkout. For actual production release deployments, follow [the release workflow](GITHUB_WORKFLOW.md): download the published source archive and `SHA256SUMS`, verify checksums, and install the verified archive unpacked outside the checkout. Do not use `pip install -e .` for production or move an existing `.venv` after installation.

The explicit index and disabled pip configuration prevent inherited
`PIP_EXTRA_INDEX_URL` or Raspberry Pi package-index settings from silently
changing dependency selection. Keep `--require-hashes`; never add an unverified
hash to the lock file.

## Keep runtime state private

Keep the SQLite database, WAL files, lock files, logs, backups and environment
configuration outside the source checkout. A typical private layout is:

```text
~/.config/ghostnode-tools/<user>.env
~/.local/share/ghostnode-tools/staking_intelligence.sqlite3
~/.local/share/ghostnode-tools/backups/
```

Restrict the environment file and backups to the service account. Do not put
wallet files, cookies, RPC passwords, tokens, private keys, seeds, or production
data in Git, the source directory, command arguments, or public reports.
GhostNode Tools uses the operator's existing read-only Ghost Core CLI access.

## Read-only diagnostics and dashboard

Run the local diagnostics from the virtual environment:

```bash
.venv/bin/ghostnode status --json
.venv/bin/ghostnode doctor --json
.venv/bin/ghostnode wallet status --json
.venv/bin/ghostnode init --json
```

Start a foreground localhost-only dashboard when needed:

```bash
.venv/bin/ghostnode web --host 127.0.0.1 --port 44678
```

The optional LAN mode binds localhost plus one explicitly assigned physical
LAN IPv4 address. Use `token_required` with a private token file. `trusted_lan`
is an explicit unauthenticated read-only mode for all reachable LAN clients;
plain HTTP does not provide confidentiality. Never bind to `0.0.0.0`, a public
address, or a virtual-overlay interface. For remote viewing, prefer a localhost
dashboard and an SSH tunnel.
In `token_required` mode, every LAN request, including the dashboard HTML and
its API calls, must carry the bearer token in an `Authorization` header. The
bundled browser UI does not prompt for or retain the token, so direct browser
use requires a client or proxy that supplies the header. For direct browser
access, explicitly select `trusted_lan` only after accepting that reachable LAN
clients can read the dashboard's data.

## Optional systemd services

The repository contains system-level templates. They assume an account with a
home directory at `/home/<user>`, keep `ProtectSystem=strict` and
`ProtectHome=read-only`, and grant writes only to
`/home/<user>/.local/share/ghostnode-tools`. The collector does not depend on a
particular Ghost Core unit name; it reports RPC unavailability and retries.
Confirm the instance paths and unit syntax before enabling either service.
Set `GHOSTNODE_SERVICE` in the private instance environment file to the actual
Ghost Core systemd unit name when host-health reporting needs it. Set
`GHOSTNODE_CLI_PATH`, `GHOSTNODE_DATADIR`, and the private database path there
when they differ from the documented defaults; never put credentials in the
unit file or command line.

For an account named `operator`, install and verify the dashboard unit:

```bash
OPERATOR=operator
sudo install -m 0644 deploy/ghostnode-dashboard@.service \
  /etc/systemd/system/ghostnode-dashboard@.service
sudo systemctl daemon-reload
sudo systemd-analyze verify "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl enable --now "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl status "ghostnode-dashboard@${OPERATOR}.service"
```

Set dashboard network options in the private instance environment file. Keep
the default localhost mode unless LAN access is explicitly reviewed.

The collector is separately opt-in. Before enabling it, use a test database
for a bounded `--once`, review the database location and write permissions, and
complete a verified backup and rollback rehearsal. The preflight does not open
or write SQLite:

```bash
.venv/bin/ghostnode collector --check \
  --db-path "$HOME/.local/share/ghostnode-tools/staking_intelligence.sqlite3"
```

After installing the template, verify the actual instance before activation:

```bash
sudo install -m 0644 deploy/ghostnode-intelligence-collector@.service \
  /etc/systemd/system/ghostnode-intelligence-collector@.service
sudo systemctl daemon-reload
sudo systemd-analyze verify "ghostnode-intelligence-collector@${OPERATOR}.service"
```

Run the collector only after database, locking, backup and resource-impact
review. It maintains a forward-only live chain cursor and uses an independent,
bounded, resumable wallet-history checkpoint. Wallet history is limited to
entries exposed by the wallet RPC; a pagination cap or unresolved evidence
never means full blockchain history has been indexed. Only `MATURED` and
`COMPLETE` rewards enter confirmed income.

## SQLite backup and restore

Do not use a raw file copy of an actively written WAL database as the
authoritative backup. A consistent copy can be made through SQLite's backup
API. Prefer a private backup directory with mode `0700` and backup files with
mode `0600`:

```bash
install -d -m 0700 "$HOME/.local/share/ghostnode-tools/backups"
umask 077
python3 - <<'PY'
import sqlite3

source = sqlite3.connect("file:/path/to/staking_intelligence.sqlite3?mode=ro", uri=True)
target = sqlite3.connect("/path/to/private-backups/staking-pre-upgrade.sqlite3")
source.backup(target)
target.close()
source.close()
PY
```

Verify the backup with `PRAGMA integrity_check`, `PRAGMA foreign_key_check`,
`PRAGMA user_version`, required table/record counts, chain cursor, history
checkpoint, and SHA-256. Store the report privately. To restore, stop only the
GhostNode Tools services that can write the database, validate the backup
first, and use SQLite's backup API from the verified backup into the intended
database path. Do not overwrite records written since the backup without first
assessing how to preserve them. Never stop Ghost Core as part of this process.

## Virtual environment entry points

Create a virtual environment directly at the path from which services and
operators will run it. Do not rename or move an installed environment: pip,
pytest and ghostnode console scripts embed their interpreter path in a shebang.
Before activation, run `python scripts/check_venv_entrypoints.py .venv` and
invoke `.venv/bin/ghostnode --version` from outside the checkout. For an
upgrade, stop only GhostNode services, keep the old environment at a separate
rollback path, create a **new** `.venv` at its final path, then install the
hash-locked requirements and package. Reuse the reviewed source archive and
restore the previous source/environment only if validation fails. A relocated
old environment needs recreation at `.venv` before its console scripts work.

## Upgrade and rollback

1. Record the current reviewed SHA, service health, schema version, chain
   cursor, history checkpoint, reward counts and snapshot count.
2. Verify the target commit is reviewed and has successful ARM64 CI.
3. Create and validate a private SQLite API backup before any database-writing
   change.
4. Stop only the GhostNode Tools services that must be stopped to replace
   application files. Keep Ghost Core running.
5. Check out the exact target SHA, verify `git rev-parse HEAD`, create a fresh
   Python 3.13 virtual environment directly at its final path, install the locked dependencies, and run
   the documented checks.
6. Start only the affected GhostNode Tools services and verify source parity,
   service health, LAN binding, API responses, database integrity, and normal
   collector progress.
7. Retain the prior application SHA and verified backup until the change is
   accepted.

If the new application fails, stop only the affected GhostNode Tools services
and restore the previous reviewed SHA. Restore the SQLite backup only when a
schema or data change requires it and after assessing records written since
the backup. Never reset the chain baseline, fabricate rewards, or modify
wallet/staking state. Do not restart Ghost Core.

## Troubleshooting

- `ghost-cli is unavailable`: set `GHOSTNODE_CLI_PATH` to an executable path.
- RPC errors: verify that Ghost Core is active and that the service account can
  use the existing local CLI/cookie permissions; do not unlock a wallet or
  alter RPC configuration to silence errors.
- Dashboard bind errors: use loopback or one explicitly assigned physical LAN
  IPv4 address and confirm it is assigned to the host.
- SQLite permission or lock errors: check the service account, private data
  directory and singleton lock. Do not delete database or lock files to bypass
  the error.
