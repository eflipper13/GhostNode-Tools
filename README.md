# GhostNode Tools

[Latest release](https://github.com/eflipper13/GhostNode-Tools/releases/latest)

Licensed under the MIT License. See [LICENSE](LICENSE).

Free, open-source, community-driven read-only CLI utilities and local
staking-intelligence views for Ghost Core. GhostNode Tools is supported and
tested on Raspberry Pi ARM64 (aarch64) running Debian Linux.
It is not an official Ghost Core component. It never sends transactions,
unlocks wallets, or changes node configuration.

Latest published stable release: `v0.3.2`

The package version on
`main` is `0.3.3.dev0`, a development snapshot that has not been published as
`v0.3.3`. See [the release process](docs/RELEASE_PROCESS.md) for version and
artifact policy.

## Requirements

- Raspberry Pi ARM64 (aarch64) running Debian 13;
- Python 3.13 and its virtual-environment package;
- a local virtual environment;
- Ghost Core CLI only when using live read-only integration.

v0.3.2 includes the reviewed trusted-LAN access option on top of the
configurable, validated dashboard network access introduced in v0.3.0. The portable
defaults are `ghost-cli`, `~/.ghost`, and wallet `ghostmain`; they can be
overridden with command options or environment variables.

## Usage

From this directory:

```bash
./bin/ghostnode --help
./bin/ghostnode system
./bin/ghostnode system --json
GHOSTNODE_CLI_PATH=/path/to/ghost-cli GHOSTNODE_DATADIR=/path/to/datadir ./bin/ghostnode status
./bin/ghostnode status --json
./bin/ghostnode doctor --json
./bin/ghostnode wallet status --json
./bin/ghostnode wallet setup --json
./bin/ghostnode init --json
```

Alternatively:

```bash
python3 -m ghostnode system --json
```

The command only reads host metrics. JSON always has a top-level `status` (`OK`,
`WARN`, `ERROR`, or `UNKNOWN`) and `data` object. Errors additionally include
`message`.

## Installation

For a complete Debian ARM64 installation guide, including isolated dependency
installation, read-only Ghost Core configuration, dashboard access, collector
review, troubleshooting and safe updates, see
[docs/INSTALLATION.md](docs/INSTALLATION.md).

## Documentation

- [INSTALL.md](INSTALL.md) - short Debian ARM64 installation workflow.
- [docs/INSTALLATION.md](docs/INSTALLATION.md) - complete installation and safe
  update guide.
- [CONFIGURATION.md](CONFIGURATION.md) - environment variables and defaults.
- [SECURITY.md](SECURITY.md) - read-only, credential, wallet, and network
  boundaries.
- [docs/GHOST_CORE_SETUP.md](docs/GHOST_CORE_SETUP.md) - detection, setup
  guidance, and first-run workflow.
- [docs/staking-intelligence.md](docs/staking-intelligence.md) - current
  collector, storage, locking, and reward design.
- [CHANGELOG.md](CHANGELOG.md) - public release history.
- [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md) - version policy,
  candidate archives, checksums, installation, and rollback.

## Tests

Run tests with the Python 3.13 virtual environment created by the installation
guide: `.venv/bin/python -m pytest -q`.

Chromium browser tests use the isolated `requirements-browser.txt` QA dependency
and a Playwright-pinned browser build. Run them only in a disposable ARM64 test
environment, never on a production node. See
[docs/BROWSER_QA.md](docs/BROWSER_QA.md) for local and CI instructions.

## Local dashboard

Install dependencies in a local virtual environment only:

```bash
python3.13 -m venv .venv
. .venv/bin/activate
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL
export PIP_CONFIG_FILE=/dev/null
python -m pip install --no-cache-dir \
  --index-url https://pypi.org/simple \
  --require-hashes -r requirements.lock
python -m pip install --no-build-isolation --no-deps -e .
./bin/ghostnode web --host 127.0.0.1 --port 44678
```

On Raspberry Pi, pip may be configured with piwheels as an additional
package index. `--index-url` alone does not remove that extra index. The
command above disables inherited pip configuration and index environment
variables for this invocation, selects PyPI explicitly, and keeps SHA256
verification enabled. Do not copy unknown wheel hashes into the lock file
or bypass `--require-hashes`.

The dashboard is read-only and defaults to `127.0.0.1:44678`. It can optionally
bind exactly one explicitly assigned private LAN IPv4 address in addition to
localhost. Wildcard, multicast, public, loopback-as-LAN, and IPv6 addresses are
rejected. LAN mode defaults to `token_required`, using a private bearer token
file; there is no default password and plain HTTP does not provide
confidentiality. An explicitly selected `trusted_lan` mode permits
unauthenticated read-only access to every client that can reach the configured
private address. Keep LAN access on a
trusted network or use HTTPS/SSH tunneling as appropriate.
Every LAN request, including the dashboard page, must carry the bearer token in
an `Authorization` header. The bundled browser UI does not prompt for or retain
that token, so `token_required` needs a client or proxy that can add the header.
For direct browser access, explicitly choose `trusted_lan` after reviewing its
read-only data exposure; otherwise keep localhost mode and use an SSH tunnel.

The dashboard uses Overview, Staking, History and System tabs. Overview
summarizes node, synchronization, staking readiness and collector health;
wallet balances and staking metrics live in Staking, historical records and
indexing coverage in History, and host/network diagnostics in System. Large
histories scroll inside their panels on desktop, while narrow screens can
scroll the page.

Each Intelligence API panel refreshes independently. A failed refresh keeps
the last successful response visible with an explicit stale timestamp; a panel
with no prior response shows `UNAVAILABLE`. Empty and partial results are
identified separately, and warnings for collector failures and incomplete
rewards remain visible across tabs. Full refreshes have an eight-second
per-request timeout and do not overlap. Changing the History range refreshes
only performance data. Wallet readiness is read-only and shown separately
from node health; no wallet-management actions are exposed. Wallet and staking
collection uses read-only RPC calls and never loads, unlocks or transacts with
a wallet.

Wallet setup guidance covers location uncertainty, encryption, passphrase
security, offline backups, and recovery. It never copies or verifies wallet
files and reports `GUIDANCE_AVAILABLE` until the user explicitly acknowledges
the guidance. It never claims `BACKUP_REPORTED_BY_USER` or `BACKUP_VERIFIED`
without an external, explicitly verified process.

The integrated first-run workflow combines these diagnostics without changing
system state:

```bash
./bin/ghostnode init --json
```

It reports `NODE_ONLY`, `LOCAL_WALLET`, or `REMOTE_NODE` and keeps node health
separate from wallet and staking readiness. Remote RPC does not imply that a
local Ghost Core installation is missing.

Each refresh performs a bounded, synchronous read-only snapshot. Localhost mode
has no login because it is loopback-only; LAN mode requires bearer
authentication for every request. Network settings are displayed read-only and
web requests can only submit a validated proposal; applying configuration and
restarting the service remain explicit operator actions. For remote use, an SSH
tunnel remains the preferred option.
There is no persistent cache yet, so avoid opening many dashboard clients at
once on a constrained node.

## Staking Intelligence collector

The runner is available as `python -m ghostnode collector`. It uses one shared
process lock, a 60-second bounded block scan and a 15-minute snapshot schedule.
`--check` performs only the read-only RPC preflight and does not open or create
the SQLite database. `--once` runs one snapshot and one bounded scanner batch.
The public release provides the runner and systemd templates; installing or
enabling a systemd service remains an explicit operator action. Runtime
configuration and SQLite data remain private and outside this source tree.

Staking Intelligence calculates wallet share and statistical probabilities from
the node's current `expectedtime`. These are estimates, not guarantees or APY.
At initialization, an independent bounded wallet-history worker discovers and
verifies wallet-observed staking transactions through paginated read-only RPC.
It does not scan every historical chain block and does not change the
forward-only chain baseline. The history checkpoint distinguishes complete,
partial and unavailable wallet-RPC coverage; exhaustion of the pagination cap
is never reported as full coverage. Only `MATURED` + `COMPLETE` rewards enter
confirmed income. Missing or ambiguous evidence remains `PARTIAL`, `UNKNOWN`
or `UNVERIFIED`, and unavailable network-wide reward components remain `NULL`.
No synthetic history is generated.
The dashboard reports this wallet-RPC indexing checkpoint separately from
live block scanning and staking snapshots. Its page cursor is an operational
indicator, not a percentage of all historical blockchain activity.

## systemd deployment (manual)

The repository includes unit templates only. Review them before installation;
they are not installed or activated by this release.

```bash
OPERATOR=operator
sudo install -m 0644 deploy/ghostnode-dashboard@.service /etc/systemd/system/ghostnode-dashboard@.service
sudo systemctl daemon-reload
sudo systemd-analyze verify "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl enable --now "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl status "ghostnode-dashboard@${OPERATOR}.service"
sudo journalctl -u "ghostnode-dashboard@${OPERATOR}.service" -f
sudo systemctl restart "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl stop "ghostnode-dashboard@${OPERATOR}.service"
sudo systemctl disable "ghostnode-dashboard@${OPERATOR}.service"
```

The system-level template runs as the selected service account, uses the
application `.venv`, and reads dashboard network settings from that account's
private environment file. Localhost is the default. Authenticated LAN mode
requires a private token file and one explicitly assigned physical LAN IPv4
address; never use `0.0.0.0` or expose the dashboard publicly.
The explicit `trusted_lan` mode is an operator decision and does not protect
read-only data from reachable LAN clients; administrative endpoints remain
token-protected.

The intelligence collector unit is separate and is not enabled by default. It
requires a separate operator review, backup, and migration plan.

```bash
sudo install -m 0644 deploy/ghostnode-intelligence-collector@.service /etc/systemd/system/ghostnode-intelligence-collector@.service
sudo systemctl daemon-reload
sudo systemd-analyze verify "ghostnode-intelligence-collector@${OPERATOR}.service"
sudo systemctl enable --now "ghostnode-intelligence-collector@${OPERATOR}.service"
```

The collector health API preserves the legacy top-level `status` (`OK` or
`NOT STARTED`) for compatibility. The precise lifecycle state is exposed as
`collector_status`: `NOT_STARTED`, `BASELINE_ESTABLISHED`, `RUNNING`,
`SUCCESS`, `PARTIAL`, or `FAILED`.

### Collector locking contract

`InstanceLock` excludes a second collector instance for the lifetime of the
runner. `CollectorLock` is held only around short SQLite writer operations;
RPC preparation remains outside that writer lock. Independent callers of
`collect_snapshot()` and `scan_catch_up()` acquire the shared instance lock by
default and therefore must not call either function recursively while already
holding that same lock. A caller that already owns the instance lock may use
`scan_catch_up(..., external_lock=True)` and remains responsible for the full
lock lifecycle. The runner uses its own phase-separated methods and does not
invoke these wrappers recursively.

The PoS fixture in `tests/fixtures/ghost_pos_block_1658462_fragment.json` is
an explicitly marked fragment: it contains only the block hash, height,
transaction ID and the supplied `OP_ISCOINSTAKE` script marker. Unknown input,
stake-address and other block fields are intentionally not invented.

## Support the Project

GhostNode Tools is free and open-source software. Contributions to its
continued development are welcome, but all features remain available without
payment.

## Private local-only integrations

The public project does not contain the private Donations observer, private
dashboard wrapper, private wallet-monitoring data, or production environment
files. Those extensions may exist in a separately managed local deployment,
but must remain outside this repository, public archives, pull requests, and
release assets.
