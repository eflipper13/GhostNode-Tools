# GNT-STAB-01 verification policy

Baseline: v0.3.7, `0a7a8815919f3158b7c02f18995898778644e16d`.
Coordinating issue: [#64](https://github.com/eflipper13/GhostNode-Tools/issues/64).
This record contains source policies; release/deployment evidence is recorded
in the issue only after each gate completes.

| Finding | Source resolution | Verification |
|---|---|---|
| H-01 | One shared worker across both listener event loops; no job queue; two-second HTTP wait and two-second result cache | Hanging/slow/cancelled/failing isolated collection, concurrent two-loop requests; latency comparison |
| M-01 | ACCEPTED_RISK: existing passwordless trusted LAN | Compare configured/actual listeners and authentication at deployment; no binding changes |
| M-02 | Preserve primary `dashboard_bind`; add validated `dashboard_listeners` with primary/additional addresses, mode, port and authentication | Localhost and both LAN authentication modes |
| M-03 | Explicit operation status policy; degraded snapshot overview and stale detection | Healthy, partial, missing, unavailable and COMPLETE no-op fixtures |
| M-04 | Harden exact hashed build/test pins; retain combined install procedure | See DEPENDENCY_REVIEW.md; isolated installation, scanner, pip check |
| L-01 | Controlled dashboard/collector restart required for deployment | Backup, integrity, locks and checkpoint before; process identities and schedules afterward |
| L-02 | Retire obsolete root per-file checksums; history remains immutable | No consumers found; official archive plus SHA256SUMS preserved |
| L-03 | Canonical INSTALL.md stable reference checked by release validator | Release tests and validation |
| L-04 | Cache duplicate getnetworkinfo within each snapshot; no-op history logging at DEBUG | RPC count regression; existing head discovery and daily full refresh preserved |
| WAL backup | SQLite backup API before schema DDL; integrity-check temporary backup before atomic publication | Keep legacy connection open with committed WAL data during migration |

## Bounded dashboard policy

The shared application object is used by both Uvicorn listener threads. Its
thread-safe snapshot coordinator allows one collection at a time across both
loops. HTTP requests wait at most two seconds for that flight. A completed
snapshot is cached for two seconds. Existing per-subprocess timeouts remain
in force. Client cancellation does not release the flight or spawn replacement
workers. A genuinely hanging operation retains the sole slot; later requests
return UNKNOWN/unavailable. There is no executor queue or accumulation of
CLI subprocesses from repeated dashboard requests. A previously completed
snapshot may be returned with `stale=true`, `collection_status=UNAVAILABLE`
and UNKNOWN component statuses; its original timestamp remains visible.
The frontend recognizes that marker and labels old values stale or unavailable.

## Collection status policy

A returned dictionary is data evidence, not proof of health. Explicit OK,
COMPLETE, SUCCESS and NOT_POS outcomes map to SUCCESS. UNKNOWN, PARTIAL,
STALE, RPC_BUDGET_EXHAUSTED, missing and unrecognized results map to PARTIAL.
UNAVAILABLE, RPC_ERROR, ERROR and FAILED map to FAILED. Combined once-runs
use the worst constituent outcome. Counts do not determine health, so COMPLETE
with zero new transactions is successful. Sanitized operation statuses are
stored in new degraded-run diagnostics; historical rows and financial evidence
are never rewritten. Snapshot overview is UNKNOWN when RPC health is not OK
and STALE when a healthy snapshot is over 30 minutes old (twice the default
snapshot interval). Missing snapshot data cannot be labeled healthy merely
because block counters exist. Schema stays at v10.

## Deferred data lifecycle decision

Collector run history is append-only and remains unbounded. No records are
deleted and no retention, pruning or schema change is introduced. Retention
requires operator decisions about audit history, export and recovery. Periodic
history head discovery and the existing daily full refresh remain enabled.
Do not treat COMPLETE as permission to stop discovering new transactions.
