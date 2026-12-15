# Stable Release and Production Audit Baseline

This document records the repository and production baseline for the final
v0.3.7 maintenance release. Exact merge/tag/production SHAs, final source
archive checksums, CI run links, installation rehearsal, and post-deployment
health evidence are recorded in [GNT-FINAL-01 Issue #61](https://github.com/eflipper13/GhostNode-Tools/issues/61).
That issue is the operational evidence record because those values are created
after the release commit is fixed; a post-release documentation commit would
break the required main/tag/production parity.

## Release scope

v0.3.7 aligns package and CLI version metadata, stable release references, and
the changelog. It includes the six verified unused import cleanups from
[maintenance PR #60](https://github.com/eflipper13/GhostNode-Tools/pull/60).
It introduces no feature, dashboard, wallet, collector, financial-accounting,
RPC, indexing, dependency, or SQLite schema changes. No performance claim is
made.

## Starting baseline

- Previous stable release: `v0.3.6`.
- Starting GitHub `main`: `bd07108e9d09b9b9ee5cd5a784e95184966cd7cc`, including
  maintenance PR #60.
- Pre-deployment production was clean at the approved v0.3.6 commit; the
  maintenance cleanup was the only source delta to reconcile for this release.
- Dashboard, Ghost Core, and collector services were active at baseline.
- The production dashboard and its read-only APIs returned HTTP 200; the local
  Signal favicon returned `image/svg+xml`.
- A read-only SQLite integrity check returned `ok`; the existing schema and
  historical records are preserved. No database write or migration is part of
  this release.

## Verification and operations

The release requires native ARM64 application pytest and Playwright Chromium
QA, a deliberate browser regression probe, release and dependency validation,
compile and artifact checks, successful GitHub Actions on the reviewed release
commit, reproducible source archives, and isolated install/upgrade/rollback
rehearsal. See [the release process](RELEASE_PROCESS.md),
[installation and operations](INSTALLATION.md), and
[browser QA](BROWSER_QA.md) for reproducible procedures.

The Issue #61 closeout records final test totals, CI runs, release and artifact
URLs/digests, production version and exact three-way SHA parity, service
health, SQLite schema/integrity and relevant record counts, known limitations,
and confirmation that no production changes remain uncommitted. It contains no
wallet credentials, balances, private configuration, or wallet data.
