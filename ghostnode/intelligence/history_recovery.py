"""Bounded, resumable recovery of wallet-observed staking history."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, Callable

from ghostnode.intelligence.collectors import (
    MAX_TRANSACTION_PAGES, TRANSACTION_PAGE_SIZE, _get_block, is_pos_transaction,
)
from ghostnode.intelligence.db import IntelligenceDB, utc_now
from ghostnode.intelligence.lock import CollectorLock
from ghostnode.intelligence.reward_adapter import normalize_reward_transaction
from ghostnode.intelligence.rewards import (
    DataCompleteness, RewardStatus, _track_reward_in_transaction,
    maturity_depth_from_core,
)
from ghostnode.intelligence.wallet_history import build_verified_history_index

RPC = Callable[[str, list[Any] | None], tuple[Any, str | None]]


def recover_wallet_history(db_path: str, rpc: RPC, wallet_name: str = "ghostmain",
                           network: str = "main", page_budget: int = 2,
                           lock_path: str | None = None,
                           maturity_depth: int | None = None,
                           rpc_budget: int = 80) -> dict[str, Any]:
    """Scan a bounded number of wallet-history pages and persist a resumable cursor.

    Offsets are re-anchored to the newest page fingerprint each cycle. If new
    wallet entries move the page window, scanning restarts at zero; completion
    is only reported after a short page is observed.
    """
    if page_budget < 1 or rpc_budget < 1:
        raise ValueError("page_budget and rpc_budget must be positive")
    calls = 0
    exhausted = False

    def bounded_rpc(method: str, args: list[Any] | None):
        nonlocal calls, exhausted
        if calls >= rpc_budget:
            exhausted = True
            return None, "RPC_BUDGET_EXHAUSTED"
        calls += 1
        return rpc(method, args)
    path = str(db_path)
    with IntelligenceDB(path) as db:
        row = db.connection.execute(
            "SELECT * FROM wallet_history_scan WHERE network=? AND wallet_name=?",
            (network, wallet_name),
        ).fetchone()
        skip = int(row["next_skip"]) if row else 0
        old_head = row["head_fingerprint"] if row else None
        prior_pages = int(row["pages_scanned"]) if row else 0
        unresolved_count = int(row["unresolved_count"]) if row else 0
        if row and not skip and row["status"] == "PARTIAL":
            unresolved_count = 0
    head, error = bounded_rpc("listtransactions", ["*", TRANSACTION_PAGE_SIZE, 0])
    if error or not isinstance(head, list):
        _save_checkpoint(path, network, wallet_name, skip, "UNAVAILABLE", prior_pages,
                         old_head, unresolved_count, lock_path)
        return {"status": "UNAVAILABLE", "pages": 0}
    fingerprint = _fingerprint(head)
    if skip and old_head and fingerprint != old_head:
        skip = 0
        prior_pages = 0
        unresolved_count = 0
    if skip >= MAX_TRANSACTION_PAGES * TRANSACTION_PAGE_SIZE:
        return {"status": "PARTIAL", "pages": 0, "processed": 0,
                "rpc_calls": calls, "limit_reached": True}
    pages = 0
    processed = 0
    while pages < page_budget:
        entries = head if skip == 0 else None
        if entries is None:
            entries, error = bounded_rpc("listtransactions", ["*", TRANSACTION_PAGE_SIZE, skip])
        if error or not isinstance(entries, list):
            state = "PARTIAL" if error == "RPC_BUDGET_EXHAUSTED" else "UNAVAILABLE"
            _save_checkpoint(path, network, wallet_name, skip, state, prior_pages + pages,
                             fingerprint, unresolved_count, lock_path)
            return {"status": state, "pages": pages, "processed": processed, "rpc_calls": calls}
        page_end = len(entries) < TRANSACTION_PAGE_SIZE
        blockhash_cache: dict[int, str] = {}
        page_unresolved = 0
        # Candidate hints are validated against the active canonical block and
        # the coinstake transaction before reward attribution is attempted.
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("category") not in {"stake", "orphaned_stake"}:
                continue
            if entry.get("category") == "orphaned_stake":
                _mark_orphaned(path, network, wallet_name, entry.get("txid"), lock_path)
                continue
            height = entry.get("blockheight", entry.get("height"))
            txid, claimed_hash = entry.get("txid"), entry.get("blockhash")
            if not isinstance(height, int) or isinstance(height, bool) or height < 0:
                page_unresolved += 1
                continue
            if not isinstance(txid, str) or not isinstance(claimed_hash, str):
                page_unresolved += 1
                continue
            canonical_hash, hash_error = bounded_rpc("getblockhash", [height])
            if hash_error == "RPC_BUDGET_EXHAUSTED":
                exhausted = True
                break
            if hash_error or canonical_hash != claimed_hash:
                if not hash_error and canonical_hash != claimed_hash:
                    _mark_orphaned(path, network, wallet_name, txid, lock_path)
                elif hash_error:
                    page_unresolved += 1
                continue
            block = _get_block(bounded_rpc, height)
            if exhausted:
                break
            if not block or block.get("hash") != canonical_hash:
                page_unresolved += 1
                continue
            txs = block.get("tx")
            coinstake = txs[0] if isinstance(txs, list) and txs else None
            if not is_pos_transaction(coinstake) or not isinstance(coinstake, dict) or coinstake.get("txid") != txid:
                _mark_orphaned(path, network, wallet_name, txid, lock_path)
                continue
            index = build_verified_history_index(entries, bounded_rpc, blockhash_cache)
            matching_entries = [item for item in entries if isinstance(item, dict)
                                and item.get("txid") == txid and item.get("blockhash") == claimed_hash
                                and item.get("category") == "stake"]
            if len(matching_entries) != 1:
                page_unresolved += 1
                continue
            reward_block = {key: block[key] for key in
                            ("stakereward", "blockreward", "treasuryreward", "gvrreward") if key in block}
            reward_block.update({"hash": canonical_hash, "height": height, "coinstake": txid,
                                 "reward_source": "getblock+listtransactions+attribution"})
            normalized = normalize_reward_transaction(block, bounded_rpc, index)
            if exhausted:
                break
            attribution = normalized.attribution
            # Never pass the wallet's amount field as income. Only the
            # complete prevout/output attribution path can create a reward.
            if attribution.completeness is not DataCompleteness.COMPLETE or attribution.wallet_reward_atomic is None:
                page_unresolved += 1
                continue
            candidate = matching_entries[0]
            vout = candidate.get("vout")
            if not isinstance(vout, int) or isinstance(vout, bool) or vout < 0:
                page_unresolved += 1
                continue
            reward_block.update(normalized.as_v2_fields())
            verified_entry = dict(candidate)
            verified_entry["reward"] = str(Decimal(attribution.wallet_reward_atomic) / Decimal(100_000_000))
            with CollectorLock(lock_path or path + ".lock", blocking=True):
                with IntelligenceDB(path) as db:
                    db.connection.execute("BEGIN IMMEDIATE")
                    try:
                        tracked = _track_reward_in_transaction(
                            db, reward_block, [verified_entry], wallet_name,
                            maturity_depth or maturity_depth_from_core(),
                        )
                        if tracked is RewardStatus.UNVERIFIED:
                            page_unresolved += 1
                        db.connection.commit()
                    except Exception:
                        db.connection.rollback()
                        raise
            processed += 1
        if exhausted:
            _save_checkpoint(path, network, wallet_name, skip, "PARTIAL", prior_pages + pages,
                             fingerprint, unresolved_count, lock_path)
            return {"status": "PARTIAL", "pages": pages, "processed": processed, "rpc_calls": calls}
        pages += 1
        unresolved_count += page_unresolved
        new_skip = skip + len(entries)
        status = "COMPLETE" if page_end and unresolved_count == 0 else "PARTIAL"
        _save_checkpoint(path, network, wallet_name, 0 if page_end else new_skip,
                         status, 0 if page_end and unresolved_count == 0 else prior_pages + pages,
                         fingerprint, unresolved_count, lock_path)
        if page_end:
            return {"status": status, "pages": pages, "processed": processed,
                    "rpc_calls": calls, "unresolved_candidates": unresolved_count}
        skip = new_skip
        if skip >= MAX_TRANSACTION_PAGES * TRANSACTION_PAGE_SIZE:
            _save_checkpoint(path, network, wallet_name, skip, "PARTIAL",
                             prior_pages + pages, fingerprint, unresolved_count, lock_path)
            return {"status": "PARTIAL", "pages": pages, "processed": processed,
                    "rpc_calls": calls, "limit_reached": True}
        head = None
    return {"status": "PARTIAL", "pages": pages, "processed": processed, "rpc_calls": calls}


def _fingerprint(entries: list[Any]) -> str:
    payload = json.dumps([(item.get("txid"), item.get("vout"), item.get("blockhash"))
                          for item in entries if isinstance(item, dict)], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _save_checkpoint(path: str, network: str, wallet_name: str, skip: int,
                     status: str, pages: int, fingerprint: str | None,
                     unresolved_count: int, lock_path: str | None) -> None:
    with CollectorLock(lock_path or path + ".lock", blocking=True):
        with IntelligenceDB(path) as db:
            db.connection.execute(
                "INSERT INTO wallet_history_scan(network,wallet_name,next_skip,status,pages_scanned,head_fingerprint,unresolved_count,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(network,wallet_name) DO UPDATE SET "
                "next_skip=excluded.next_skip,status=excluded.status,pages_scanned=excluded.pages_scanned,"
                "head_fingerprint=excluded.head_fingerprint,unresolved_count=excluded.unresolved_count,updated_at=excluded.updated_at",
                (network, wallet_name, skip, status, pages, fingerprint, unresolved_count, utc_now()),
            )
            db.connection.commit()


def _mark_orphaned(path: str, network: str, wallet_name: str, txid: Any,
                   lock_path: str | None) -> None:
    """Downgrade a previously recovered event when wallet history proves it orphaned."""
    if not isinstance(txid, str):
        return
    with CollectorLock(lock_path or path + ".lock", blocking=True):
        with IntelligenceDB(path) as db:
            rows = db.connection.execute(
                "SELECT e.id,e.status FROM staking_events e WHERE e.network=? AND e.wallet_name=? AND e.txid=?",
                (network, wallet_name, txid),
            ).fetchall()
            if not rows:
                return
            now = utc_now()
            db.connection.execute("BEGIN IMMEDIATE")
            try:
                for row in rows:
                    if row["status"] != RewardStatus.ORPHANED.value:
                        db.connection.execute(
                            "INSERT INTO reward_status_history(event_id,old_status,new_status,changed_at,reason) VALUES(?,?,?,?,?)",
                            (row["id"], row["status"], RewardStatus.ORPHANED.value, now, "wallet history orphaned stake"),
                        )
                    db.connection.execute(
                        "UPDATE staking_events SET status=?,orphaned_at=? WHERE id=?",
                        (RewardStatus.ORPHANED.value, now, row["id"]),
                    )
                    db.connection.execute(
                        "UPDATE staking_rewards SET status=?,updated_at=? WHERE event_id=?",
                        (RewardStatus.ORPHANED.value, now, row["id"]),
                    )
                db.connection.commit()
            except Exception:
                db.connection.rollback()
                raise
