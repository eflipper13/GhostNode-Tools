from ghostnode.intelligence.db import IntelligenceDB
from ghostnode.intelligence.history_recovery import recover_wallet_history
from ghostnode.intelligence.lock import CollectorLock
import json
from pathlib import Path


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


def test_page_budget_resumes_after_restart_and_marks_completion_only_on_short_page(tmp_path):
    path = tmp_path / "history.sqlite3"
    first_page = [{"txid": f"{index:064x}", "vout": 0, "blockhash": "a" * 64}
                  for index in range(1000)]

    def rpc(method, args):
        assert method == "listtransactions"
        return (first_page if args[2] == 0 else [], None)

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
    assert recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)["status"] == "COMPLETE"
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        assert db.connection.execute("SELECT status FROM staking_rewards").fetchone()[0] == "ORPHANED"


def test_multiple_verified_historical_rewards_are_recovered_once_each(tmp_path):
    original = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = original["tx"][0]["vin"][0]["txid"]
    second = json.loads(json.dumps(original))
    second["height"] += 1
    second["hash"] = "f" * 64
    second["tx"][0]["txid"] = "e" * 64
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

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)

    assert result["status"] == "COMPLETE"
    assert result["processed"] == 2
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 2
        assert db.connection.execute("SELECT count(*) FROM staking_rewards WHERE wallet_reward_atomic=318839195 AND status='MATURED'").fetchone()[0] == 2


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
        raise AssertionError(f"orphaned candidate must not trigger {method}")

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc)
    assert result["status"] == "COMPLETE"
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
    assert calls == ["listtransactions", "getblockhash"]
    with IntelligenceDB(tmp_path / "history.sqlite3") as db:
        checkpoint = db.connection.execute("SELECT status,next_skip FROM wallet_history_scan").fetchone()
        assert tuple(checkpoint) == ("PARTIAL", 0)
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 0


def test_history_page_limit_never_reports_complete(tmp_path):
    page = [{"txid": f"{index:064x}", "category": "receive"} for index in range(1000)]

    def rpc(method, args):
        assert method == "listtransactions"
        return page, None

    result = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc, page_budget=20)
    assert result["status"] == "PARTIAL"
    assert result["limit_reached"] is True
    checkpoint = recover_wallet_history(str(tmp_path / "history.sqlite3"), rpc, page_budget=20)
    assert checkpoint["status"] == "PARTIAL"
    assert checkpoint["limit_reached"] is True
