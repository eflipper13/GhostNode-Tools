# Configuration

| Variable | Default | Meaning |
|---|---|---|
| `GHOSTNODE_CLI_PATH` | `ghost-cli` | Ghost CLI executable |
| `GHOSTNODE_DATADIR` | `~/.ghost` | Ghost Core data directory |
| `GHOSTNODE_SERVICE` | `ghost.service` | Service name for diagnostics |
| `GHOSTNODE_WALLET` | `ghostmain` | Configured wallet name for read-only diagnostics |
| `GHOSTNODE_WALLET_DIR` | unset | Explicit local wallet directory, if known; never inspected by the tool |
| `GHOSTNODE_INTELLIGENCE_DB` | `data/staking_intelligence.sqlite3` | Intelligence database |
| `GHOSTNODE_DASHBOARD_MODE` | `localhost` | `localhost` or `localhost_lan` |
| `GHOSTNODE_DASHBOARD_LAN_ADDRESS` | unset | One assigned private LAN IPv4 address; never a wildcard |
| `GHOSTNODE_DASHBOARD_PORT` | `44678` | Unprivileged dashboard TCP port |
| `GHOSTNODE_DASHBOARD_LAN_AUTH_MODE` | `token_required` | `token_required` or explicitly reviewed `trusted_lan` |
| `GHOSTNODE_DASHBOARD_TOKEN_FILE` | unset | Owner-only (e.g. `0600`) file containing the LAN bearer token; group/other-accessible files are refused |
| `GHOSTNODE_NETWORK_CONFIG` | `~/.config/ghostnode-tools/network.json` | Private atomically written non-secret settings |

The dashboard always includes `127.0.0.1`. In `localhost_lan` mode it adds
exactly the configured assigned private LAN IPv4 address. LAN mode defaults to
`token_required`, requiring a bearer token from a private file; there is no
default password. Explicit `trusted_lan` permits unauthenticated read-only
access for reachable LAN clients while administrative endpoints remain
token-protected. Wildcard,
multicast, public, loopback-as-LAN, and IPv6 binds are rejected. Network settings
are validated before listeners start and web proposals never apply changes.
Never put RPC passwords, cookies, bearer tokens, seeds, or wallet keys in
repository files or command-line arguments.

Private environment files, token files, production database paths, and
local-only Donations configuration belong outside the public source tree.
