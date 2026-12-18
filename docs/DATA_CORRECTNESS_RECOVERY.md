# Historical block classification recovery

The deployed Ghost Core 0.23.1.0 uses the first transaction's `IsCoinStake()` result to determine PoS. The transaction type is the high byte of `version`. A coinstake has type 2, at least one input, and DATA and STANDARD as its first two output types. GhostNode Tools records UNKNOWN if a required RPC field is missing. Legacy `is_pos=0` rows have no verified PoW meaning.

## Dry run

1. Open the production SQLite database read only and create a private snapshot with `sqlite3.Connection.backup()` while WAL is active. Set the destination directory to mode 0700 and the copy to mode 0600. Verify `PRAGMA integrity_check` and record the source schema version.
2. Select candidate active `is_pos=0` rows from the snapshot. For each height, read `getblockhash`, compare it with the stored block hash, then read `getblock` with verbosity 2. Require the response hash to match. Classify the first transaction using the rules above. Record PoS, PoW, UNKNOWN, and noncanonical totals separately. Bound and rate limit RPC calls.
3. Apply any proposed `is_pos` updates to the snapshot only. Rebuild counters there and compare reward, staking event, and status history row counts. Use `PRAGMA integrity_check` again. Keep the candidate list and evidence in a private report.

No production historical changes are authorized by this procedure. The owner must approve a separate correction plan with an exact candidate list and backup before writing production data. An approved correction should acquire the collector writer lock, use one transaction, update block classification and its event evidence, rebuild counters, and check reward status history. On failure roll back the transaction. Preserve the prechange SQLite backup for a manual row level rollback. Never restore the entire old database over newly collected events.
