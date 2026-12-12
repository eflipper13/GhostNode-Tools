# Staking Intelligence — current public implementation

The public implementation provides the SQLite foundation, read-only collector,
reward attribution, and dashboard views. The public release includes runner and
systemd templates, but does not install or enable services automatically. A
production deployment may use private service units and private environment
files outside this repository.

## Storage

The CLI fallback database path is `data/staking_intelligence.sqlite3`, but the
systemd collector instance requires a **private** `GHOSTNODE_INTELLIGENCE_DB`
path under `/home/<user>/.local/share/ghostnode-tools/`. The source checkout
must stay read-only during service operation. SQLite uses WAL mode, a busy
timeout, foreign keys, UTC timestamps and transactional idempotent writes;
missing RPC fields remain `NULL`.

## Read-only dashboard access in WAL mode

Dashboard views open the private SQLite database using `mode=ro` and do not
write application records or trigger migrations. However, SQLite's WAL-mode
readers can require creation/access of `-shm` and `-wal` support files in the
**same directory** as the database when those files do not already exist. These
files can appear and disappear as connections start and stop. With systemd
`ProtectSystem=strict` and `ProtectHome=read-only`, the dashboard can otherwise
report `UNKNOWN` after the collector has correctly written snapshots.

For this reason, both collector and dashboard system-level templates grant a
narrow `ReadWritePaths=/home/%i/.local/share/ghostnode-tools` exception
solely for the private intelligence database directory. The web application
continues to use SQLite read-only mode; the OS-level exception is for WAL
support files, **not** permission to change Ghost Core or wallet state.
Keep this directory private to the application user and never expose it
through the public repository. Do not remove `-wal` or `-shm` files by hand,
switch the live reader to `immutable=1`, or grant broad write access to
`/home` or the wallet.

Amounts are stored in atomic units throughout reward tracking.
Raw RPC responses, credentials, addresses, seeds, and private keys must not be
stored.

## Collector design

- snapshots: every 15 minutes;
- block scan: every 60 seconds;
- the first run records a `BASELINE` at the current tip and does not backfill
  historical blocks; a separate wallet-history worker starts a bounded recovery
  scan on first initialization and for existing databases; subsequent block
  catch-up starts at `chain_state.last_scanned_height + 1`;
- catch-up is bounded by the caller's batch policy and never advances
  `chain_state` past a block whose reward transaction history could not be read;
- each reward separates lifecycle (`MATURED`, `IMMATURE`, etc.) from economic
  data completeness (`COMPLETE`, `PARTIAL`, `UNKNOWN`); only `MATURED` plus
  `COMPLETE` with a positive non-NULL wallet reward contributes to confirmed
  income;
- a writer transaction and process lock must prevent overlapping production runs;
- reorgs are represented by inactive blocks and explicit reorg events, not deletes.

Block and reward writes are committed together when wallet history is available.
If reward history cannot be read, the block is retained as `PENDING` and the
chain cursor is left unchanged for a later retry. Wallet transaction history is
read in bounded pages (20 x 1000 entries maximum per block attempt), with
deduplication. The result is explicitly `COMPLETE`, `RPC_ERROR`, or
`LIMIT_REACHED`; only `COMPLETE` can advance the cursor for a PoS block.
`getblockreward` may require `txindex` on Ghost Core installations. It is
optional enrichment, not a prerequisite for ordinary block persistence. When
block-wide components cannot be verified, they remain `NULL` and the record
remains incomplete rather than being inferred from wallet balances.

The scanner budget is distinct from RPC call count. At a 60-second block scan
interval there are 1,440 cycles/day. A snapshot at 15-minute intervals is 96
cycles/day and, with three RPCs per snapshot, 288 RPC calls/day. Block-cycle
RPC count depends on whether a block is already known: a normal cycle uses
`getblockchaininfo`, `getblockhash`, and `getblock`; a PoS block additionally
uses bounded wallet-history and attribution reads; `getblockreward` is not
required by the normal scanner.

## Historical wallet indexing progress

The dashboard's Historical Wallet Indexing section reads the private
`wallet_history_scan` checkpoint through the read-only
`/api/intelligence/history` endpoint. It reports checkpoint status, last update,
pages completed during a partial scan, the current page and entry cursor,
unresolved candidates, and whether the configured wallet-RPC pagination cap
has been reached. A completed scan does not retain a page count, so the view
shows that field as unavailable in the COMPLETE state. A missing
database or checkpoint is shown as NOT STARTED; RPC failure is shown as
UNAVAILABLE; unresolved evidence or a reached cap remains PARTIAL.

This checkpoint describes only staking entries returned by wallet RPC. It
does not prove complete blockchain-wide history, and the dashboard does not
estimate a coverage percentage because the total wallet history size is
unknown. Live block scanning, staking snapshots, and wallet-history recovery
are presented separately. Reward tables show the historical block event time
separately from the database record time so onboarding is not presented as a
newly earned reward. The endpoint opens SQLite read-only and does not migrate or
write the checkpoint.

## Runner and deployment

The local runner is available as `python -m ghostnode collector`. It keeps the
block scanner (60 seconds) and snapshots (15 minutes) on independent monotonic
schedules, with a bounded retry backoff after RPC failures. Both writers use
one shared process lock. `--check` does not open the database and `--once` runs
one current snapshot plus one bounded scanner batch. The runner is not installed, enabled, or started as a systemd unit by the
public release. The system-level template `deploy/ghostnode-intelligence-collector@.service`
assumes a Debian service account under `/home/<user>` (the `%i` systemd
instance). It requires a protected private environment file at
`/home/<user>/.config/ghostnode-tools/<user>.env` and a pre-existing, user-owned
directory `/home/<user>/.local/share/ghostnode-tools/` with mode 0700. This
file must set `GHOSTNODE_INTELLIGENCE_DB` to an absolute database path **inside
that writable private directory**; it must also provide the existing CLI and
Ghost Core datadir settings needed for read-only access. Keep the environment
file private (mode 0600) and out of Git.

The template deliberately avoids a hardcoded `ghost.service` dependency:
service names vary by installation, while the runner performs its own RPC
preflight and bounded retries. It preserves `ProtectSystem=strict` and
`ProtectHome=read-only`, allowing writes only to the private SQLite directory
(including WAL, SHM and lock files). An incorrect or missing private environment
file is a startup error. Verify the **instantiated** unit with
`systemd-analyze verify ghostnode-intelligence-collector@<user>.service`;
this verifies unit syntax, not successful runtime database writes.

Before any activation, perform `python -m ghostnode collector --check` with
the intended private database path. This probes RPC without creating SQLite.
Review first-baseline behavior, backup/restore, schema, process locking, disk
cost and rollback separately. Only after explicit authorization should a
bounded `--once` create the initial baseline; enabling the continuous service
is a distinct later decision. Never infer historical staking rewards from
the initial snapshot. Private production environments, runtime data, logs,
backups and Donations extensions remain outside the public source tree.

Historical recovery reads paged `listtransactions` wallet entries marked
`stake` and verifies candidates against the active block hash and coinstake
TXID. `COMPLETE` means the collector enumerated the history currently available
through the wallet RPC; it does not mean Ghost Core rescanned the wallet from
chain genesis. It stores a separate `wallet_history_scan` checkpoint and
minimal TXID/blockhash/height context for spent prevouts in private SQLite.
Each cycle has a fixed RPC budget. An unchanged completed history uses one
bounded head-page RPC and performs no SQLite writes. A full history validation
is repeated every 24 hours to detect older reorgs. Page-window changes restart
the offset scan, and the 20,000-entry cap or RPC/evidence failure never reports
completion. Historical rewards enter confirmed income only when prevout and
wallet-output evidence provide complete principal/reward attribution and the
reward has matured. `amount` alone is never treated as income. Orphaned
candidates are excluded from income and can downgrade a previously recovered
reward. Checkpoint reads are read-only; any schema initialization or migration
runs under the shared SQLite writer lock. The history worker does not take the
long-lived instance lock or change `chain_state`, so block scanning and staking
snapshots keep their independent schedules.

When a bounded RPC budget expires in the middle of a wallet-history page, the
private checkpoint stores the next entry index as well as the page offset.
Completed candidates in that page are not reprocessed on the next cycle. A
changed page-head fingerprint resets the offset and entry cursor so newly
arriving wallet transactions cannot leave gaps. Verified rewards retain the
canonical block timestamp in `event_time`; `created_at` remains the original
first-ingestion timestamp. Reward timelines and date filters use `event_time`,
falling back to `created_at` only for older records without block-time data.
