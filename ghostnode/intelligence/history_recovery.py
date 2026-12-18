"""Bounded, resumable recovery of wallet-observed staking history."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from ghostnode.intelligence.collectors import (
    MAX_TRANSACTION_PAGES, TRANSACTION_PAGE_SIZE, _get_block, classify_block,
)
from ghostnode.intelligence.db import SCHEMA_VERSION, IntelligenceDB, utc_now
from ghostnode.intelligence.lock import CollectorLock
from ghostnode.intelligence.reward_adapter import normalize_reward_transaction
from ghostnode.intelligence.rewards import (
    DataCompleteness, RewardStatus, _track_reward_in_transaction,
    maturity_depth_from_core,
)
from ghostnode.intelligence.wallet_history import build_verified_history_index

RPC = Callable[[str, list[Any] | None], tuple[Any, str | None]]
FULL_HISTORY_REFRESH = timedelta(hours=24)
HEAD_FINGERPRINT_SIZE = 100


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
    path = str(Path(db_path).expanduser())
    row = _read_checkpoint(path, network, wallet_name, lock_path)
    skip = int(row["next_skip"]) if row else 0
    entry_cursor = int(row["entry_cursor"]) if row else 0
    old_head = row["head_fingerprint"] if row else None
    prior_pages = int(row["pages_scanned"]) if row else 0
    unresolved_count = int(row["unresolved_count"]) if row else 0
    if row and not skip and not entry_cursor and row["status"] == "PARTIAL":
        unresolved_count = 0
    head_probe, error = bounded_rpc("listtransactions", ["*", HEAD_FINGERPRINT_SIZE, 0])
    if error or not isinstance(head_probe, list):
        _save_checkpoint(path, network, wallet_name, skip, "UNAVAILABLE", prior_pages,
                         old_head, unresolved_count, lock_path)
        return {"status": "UNAVAILABLE", "pages": 0}
    fingerprint = _fingerprint(head_probe)
    if row and row["status"] == "COMPLETE":
        try:
            last_complete = datetime.fromisoformat(row["updated_at"])
            stale = datetime.now(timezone.utc) - last_complete.astimezone(timezone.utc) >= FULL_HISTORY_REFRESH
        except (TypeError, ValueError):
            stale = True
        if fingerprint == old_head and not stale:
            return {"status": "COMPLETE", "pages": 0, "processed": 0,
                    "rpc_calls": calls, "unchanged": True}
        skip = 0
        entry_cursor = 0
        prior_pages = 0
        unresolved_count = 0
    if (skip or entry_cursor) and old_head and fingerprint != old_head:
        skip = 0
        entry_cursor = 0
        prior_pages = 0
        unresolved_count = 0
    if skip >= MAX_TRANSACTION_PAGES * TRANSACTION_PAGE_SIZE:
        return {"status": "PARTIAL", "pages": 0, "processed": 0,
                "rpc_calls": calls, "limit_reached": True}
    head_page = None
    if skip == 0:
        head_page, error = bounded_rpc("listtransactions", ["*", TRANSACTION_PAGE_SIZE, 0])
        if error or not isinstance(head_page, list):
            state = "PARTIAL" if error == "RPC_BUDGET_EXHAUSTED" else "UNAVAILABLE"
            _save_checkpoint(path, network, wallet_name, skip, state, prior_pages,
                             fingerprint, unresolved_count, lock_path,
                             entry_cursor=entry_cursor)
            return {"status": state, "pages": 0, "processed": 0, "rpc_calls": calls}
    pages = 0
    processed = 0
    while pages < page_budget:
        entries = head_page if skip == 0 else None
        if entries is None:
            entries, error = bounded_rpc("listtransactions", ["*", TRANSACTION_PAGE_SIZE, skip])
        if error or not isinstance(entries, list):
            state = "PARTIAL" if error == "RPC_BUDGET_EXHAUSTED" else "UNAVAILABLE"
            _save_checkpoint(path, network, wallet_name, skip, state, prior_pages + pages,
                             fingerprint, unresolved_count, lock_path,
                             entry_cursor=entry_cursor)
            return {"status": state, "pages": pages, "processed": processed, "rpc_calls": calls}
        page_end = len(entries) < TRANSACTION_PAGE_SIZE
        blockhash_cache: dict[int, str] = {}
        page_unresolved = 0
        resume_entry_cursor = entry_cursor
        # Candidate hints are validated against the active canonical block and
        # the coinstake transaction before reward attribution is attempted.
        for entry_index, entry in enumerate(entries):
            if entry_index < entry_cursor:
                continue
            if not isinstance(entry, dict) or entry.get("category") not in {"stake", "orphaned_stake"}:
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
                resume_entry_cursor = entry_index
                break
            if hash_error or not isinstance(canonical_hash, str) or not canonical_hash:
                page_unresolved += 1
                continue
            if canonical_hash != claimed_hash:
                _mark_orphaned(path, network, wallet_name, txid, lock_path)
                continue
            if entry.get("category") == "orphaned_stake":
                page_unresolved += 1
                continue
            blockhash_cache[height] = canonical_hash
            block = _get_block(bounded_rpc, height)
            if exhausted:
                resume_entry_cursor = entry_index
                break
            if not block or block.get("hash") != canonical_hash:
                page_unresolved += 1
                continue
            txs = block.get("tx")
            coinstake = txs[0] if isinstance(txs, list) and txs else None
            if classify_block(block) is not True or not isinstance(coinstake, dict) or coinstake.get("txid") != txid:
                page_unresolved += 1
                continue
            input_txids = {item.get("txid") for item in coinstake.get("vin", [])
                           if isinstance(item, dict) and isinstance(item.get("txid"), str)}
            context_entries = [item for item in entries if isinstance(item, dict)
                               and item.get("txid") in input_txids]
            context_entries.extend(_read_prevout_context(path, network, wallet_name, input_txids))
            index = build_verified_history_index(context_entries, bounded_rpc, blockhash_cache)
            index[txid] = canonical_hash
            matching_entries = [item for item in entries if isinstance(item, dict)
                                and item.get("txid") == txid and item.get("blockhash") == claimed_hash
                                and item.get("category") == "stake"]
            if len(matching_entries) != 1:
                page_unresolved += 1
                continue
            reward_block = {key: block[key] for key in
                            ("stakereward", "blockreward", "treasuryreward", "gvrreward", "time") if key in block}
            reward_block.update({"hash": canonical_hash, "height": height, "coinstake": txid,
                                 "reward_source": "history_recovery:getblock+listtransactions+attribution"})
            normalized = normalize_reward_transaction(block, bounded_rpc, index)
            if exhausted:
                resume_entry_cursor = entry_index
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
            unresolved_count += page_unresolved
            _save_checkpoint(path, network, wallet_name, skip, "PARTIAL", prior_pages + pages,
                             fingerprint, unresolved_count, lock_path, entries,
                             entry_cursor=resume_entry_cursor)
            return {"status": "PARTIAL", "pages": pages, "processed": processed,
                    "rpc_calls": calls, "entry_cursor": resume_entry_cursor}
        pages += 1
        unresolved_count += page_unresolved
        new_skip = skip + len(entries)
        status = "COMPLETE" if page_end and unresolved_count == 0 else "PARTIAL"
        _save_checkpoint(path, network, wallet_name, 0 if page_end else new_skip,
                         status, 0 if page_end and unresolved_count == 0 else prior_pages + pages,
                         fingerprint, unresolved_count, lock_path, entries)
        if page_end:
            return {"status": status, "pages": pages, "processed": processed,
                    "rpc_calls": calls, "unresolved_candidates": unresolved_count}
        skip = new_skip
        entry_cursor = 0
        if skip >= MAX_TRANSACTION_PAGES * TRANSACTION_PAGE_SIZE:
            _save_checkpoint(path, network, wallet_name, skip, "PARTIAL",
                             prior_pages + pages, fingerprint, unresolved_count, lock_path)
            return {"status": "PARTIAL", "pages": pages, "processed": processed,
                    "rpc_calls": calls, "limit_reached": True}
        head_page = None
    return {"status": "PARTIAL", "pages": pages, "processed": processed, "rpc_calls": calls}


def _fingerprint(entries: list[Any]) -> str:
    payload = json.dumps([(item.get("txid"), item.get("vout"), item.get("blockhash"),
                           item.get("blockheight", item.get("height")),
                           item.get("category"))
                          for item in entries if isinstance(item, dict)], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _readonly_connection(path: str) -> sqlite3.Connection:
    uri_path = quote(str(Path(path).resolve()), safe="/")
    connection = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def _history_schema_ready(path: str) -> bool:
    if not Path(path).exists():
        return False
    try:
        connection = _readonly_connection(path)
        try:
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            scan_columns = ({row[1] for row in connection.execute(
                "PRAGMA table_info(wallet_history_scan)")} if "wallet_history_scan" in tables else set())
            context_columns = ({row[1] for row in connection.execute(
                "PRAGMA table_info(wallet_history_tx_context)")}
                if "wallet_history_tx_context" in tables else set())
        finally:
            connection.close()
        return (version >= SCHEMA_VERSION
                and {"unresolved_count", "entry_cursor", "head_fingerprint", "updated_at"} <= scan_columns
                and {"txid", "blockhash", "blockheight"} <= context_columns)
    except sqlite3.Error:
        return False


def _read_checkpoint(path: str, network: str, wallet_name: str,
                     lock_path: str | None) -> sqlite3.Row | None:
    """Migrate under the shared writer lock, then read the cursor read-only."""
    if not _history_schema_ready(path):
        with CollectorLock(lock_path or path + ".lock", blocking=True):
            if not _history_schema_ready(path):
                with IntelligenceDB(path):
                    pass
    connection = _readonly_connection(path)
    try:
        return connection.execute(
            "SELECT * FROM wallet_history_scan WHERE network=? AND wallet_name=?",
            (network, wallet_name),
        ).fetchone()
    finally:
        connection.close()


def _read_prevout_context(path: str, network: str, wallet_name: str,
                          txids: set[Any]) -> list[dict[str, Any]]:
    if not txids:
        return []
    connection = _readonly_connection(path)
    try:
        result = []
        for txid in txids:
            rows = connection.execute(
                "SELECT txid,blockhash,blockheight FROM wallet_history_tx_context "
                "WHERE network=? AND wallet_name=? AND txid=?",
                (network, wallet_name, txid),
            ).fetchall()
            result.extend(dict(row) for row in rows)
        return result
    finally:
        connection.close()


def _save_checkpoint(path: str, network: str, wallet_name: str, skip: int,
                     status: str, pages: int, fingerprint: str | None,
                     unresolved_count: int, lock_path: str | None,
                     entries: list[dict[str, Any]] | None = None,
                     entry_cursor: int = 0) -> None:
    with CollectorLock(lock_path or path + ".lock", blocking=True):
        with IntelligenceDB(path) as db:
            for entry in entries or []:
                txid = entry.get("txid") if isinstance(entry, dict) else None
                blockhash = entry.get("blockhash") if isinstance(entry, dict) else None
                height = entry.get("blockheight", entry.get("height")) if isinstance(entry, dict) else None
                if (isinstance(txid, str) and len(txid) == 64
                        and isinstance(blockhash, str) and len(blockhash) == 64
                        and isinstance(height, int) and not isinstance(height, bool) and height >= 0):
                    db.connection.execute(
                        "INSERT OR IGNORE INTO wallet_history_tx_context"
                        "(network,wallet_name,txid,blockhash,blockheight) VALUES(?,?,?,?,?)",
                        (network, wallet_name, txid, blockhash, height),
                    )
            db.connection.execute(
                "INSERT INTO wallet_history_scan(network,wallet_name,next_skip,status,pages_scanned,head_fingerprint,unresolved_count,entry_cursor,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(network,wallet_name) DO UPDATE SET "
                "next_skip=excluded.next_skip,status=excluded.status,pages_scanned=excluded.pages_scanned,"
                "head_fingerprint=excluded.head_fingerprint,unresolved_count=excluded.unresolved_count,"
                "entry_cursor=excluded.entry_cursor,updated_at=excluded.updated_at",
                (network, wallet_name, skip, status, pages, fingerprint, unresolved_count, entry_cursor, utc_now()),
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
                    if row["status"] == RewardStatus.ORPHANED.value:
                        continue
                    if row["status"] != RewardStatus.ORPHANED.value:
                        db.connection.execute(
                            "INSERT INTO reward_status_history(event_id,old_status,new_status,changed_at,reason) VALUES(?,?,?,?,?)",
                            (row["id"], row["status"], RewardStatus.ORPHANED.value, now, "canonical block hash differs from recorded stake block"),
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
