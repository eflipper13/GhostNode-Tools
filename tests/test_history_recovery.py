from ghostnode.intelligence.db import IntelligenceDB
from ghostnode.intelligence.history_recovery import recover_wallet_history
from ghostnode.intelligence.lock import CollectorLock
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading


def test_empty_wallet_history_completes_without_touching_baseline_or_snapshots(tmp_path):
    path = tmp_path / "intelligence.sqlite3"
    with IntelligenceDB(path) as db:
        db.connection.execute(
            "INSERT INTO chain_state(network,tip_height,tip_hash,last_scanned_height,updated_at) "
            "VALUES('main',10,'baseline-hash',10,'now')"
        )
        db.save_snapshot({"captured_at": "2026-01-01T00:00:00+00:00", "wallet_name": "ghostmain"})

    result = recover_wallet_history(str(path), lambda method, args: ([], None))

    assert result["status"] == "COMPLETE"
    with IntelligenceDB(path) as db:
        state = db.state("main")
        assert (state["tip_height"], state["tip_hash"], state["last_scanned_height"]) == (10, "baseline-hash", 10)
        assert db.connection.execute("SELECT count(*) FROM staking_snapshots").fetchone()[0] == 1
        checkpoint = db.connection.execute("SELECT status,next_skip FROM wallet_history_scan").fetchone()
        assert tuple(checkpoint) == ("COMPLETE", 0)


def test_completed_history_uses_one_read_only_rpc_and_no_database_writes(tmp_path, monkeypatch):
    import ghostnode.intelligence.history_recovery as recovery

    path = tmp_path / "history.sqlite3"
    calls = []
    saves = []
    head = [{"txid": "a" * 64, "vout": 0, "blockhash": "b" * 64,
             "blockheight": 1, "category": "receive", "confirmations": 1}]

    def rpc(method, args):
        calls.append((method, args))
        if method == "listtransactions":
            head[0]["confirmations"] += 1
            return head, None
        raise AssertionError(method)

    first = recovery.recover_wallet_history(str(path), rpc)
    assert first["status"] == "COMPLETE"
    db_mtime = path.stat().st_mtime_ns
    original_save = recovery._save_checkpoint
    monkeypatch.setattr(recovery, "_save_checkpoint", lambda *args, **kwargs: saves.append(args))

    results = [recovery.recover_wallet_history(str(path), rpc) for _ in range(3)]

    assert all(result["unchanged"] and result["rpc_calls"] == 1 for result in results)
    assert len(calls) == 5
    assert all(method == "listtransactions" for method, _args in calls)
    assert [args[1] for _method, args in calls] == [100, 1000, 100, 100, 100]
    assert saves == []
    assert path.stat().st_mtime_ns == db_mtime
    monkeypatch.setattr(recovery, "_save_checkpoint", original_save)


def test_periodic_full_validation_still_detects_old_reorgs(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = fixture["tx"][0]["vin"][0]["txid"]
    stake = {"txid": fixture["tx"][0]["txid"], "blockhash": fixture["hash"],
             "category": "stake", "amount": "1003.18839195", "vout": 1,
             "confirmations": 1000, "blockheight": fixture["height"]}
    funding = {"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
               "amount": "1000", "vout": 0, "confirmations": 1000, "blockheight": 10}
    canonical = {10: "a" * 64, fixture["height"]: fixture["hash"]}

    def rpc(method, args):
        if method == "listtransactions":
            return [stake, funding], None
        if method == "getblockhash":
            return canonical[args[0]], None
        if method == "getblock":
            return fixture, None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    path = tmp_path / "history.sqlite3"
    assert recover_wallet_history(str(path), rpc)["status"] == "COMPLETE"
    with IntelligenceDB(path) as db:
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        db.connection.execute("UPDATE wallet_history_scan SET updated_at=?", (old,))
        db.connection.commit()
    canonical[fixture["height"]] = "f" * 64

    result = recover_wallet_history(str(path), rpc)

    assert result["status"] == "COMPLETE"
    with IntelligenceDB(path) as db:
        assert db.connection.execute("SELECT status FROM staking_rewards").fetchone()[0] == "ORPHANED"


def test_concurrent_v6_initialization_migrates_under_writer_lock_and_preserves_state(tmp_path):
    path = tmp_path / "v6.sqlite3"
    with IntelligenceDB(path) as db:
        db.connection.execute(
            "INSERT INTO chain_state(network,tip_height,tip_hash,last_scanned_height,updated_at) "
            "VALUES('main',42,'baseline-hash',42,'before-migration')"
        )
        db.connection.execute("DROP TABLE wallet_history_tx_context")
        db.connection.execute("DROP TABLE wallet_history_scan")
        db.connection.execute("PRAGMA user_version=6")
        db.connection.commit()

    barrier = threading.Barrier(2)

    def rpc(method, args):
        assert method == "listtransactions"
        barrier.wait(timeout=5)
        return [], None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(recover_wallet_history, str(path), rpc) for _ in range(2)]
        results = [future.result(timeout=10) for future in futures]

    assert [result["status"] for result in results] == ["COMPLETE", "COMPLETE"]
    with IntelligenceDB(path) as db:
        assert db.connection.execute("PRAGMA user_version").fetchone()[0] == 10
        state = db.state("main")
        assert (state["tip_height"], state["tip_hash"], state["last_scanned_height"]) == (42, "baseline-hash", 42)
        assert db.connection.execute("SELECT count(*) FROM wallet_history_scan").fetchone()[0] == 1


def test_page_budget_resumes_after_restart_and_marks_completion_only_on_short_page(tmp_path):
    path = tmp_path / "history.sqlite3"
    first_page = [{"txid": f"{index:064x}", "vout": 0, "blockhash": "a" * 64}
                  for index in range(1000)]

    def rpc(method, args):
        assert method == "listtransactions"
        return (first_page[:args[1]] if args[2] == 0 else [], None)

    result = recover_wallet_history(str(path), rpc, page_budget=1)
    assert result["status"] == "PARTIAL"
    with IntelligenceDB(path) as db:
        row = db.connection.execute("SELECT next_skip,status FROM wallet_history_scan").fetchone()
        assert tuple(row) == (1000, "PARTIAL")

    result = recover_wallet_history(str(path), rpc, page_budget=1)
    assert result["status"] == "COMPLETE"
    with IntelligenceDB(path) as db:
        row = db.connection.execute("SELECT next_skip,status FROM wallet_history_scan").fetchone()
        assert tuple(row) == (0, "COMPLETE")


def test_intra_page_rpc_budget_cursor_resumes_without_reverifying_completed_stakes(tmp_path):
    template = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = template["tx"][0]["vin"][0]["txid"]
    blocks = {}
    candidates = []
    for index in range(30):
        block = json.loads(json.dumps(template))
        height = 1665404 + index
        block_hash = f"{index + 1:064x}"
        txid = f"{index + 100:064x}"
        block["height"] = height
        block["hash"] = block_hash
        block["tx"][0]["txid"] = txid
        block["time"] = 1790000000 + index * 60
        blocks[block_hash] = block
        candidates.append({"txid": txid, "blockhash": block_hash, "category": "stake",
                           "amount": "1003.18839195", "vout": 1,
                           "confirmations": 1000, "blockheight": height})
    funding = {"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
               "amount": "1000", "vout": 0, "confirmations": 1000, "blockheight": 10}
    page = candidates + [funding]
    page.extend({"txid": f"{index + 10000:064x}", "blockhash": "b" * 64,
                 "category": "receive", "vout": 0, "blockheight": 20}
                for index in range(1000 - len(page)))
    blocks_by_height = {block["height"]: block["hash"] for block in blocks.values()}
    getblock_counts = {block_hash: 0 for block_hash in blocks}

    def rpc(method, args):
        if method == "listtransactions":
            if args[2] == 0:
                return page[:args[1]], None
            if args[2] == 1000:
                return [], None
            raise AssertionError(args)
        if method == "getblockhash":
            if args[0] == 10:
                return "a" * 64, None
            return blocks_by_height[args[0]], None
        if method == "getblock":
            getblock_counts[args[0]] += 1
            return blocks[args[0]], None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            assert args == [prev_txid, 1, "a" * 64]
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    path = tmp_path / "history.sqlite3"
    results = []
    for _ in range(10):
        result = recover_wallet_history(str(path), rpc)
        results.append(result)
        assert result["rpc_calls"] <= 80
        if result["status"] == "COMPLETE":
            break
    assert results[0]["status"] == "PARTIAL"
    assert results[0]["entry_cursor"] > 0
    assert results[-1]["status"] == "COMPLETE"
    assert len(results) > 1
    assert list(getblock_counts.values()) == [1] * len(blocks)
    with IntelligenceDB(path) as db:
        assert db.connection.execute("SELECT count(*) FROM staking_events").fetchone()[0] == len(blocks)
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == len(blocks)


def test_rpc_failure_retains_cursor_and_reports_unavailable(tmp_path):
    path = tmp_path / "history.sqlite3"
    result = recover_wallet_history(str(path), lambda _method, _args: (None, "RPC failure"))
    assert result["status"] == "UNAVAILABLE"
    with IntelligenceDB(path) as db:
        row = db.connection.execute("SELECT next_skip,status FROM wallet_history_scan").fetchone()
        assert tuple(row) == (0, "UNAVAILABLE")


def test_new_wallet_entries_reanchor_offset_to_prevent_pagination_gaps(tmp_path):
    path = tmp_path / "history.sqlite3"
    old_page = [{"txid": f"{index:064x}", "vout": 0, "blockhash": "a" * 64}
                for index in range(1000)]
    new_page = [{"txid": f"{index + 2000:064x}", "vout": 0, "blockhash": "b" * 64}
                for index in range(1000)]

    recover_wallet_history(str(path), lambda _method, _args: (old_page, None), page_budget=1)
    result = recover_wallet_history(str(path), lambda _method, _args: (new_page, None), page_budget=1)

    assert result["status"] == "PARTIAL"
    with IntelligenceDB(path) as db:
        row = db.connection.execute("SELECT next_skip,status,head_fingerprint FROM wallet_history_scan").fetchone()
        assert tuple(row[:2]) == (1000, "PARTIAL")
        assert row["head_fingerprint"]


def test_verified_historical_stake_uses_attributed_reward_not_wallet_amount(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = fixture["tx"][0]["vin"][0]["txid"]
    entry = {"txid": fixture["tx"][0]["txid"], "blockhash": fixture["hash"],
             "category": "stake", "amount": "1003.18839195", "vout": 1,
             "confirmations": 1000, "blockheight": fixture["height"]}
    funding = {"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
               "amount": "1000", "confirmations": 1000, "blockheight": 10}
    entries = [entry, funding]

    def rpc(method, args):
        if method == "listtransactions":
            return entries, None
        if method == "getblockhash":
            return ("a" * 64 if args == [10] else fixture["hash"]), None
        if method == "getblock":
            return fixture, None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)
    repeated = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)

    assert result["status"] == "COMPLETE"
    assert repeated["status"] == "COMPLETE"
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        reward = db.connection.execute("SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards").fetchone()
        assert tuple(reward) == (318839195, "MATURED", "COMPLETE")
        assert db.connection.execute("SELECT count(*) FROM staking_events").fetchone()[0] == 1

    entries[:] = [{**entry, "category": "orphaned_stake"}, funding]
    assert recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)["status"] == "PARTIAL"
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        assert db.connection.execute("SELECT status FROM staking_rewards").fetchone()[0] == "MATURED"


def test_multiple_verified_historical_rewards_are_recovered_once_each(tmp_path, monkeypatch):
    import ghostnode.intelligence.rewards as reward_module
    from ghostnode.intelligence.views import performance, rewards

    original = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = original["tx"][0]["vin"][0]["txid"]
    second = json.loads(json.dumps(original))
    second["height"] += 1
    second["hash"] = "f" * 64
    second["tx"][0]["txid"] = "e" * 64
    original["time"] = int(datetime(2024, 1, 2, 3, 4, tzinfo=timezone.utc).timestamp())
    second["time"] = int(datetime(2024, 2, 3, 4, 5, tzinfo=timezone.utc).timestamp())
    blocks = {original["hash"]: original, second["hash"]: second}
    entries = [
        {"txid": block["tx"][0]["txid"], "blockhash": block["hash"], "category": "stake",
         "amount": "1003.18839195", "vout": 1, "confirmations": 1000, "blockheight": block["height"]}
        for block in (original, second)
    ]
    entries.append({"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
                    "amount": "1000", "confirmations": 1000, "blockheight": 10})

    def rpc(method, args):
        if method == "listtransactions":
            return entries, None
        if method == "getblockhash":
            return ("a" * 64 if args == [10] else
                    next(block["hash"] for block in blocks.values() if block["height"] == args[0])), None
        if method == "getblock":
            return blocks[args[0]], None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    path = tmp_path / "history.sqlite3"
    ingestion_time = "2026-12-11T12:00:00+00:00"
    monkeypatch.setattr(reward_module, "utc_now", lambda: ingestion_time)
    result = recover_wallet_history(str(path), rpc)
    repeated = recover_wallet_history(str(path), rpc)

    assert result["status"] == "COMPLETE"
    assert repeated["status"] == "COMPLETE"
    assert result["processed"] == 2
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        rows = db.connection.execute(
            "SELECT wallet_reward_atomic,status,event_time,created_at FROM staking_rewards ORDER BY event_time"
        ).fetchall()
        assert len(rows) == 2
        assert [row["wallet_reward_atomic"] for row in rows] == [318839195, 318839195]
        assert [row["status"] for row in rows] == ["MATURED", "MATURED"]
        assert [row["event_time"] for row in rows] == [
            "2024-01-02T03:04:00+00:00", "2024-02-03T04:05:00+00:00"
        ]
        assert [row["created_at"] for row in rows] == [ingestion_time, ingestion_time]

    chart = performance(path, "ALL")
    reward_series = chart["series"]["cumulative_confirmed_rewards"]
    assert [row["timestamp"] for row in reward_series] == [
        "2024-01-02T03:04:00+00:00", "2024-02-03T04:05:00+00:00"
    ]
    assert [row["value_atomic"] for row in reward_series] == [318839195, 637678390]
    january = rewards(path, since="2024-01-01T00:00:00+00:00", until="2024-01-31T23:59:59+00:00")
    february = rewards(path, since="2024-02-01T00:00:00+00:00", until="2024-02-29T23:59:59+00:00")
    assert [row["event_time"] for row in january["data"]] == ["2024-01-02T03:04:00+00:00"]
    assert [row["event_time"] for row in february["data"]] == ["2024-02-03T04:05:00+00:00"]


def test_stake_prevout_context_is_reused_across_wallet_history_pages_without_txindex(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = fixture["tx"][0]["vin"][0]["txid"]
    stake = {"txid": fixture["tx"][0]["txid"], "blockhash": fixture["hash"],
             "category": "stake", "amount": "1003.18839195", "vout": 1,
             "confirmations": 1000, "blockheight": fixture["height"]}
    page_zero = [stake] + [
        {"txid": f"{index + 1000:064x}", "blockhash": "c" * 64,
         "category": "receive", "vout": 0, "blockheight": 20}
        for index in range(999)
    ]
    funding = {"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
               "amount": "1000", "vout": 0, "confirmations": 1000, "blockheight": 10}
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "listtransactions":
            return (page_zero[:args[1]] if args[2] == 0 else [funding]), None
        if method == "getblockhash":
            return ("a" * 64 if args == [10] else fixture["hash"]), None
        if method == "getblock":
            return fixture, None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            assert args == [prev_txid, 1, "a" * 64]
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    path = tmp_path / "history.sqlite3"
    first = recover_wallet_history(str(path), rpc, page_budget=2)
    second = recover_wallet_history(str(path), rpc, page_budget=2)

    assert first["status"] == "PARTIAL"
    assert second["status"] == "COMPLETE"
    assert any(method == "getrawtransaction" and len(args) == 3 for method, args in calls)
    with IntelligenceDB(path) as db:
        row = db.connection.execute(
            "SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards"
        ).fetchone()
        assert tuple(row) == (318839195, "MATURED", "COMPLETE")
        assert db.connection.execute("SELECT count(*) FROM staking_events").fetchone()[0] == 1

    call_count = len(calls)
    third = recover_wallet_history(str(path), rpc, page_budget=2)
    assert third == {"status": "COMPLETE", "pages": 0, "processed": 0,
                     "rpc_calls": 1, "unchanged": True}
    assert len(calls) == call_count + 1


def test_verified_historical_reward_remains_immature_below_101_confirmations(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = fixture["tx"][0]["vin"][0]["txid"]
    candidate = {"txid": fixture["tx"][0]["txid"], "blockhash": fixture["hash"],
                 "category": "stake", "amount": "1003.18839195", "vout": 1,
                 "confirmations": 100, "blockheight": fixture["height"]}
    funding = {"txid": prev_txid, "blockhash": "a" * 64, "category": "receive",
               "amount": "1000", "confirmations": 1000, "blockheight": 10}

    def rpc(method, args):
        if method == "listtransactions":
            return [candidate, funding], None
        if method == "getblockhash":
            return ("a" * 64 if args == [10] else fixture["hash"]), None
        if method == "getblock":
            return fixture, None
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": prev_txid, "blockhash": "a" * 64,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)

    assert result["status"] == "COMPLETE"
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        row = db.connection.execute("SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards").fetchone()
        assert tuple(row) == (318839195, "IMMATURE", "COMPLETE")


def test_snapshot_can_commit_while_history_rpc_is_reading(tmp_path):
    from ghostnode.intelligence.collectors import collect_snapshot

    path = tmp_path / "history.sqlite3"
    lock_path = str(path) + ".lock"
    wrote_snapshot = False

    def snapshot_rpc(method, args):
        return ({"blocks": 2, "chain": "main"} if method == "getblockchaininfo" else
                {"staking": False} if method == "getstakinginfo" else
                {"mine": {}} if method == "getbalances" else None), None

    def history_rpc(method, args):
        nonlocal wrote_snapshot
        if method == "listtransactions":
            with IntelligenceDB(path) as db:
                collect_snapshot(db, snapshot_rpc, lock_path=lock_path)
            wrote_snapshot = True
            return [], None
        raise AssertionError(method)

    result = recover_wallet_history(str(path), history_rpc, lock_path=lock_path)

    assert result["status"] == "COMPLETE"
    assert wrote_snapshot
    with IntelligenceDB(path) as db:
        assert db.connection.execute("SELECT count(*) FROM staking_snapshots").fetchone()[0] == 1


def test_history_rpc_does_not_hold_shared_writer_lock(tmp_path):
    path = tmp_path / "history.sqlite3"
    lock_path = str(path) + ".lock"

    def rpc(method, args):
        assert method == "listtransactions"
        with CollectorLock(lock_path):
            return [], None

    assert recover_wallet_history(str(path), rpc, lock_path=lock_path)["status"] == "COMPLETE"


def test_orphaned_stake_is_not_added_to_confirmed_income(tmp_path):
    entry = {"txid": "1" * 64, "blockhash": "2" * 64,
             "category": "orphaned_stake", "amount": "10", "vout": 1,
             "confirmations": -1, "blockheight": 10}

    def rpc(method, args):
        if method == "listtransactions":
            return [entry], None
        if method == "getblockhash":
            return None, "block unavailable"
        raise AssertionError(method)

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)
    assert result["status"] == "PARTIAL"
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 0


def test_missing_prevout_evidence_keeps_history_scan_partial(tmp_path):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    entry = {"txid": fixture["tx"][0]["txid"], "blockhash": fixture["hash"],
             "category": "stake", "amount": "1003.18839195", "vout": 1,
             "confirmations": 1000, "blockheight": fixture["height"]}

    def rpc(method, args):
        if method == "listtransactions":
            return [entry], None
        if method == "getblockhash":
            return fixture["hash"], None
        if method == "getblock":
            return fixture, None
        return None, "historical prevout unavailable"

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)

    assert result["status"] == "PARTIAL"
    assert result["unresolved_candidates"] == 1
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        checkpoint = db.connection.execute("SELECT status,unresolved_count FROM wallet_history_scan").fetchone()
        assert tuple(checkpoint) == ("PARTIAL", 1)
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 0


def test_rpc_budget_exhaustion_preserves_page_cursor_and_never_completes(tmp_path):
    entry = {"txid": "1" * 64, "blockhash": "2" * 64,
             "category": "stake", "amount": "10", "vout": 1,
             "confirmations": 500, "blockheight": 10}
    calls = []

    def rpc(method, args):
        calls.append(method)
        if method == "listtransactions":
            return [entry], None
        if method == "getblockhash":
            return entry["blockhash"], None
        raise AssertionError(method)

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc, rpc_budget=2)

    assert result["status"] == "PARTIAL"
    assert result["rpc_calls"] == 2
    assert calls == ["listtransactions", "listtransactions"]
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        checkpoint = db.connection.execute("SELECT status,next_skip FROM wallet_history_scan").fetchone()
        assert tuple(checkpoint) == ("PARTIAL", 0)
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 0


def test_history_page_limit_never_reports_complete(tmp_path):
    page = [{"txid": f"{index:064x}", "category": "receive"} for index in range(1000)]

    def rpc(method, args):
        assert method == "listtransactions"
        return page[:args[1]], None

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc, page_budget=20)
    assert result["status"] == "PARTIAL"
    assert result["limit_reached"] is True
    checkpoint = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc, page_budget=20)
    assert checkpoint["status"] == "PARTIAL"
    assert checkpoint["limit_reached"] is True
