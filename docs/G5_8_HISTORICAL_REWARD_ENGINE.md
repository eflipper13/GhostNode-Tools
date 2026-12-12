# G5.8 Historical Reward Engine

## Pipeline

The block planner performs read-only RPC first. For a plan containing PoS
blocks it loads bounded wallet history once, then builds a temporary
`TXID -> blockhash` index. A wallet entry is indexed only when it contains a
valid TXID, blockhash, and non-negative block height, and
`getblockhash(height)` independently returns the same blockhash.

The index is discarded after the plan. Conflicting locations are discarded;
the engine never chooses a branch heuristically. This prevents a stale wallet
entry from authorizing historical lookup after a reorganization.

## Prevout evidence

`PrevoutResolver` uses the following order:

1. `gettxout(txid, vout)` for a currently unspent output;
2. `getrawtransaction(txid, 1, blockhash)` only with a verified blockhash;
3. `UNKNOWN` when no independent historical location is available.

It validates TXID, VOUT, returned TXID, blockhash, output existence, and value.
It does not infer a value from the current coinstake or from output ordering.

## Completeness and accounting

Missing prevouts, incomplete wallet history, failed RPC, unknown ownership, or
ambiguous output classes remain `UNKNOWN`/`PARTIAL`. They cannot produce a
confirmed wallet income. Principal return and wallet reward remain separate;
treasury and GVR values are not assigned to the wallet without evidence.

Ghost PoS coinstakes can combine several wallet-owned inputs into one
wallet-owned monetary output. The adapter classifies that combined output as
principal only when the block has a valid Ghost PoS coinstake structure, every
unique prevout has an exact value and confirmed wallet ownership, all
non-monetary outputs are recognized carry-forward data, and the sole monetary
output is wallet-owned and at least the sum of the inputs. The existing
`attribute_reward()` calculation then uses integer atomic units to subtract
that verified principal from the wallet output. Missing or duplicate prevouts,
uncertain ownership, inconsistent atomic values, or any extra or unexpected
output keep the evidence incomplete.

For PoS-shaped transactions, RPC-provided `output_class` labels are ignored.
The adapter derives the principal class only after the combined-output checks
pass. Each non-monetary output must independently match Ghost's carry-forward
fields in the raw block response; a claimed `data` label alone is insufficient.
This keeps principal from being counted as reward when classifications are
missing, injected, or inconsistent with the transaction structure.

## Reorganizations and limits

The history index is plan-scoped and is rebuilt after a chain-state change.
Reorganization handling remains in the existing block planner and writer
transaction. A bounded `listtransactions` history can end in `LIMIT_REACHED`;
that state is not treated as complete evidence.

The method is practical when `chain_blocks` or wallet history supplies a
verified height, but it cannot recover transactions whose block location is
not known and cannot prove completeness beyond the wallet-history limit.

## Reward normalization RPC cache

Reward normalization may reuse successful verified prevout and
address classifications only within one call to `normalize_reward_transaction`.
Prevout reuse requires the TXID, VOUT, and verified block-context hash to match.
Address reuse requires the exact address and RPC result to be unambiguous.
Transient RPC failures, malformed prevout responses, INVALID classifications,
and missing `ismine`/ownership evidence are not cached.
Caches are local variables and are discarded after the block; they are never
persisted or shared across block plans, worker cycles, or normalization calls.

The synthetic duplicate-prevout fixture previously made two `gettxout` calls
and four `getaddressinfo` calls for two repeated inputs and two repeated
outputs. The block-scoped cache reduces those repeated lookups while preserving
the normalized values and conservative evidence classifications.

| Synthetic metric | Before | After |
|---|---:|---:|
| `gettxout` calls | 2 | 1 |
| `getaddressinfo` calls | 4 | 1 |
| `getrawtransaction` calls | 0 | 0 |
| Total RPC calls | 6 | 2 |

## Tests

Run the offline suite with:

```bash
.venv/bin/pytest -q
.venv/bin/python -m compileall -q ghostnode tests
git diff --check
```

Tests cover current UTXOs, spent historical outputs, invalid responses,
verified blockhash indexing, conflicts, caching, incomplete history, and
conservative attribution.
