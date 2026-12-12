import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from ghostnode.intelligence.db import IntelligenceDB
from ghostnode.intelligence.reward_adapter import EvidenceStatus, OwnershipStatus, normalize_reward_transaction
from ghostnode.intelligence.rewards import DataCompleteness, RewardStatus, financial_summary, track_reward


FIXTURE = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1658759.json").read_text())
PREV_TX = "d" * 64
PREV_BLOCK = "e" * 64


def test_fixture_normalization_is_conservative_without_wallet_proof():
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": args[0], "blockhash": PREV_BLOCK,
                     "vout": [{"value": 1500, "scriptPubKey": {"addresses": ["external"]}}]}, None)
        if method == "getaddressinfo":
            return ({"ismine": False, "solvable": True}, None)
        raise AssertionError(method)

    result = normalize_reward_transaction(FIXTURE, rpc,
                                          {FIXTURE["tx"][0]["vin"][0]["txid"]: PREV_BLOCK})
    assert len(result.txid) == 64
    assert result.status is EvidenceStatus.PARTIAL
    assert all(output.ownership_status is not OwnershipStatus.CONFIRMED for output in result.outputs)
    assert result.attribution.wallet_reward_atomic is None
    assert {method for method, _ in calls} == {"gettxout", "getrawtransaction", "getaddressinfo"}


def test_verified_outputs_require_explicit_wallet_rpc_proof():
    block = {"hash": "b", "height": 10, "tx": [{
        "txid": "t", "vin": [{"txid": PREV_TX, "vout": 0}],
        "vout": [
            {"n": 0, "value": 10, "output_class": "principal", "scriptPubKey": {"addresses": ["mine"]}},
            {"n": 1, "value": 1, "output_class": "wallet_reward", "scriptPubKey": {"addresses": ["mine"]}},
        ],
    }]}

    def rpc(method, args):
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": PREV_TX, "blockhash": PREV_BLOCK,
                     "vout": [{"value": 10, "scriptPubKey": {"addresses": ["mine"]}}]}, None)
        if method == "getaddressinfo":
            return ({"ismine": True, "solvable": True}, None)
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc, {PREV_TX: PREV_BLOCK})
    assert result.status is EvidenceStatus.VERIFIED
    assert result.attribution.wallet_reward_atomic == 1 * 100_000_000


def test_missing_prevout_and_bad_vout_remain_unknown():
    block = {"tx": [{"txid": "t", "vin": [{"txid": "missing", "vout": 9}], "vout": []}]}

    def rpc(method, args):
        return None, "NOT_FOUND"

    result = normalize_reward_transaction(block, rpc)
    assert result.status is EvidenceStatus.PARTIAL
    assert result.inputs[0].value_atomic is None
    assert result.inputs[0].ownership_status is OwnershipStatus.UNKNOWN
    assert result.attribution.wallet_reward_atomic is None


def test_current_utxo_prevout_is_normalized_from_gettxout():
    block = {"tx": [{"txid": "t", "vin": [{"txid": PREV_TX, "vout": 0}],
                     "vout": [{"n": 0, "value": 1, "output_class": "principal",
                                "scriptPubKey": {"addresses": ["mine"]}}]}]}

    def rpc(method, args):
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": ["mine"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)
    assert result.inputs[0].value_atomic == 1_000_000_000
    assert result.inputs[0].ownership_status is OwnershipStatus.CONFIRMED


def test_txid_mismatch_is_not_accepted():
    block = {"tx": [{"txid": "t", "vin": [{"txid": "p", "vout": 0}], "vout": []}]}

    def rpc(method, args):
        return ({"txid": "other", "vout": []}, None)

    result = normalize_reward_transaction(block, rpc)
    assert result.inputs[0].confidence is EvidenceStatus.UNKNOWN


def test_real_ghost_1665404_combined_output_yields_exact_wallet_reward():
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    prev_txid = fixture["tx"][0]["vin"][0]["txid"]
    address = "[REDACTED]"

    def rpc(method, args):
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return ({"txid": prev_txid, "blockhash": PREV_BLOCK,
                     "vout": [{"value": 1000, "scriptPubKey": {"addresses": [address]}}]}, None)
        if method == "getaddressinfo":
            return ({"ismine": True}, None)
        raise AssertionError(method)

    result = normalize_reward_transaction(fixture, rpc, {prev_txid: PREV_BLOCK})
    assert result.status is EvidenceStatus.VERIFIED
    assert result.attribution.input_value_atomic == 100000000000
    assert result.attribution.wallet_reward_atomic == 318839195
    assert result.attribution.principal_return_atomic == 100000000000
    assert result.outputs[0].output_class == "data"
    assert result.outputs[0].value_atomic is None
    assert result.attribution.completeness is DataCompleteness.COMPLETE


def _combined_output_ghost_pos(input_values_atomic):
    fixture = json.loads((Path(__file__).parent / "fixtures/ghost_pos_block_1665404.json").read_text())
    block = deepcopy(fixture)
    block["time"] = 1_800_000_000
    transaction = block["tx"][0]
    transaction["vin"] = []
    previous_transactions = {}
    block_context = {}
    for index, value_atomic in enumerate(input_values_atomic):
        prev_txid = f"{index + 10:064x}"
        prev_blockhash = f"{index + 100:064x}"
        transaction["vin"].append({"txid": prev_txid, "vout": 0})
        previous_transactions[prev_txid] = {
            "txid": prev_txid,
            "blockhash": prev_blockhash,
            "vout": [{
                "value": float(Decimal(value_atomic) / Decimal(100_000_000)),
                "scriptPubKey": {"addresses": [f"input-{index}"]},
            }],
        }
        block_context[prev_txid] = prev_blockhash

    principal_atomic = sum(input_values_atomic)
    reward_atomic = 123_456_789
    output_atomic = principal_atomic + reward_atomic
    combined_output = transaction["vout"][1]
    combined_output["value"] = float(Decimal(output_atomic) / Decimal(100_000_000))
    combined_output["valueSat"] = output_atomic
    combined_output["scriptPubKey"]["addresses"] = ["wallet-output"]

    def rpc(method, args):
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            previous = previous_transactions.get(args[0])
            if previous is None or args[2] != previous["blockhash"]:
                return None, "historical prevout unavailable"
            return previous, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    return block, rpc, block_context, principal_atomic, reward_atomic


def _coins_from_atomic(value):
    return f"{value // 100_000_000}.{value % 100_000_000:08d}"


@pytest.mark.parametrize("input_values_atomic", [
    [60_000_000_001, 39_999_999_999],
    [40_000_000_001, 30_000_000_002, 29_999_999_997],
])
def test_multi_input_combined_output_uses_exact_verified_principal_and_reward(input_values_atomic):
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(input_values_atomic)

    result = normalize_reward_transaction(block, rpc, context)

    assert result.status is EvidenceStatus.VERIFIED
    assert all(item.confidence is EvidenceStatus.VERIFIED for item in result.inputs)
    assert all(item.ownership_status is OwnershipStatus.CONFIRMED for item in result.inputs)
    assert result.attribution.input_value_atomic == principal_atomic
    assert result.attribution.principal_return_atomic == principal_atomic
    assert result.attribution.wallet_reward_atomic == reward_atomic
    assert result.attribution.completeness is DataCompleteness.COMPLETE
    assert result.outputs[0].output_class == "data"
    assert result.outputs[1].output_class == "principal"
    assert result.outputs[1].principal_value_atomic == principal_atomic


def test_raw_wallet_reward_label_cannot_bypass_verified_combined_principal():
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(
        [60_000_000_001, 39_999_999_999]
    )
    transaction = block["tx"][0]
    transaction["vout"][1]["output_class"] = "wallet_reward"

    result = normalize_reward_transaction(block, rpc, context)

    assert result.attribution.input_value_atomic == principal_atomic == 100_000_000_000
    assert result.outputs[1].value_atomic == principal_atomic + reward_atomic == 100_123_456_789
    assert result.outputs[1].output_class == "principal"
    assert result.attribution.principal_return_atomic == principal_atomic
    assert result.attribution.wallet_reward_atomic == reward_atomic == 123_456_789
    assert result.attribution.completeness is DataCompleteness.COMPLETE


def test_raw_wallet_reward_labels_on_extra_monetary_outputs_remain_partial():
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(
        [60_000_000_001, 39_999_999_999]
    )
    transaction = block["tx"][0]
    transaction["vout"][1]["output_class"] = "wallet_reward"
    transaction["vout"].append({
        "n": 2, "value": "0.10000000", "valueSat": 10_000_000,
        "output_class": "wallet_reward", "scriptPubKey": {"addresses": ["wallet-output"]},
    })

    result = normalize_reward_transaction(block, rpc, context)

    assert result.attribution.input_value_atomic == principal_atomic == 100_000_000_000
    assert result.outputs[1].value_atomic == principal_atomic + reward_atomic == 100_123_456_789
    assert result.outputs[2].value_atomic == 10_000_000
    assert result.attribution.wallet_reward_atomic is None
    assert result.attribution.completeness is DataCompleteness.PARTIAL


@pytest.mark.parametrize("failure", [
    "duplicate_prevout",
    "missing_prevout",
    "mixed_input_ownership",
    "additional_monetary_output",
    "output_below_principal",
    "invalid_carry_forward_output",
    "inconsistent_value_sat",
    "unexpected_nonmonetary_output",
    "labeled_non_ghost_data_output",
])
def test_multi_input_attribution_remains_partial_for_incomplete_or_ambiguous_evidence(failure):
    block, rpc, context, principal_atomic, _ = _combined_output_ghost_pos(
        [60_000_000_001, 39_999_999_999]
    )
    transaction = block["tx"][0]
    original_rpc = rpc

    if failure == "duplicate_prevout":
        transaction["vin"][1] = dict(transaction["vin"][0])
    elif failure == "missing_prevout":
        missing_txid = transaction["vin"][1]["txid"]

        def rpc(method, args):
            if method == "gettxout":
                return None, None
            if method == "getrawtransaction" and args[0] == missing_txid:
                return None, "historical prevout unavailable"
            return original_rpc(method, args)
    elif failure == "mixed_input_ownership":
        def rpc(method, args):
            value, error = original_rpc(method, args)
            if method == "getaddressinfo" and args == ["input-1"]:
                return {"ismine": False}, None
            return value, error
    elif failure == "additional_monetary_output":
        transaction["vout"].append({
            "n": 2, "value": "0.10000000", "valueSat": 10_000_000,
            "scriptPubKey": {"addresses": ["wallet-output"]},
        })
    elif failure == "output_below_principal":
        output = transaction["vout"][1]
        output["value"] = float(Decimal(principal_atomic - 1) / Decimal(100_000_000))
        output["valueSat"] = principal_atomic - 1
    elif failure == "invalid_carry_forward_output":
        transaction["vout"][0].pop("gvr_fund_cfwd")
    elif failure == "inconsistent_value_sat":
        transaction["vout"][1]["valueSat"] += 1
    elif failure == "unexpected_nonmonetary_output":
        transaction["vout"].append({"n": 2, "type": "standard", "value": None,
                                    "valueSat": None,
                                    "scriptPubKey": {"addresses": ["external"]}})
    elif failure == "labeled_non_ghost_data_output":
        transaction["vout"].append({"n": 2, "type": "standard", "value": None,
                                    "valueSat": None, "output_class": "data",
                                    "scriptPubKey": {"addresses": ["external"]}})

    result = normalize_reward_transaction(block, rpc, context)

    assert result.status in {EvidenceStatus.PARTIAL, EvidenceStatus.UNKNOWN, EvidenceStatus.UNVERIFIED}
    assert result.attribution.completeness is not DataCompleteness.COMPLETE
    assert result.attribution.wallet_reward_atomic is None


def test_multi_input_attribution_is_matured_complete_and_idempotent(tmp_path):
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(
        [40_000_000_001, 30_000_000_002, 29_999_999_997]
    )
    normalized = normalize_reward_transaction(block, rpc, context)
    tx = block["tx"][0]
    reward_block = {
        "hash": block["hash"], "height": block["height"], "coinstake": tx["txid"],
        "time": block["time"], **normalized.as_v2_fields(),
    }
    wallet_entry = {
        "txid": tx["txid"], "blockhash": block["hash"], "category": "stake",
        "amount": _coins_from_atomic(principal_atomic + reward_atomic),
        "vout": 1, "confirmations": 101,
    }

    with IntelligenceDB(tmp_path / "multi-input.sqlite3") as db:
        assert track_reward(db, reward_block, [wallet_entry], maturity_depth=100) is RewardStatus.MATURED
        assert track_reward(db, reward_block, [wallet_entry], maturity_depth=100) is RewardStatus.MATURED
        reward = db.connection.execute(
            "SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards"
        ).fetchone()
        assert tuple(reward) == (reward_atomic, "MATURED", "COMPLETE")
        assert db.connection.execute("SELECT count(*) FROM staking_events").fetchone()[0] == 1
        assert db.connection.execute("SELECT count(*) FROM staking_rewards").fetchone()[0] == 1
        assert db.connection.execute("SELECT count(*) FROM reward_inputs").fetchone()[0] == 3
        assert financial_summary(db)["confirmed"] == reward_atomic


def test_multi_input_complete_reward_is_not_confirmed_before_maturity(tmp_path):
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(
        [60_000_000_001, 39_999_999_999]
    )
    normalized = normalize_reward_transaction(block, rpc, context)
    tx = block["tx"][0]
    reward_block = {"hash": block["hash"], "height": block["height"],
                    "coinstake": tx["txid"], **normalized.as_v2_fields()}
    wallet_entry = {"txid": tx["txid"], "blockhash": block["hash"],
                    "category": "stake", "amount": _coins_from_atomic(principal_atomic + reward_atomic),
                    "vout": 1, "confirmations": 100}

    with IntelligenceDB(tmp_path / "multi-input-immature.sqlite3") as db:
        assert track_reward(db, reward_block, [wallet_entry], maturity_depth=100) is RewardStatus.IMMATURE
        reward = db.connection.execute(
            "SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards"
        ).fetchone()
        assert tuple(reward) == (reward_atomic, "IMMATURE", "COMPLETE")
        assert financial_summary(db)["confirmed"] == 0


def test_multi_input_unverified_ownership_cannot_create_confirmed_income(tmp_path):
    block, rpc, context, principal_atomic, reward_atomic = _combined_output_ghost_pos(
        [60_000_000_001, 39_999_999_999]
    )
    original_rpc = rpc

    def mixed_ownership_rpc(method, args):
        value, error = original_rpc(method, args)
        if method == "getaddressinfo" and args == ["input-1"]:
            return {"ismine": False}, None
        return value, error

    normalized = normalize_reward_transaction(block, mixed_ownership_rpc, context)
    tx = block["tx"][0]
    reward_block = {"hash": block["hash"], "height": block["height"],
                    "coinstake": tx["txid"], **normalized.as_v2_fields()}
    wallet_entry = {
        "txid": tx["txid"], "blockhash": block["hash"], "category": "stake",
        "amount": _coins_from_atomic(principal_atomic + reward_atomic),
        "vout": 1, "confirmations": 101,
    }

    with IntelligenceDB(tmp_path / "multi-input-unverified.sqlite3") as db:
        assert track_reward(db, reward_block, [wallet_entry], maturity_depth=100) is RewardStatus.UNVERIFIED
        reward = db.connection.execute(
            "SELECT wallet_reward_atomic,status,data_completeness FROM staking_rewards"
        ).fetchone()
        assert tuple(reward) == (None, "UNVERIFIED", "PARTIAL")
        assert financial_summary(db)["confirmed"] == 0


def test_duplicate_prevouts_and_addresses_use_block_scoped_rpc_cache():
    prev_tx = "a" * 64
    block = {
        "hash": "b",
        "height": 10,
        "tx": [{
            "txid": "c" * 64,
            "vin": [{"txid": prev_tx, "vout": 0}, {"txid": prev_tx, "vout": 0}],
            "vout": [
                {"n": 0, "value": 10, "scriptPubKey": {"addresses": ["mine"]}},
                {"n": 1, "value": 1, "scriptPubKey": {"addresses": ["mine"]}},
            ],
        }],
    }
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": ["mine"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("gettxout") == 1
    assert [method for method, _ in calls].count("getaddressinfo") == 1
    assert [method for method, _ in calls].count("getrawtransaction") == 0
    assert len(calls) == 2
    assert len(result.inputs) == 2
    assert all(item.value_atomic == 1_000_000_000 for item in result.inputs)


def test_unique_prevouts_and_addresses_are_not_deduplicated():
    block = {
        "tx": [{
            "txid": "t",
            "vin": [
                {"txid": "a" * 64, "vout": 0},
                {"txid": "b" * 64, "vout": 1},
            ],
            "vout": [
                {"n": 0, "value": 10, "scriptPubKey": {"addresses": ["mine-a"]}},
                {"n": 1, "value": 10, "scriptPubKey": {"addresses": ["mine-b"]}},
            ],
        }],
    }
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": [f"mine-{len(calls)}"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("gettxout") == 2
    assert [method for method, _ in calls].count("getaddressinfo") >= 2


def test_cache_isolated_between_normalization_calls():
    prev_tx = "a" * 64
    block = {"tx": [{
        "txid": "t",
        "vin": [{"txid": prev_tx, "vout": 0}],
        "vout": [{"n": 0, "value": 10, "scriptPubKey": {"addresses": ["mine"]}}],
    }]}
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": ["mine"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    normalize_reward_transaction(block, rpc)
    normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("gettxout") == 2
    assert [method for method, _ in calls].count("getaddressinfo") == 2


def test_duplicate_historical_prevout_reuses_verified_transaction():
    prev_tx = "a" * 64
    prev_block = "b" * 64
    block = {"tx": [{
        "txid": "t",
        "vin": [{"txid": prev_tx, "vout": 0}, {"txid": prev_tx, "vout": 0}],
        "vout": [{"n": 0, "value": 10, "scriptPubKey": {"addresses": ["external"]}}],
    }]}
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            return {"txid": prev_tx, "blockhash": prev_block,
                    "vout": [{"value": 10, "scriptPubKey": {"addresses": ["external"]}}]}, None
        if method == "getaddressinfo":
            return {"ismine": False}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc, {prev_tx: prev_block})

    assert [method for method, _ in calls].count("gettxout") == 1
    assert [method for method, _ in calls].count("getrawtransaction") == 1
    assert [method for method, _ in calls].count("getaddressinfo") == 1
    assert all(item.value_atomic == 1_000_000_000 for item in result.inputs)


def test_ambiguous_address_result_remains_unknown():
    block = {"tx": [{
        "txid": "t",
        "vin": [],
        "vout": [
            {"n": 0, "value": 10, "scriptPubKey": {"addresses": ["ambiguous"]}},
            {"n": 1, "value": 10, "scriptPubKey": {"addresses": ["ambiguous"]}},
        ],
    }]}
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": ["ambiguous"]}}, None
        if method == "getaddressinfo":
            return {"ismine": None, "solvable": None}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("getaddressinfo") == 2
    assert all(output.ownership_status is OwnershipStatus.UNKNOWN for output in result.outputs)


def test_transient_address_error_is_retried_and_not_cached():
    block = {"tx": [{
        "txid": "t",
        "vin": [],
        "vout": [
            {"n": 0, "value": 10, "scriptPubKey": {"addresses": ["recovering"]}},
            {"n": 1, "value": 10, "scriptPubKey": {"addresses": ["recovering"]}},
        ],
    }]}
    calls = []
    address_results = iter((("RPC temporary failure", True), ({"ismine": False}, False)))

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return {"value": 10, "scriptPubKey": {"addresses": ["recovering"]}}, None
        if method == "getaddressinfo":
            result, is_error = next(address_results)
            return (None, result) if is_error else (result, None)
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("getaddressinfo") == 2
    assert result.outputs[0].ownership_status is OwnershipStatus.UNKNOWN
    assert result.outputs[1].ownership_status is OwnershipStatus.NOT_OWNED


def test_malformed_invalid_prevout_is_retried_not_cached():
    prev_tx = "a" * 64
    block = {"tx": [{
        "txid": "t",
        "vin": [{"txid": prev_tx, "vout": 0}, {"txid": prev_tx, "vout": 0}],
        "vout": [],
    }]}
    calls = []
    malformed = {"value": -1, "scriptPubKey": {"addresses": []}}

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return malformed, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)

    assert [method for method, _ in calls].count("gettxout") == 2
    assert all(item.value_atomic is None for item in result.inputs)
    assert all(item.ownership_status is OwnershipStatus.UNKNOWN for item in result.inputs)


def test_distinct_verified_block_context_hashes_do_not_share_prevout_cache():
    prev_tx = "a" * 64
    block = {"tx": [{
        "txid": "t",
        "vin": [{"txid": prev_tx, "vout": 0}],
        "vout": [],
    }]}
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            return None, None
        if method == "getrawtransaction":
            blockhash = args[2]
            return {"txid": prev_tx, "blockhash": blockhash,
                    "vout": [{"value": 10 if blockhash == "b" * 64 else 20}]}, None
        raise AssertionError(method)

    first = normalize_reward_transaction(block, rpc, {prev_tx: "b" * 64})
    second = normalize_reward_transaction(block, rpc, {prev_tx: "c" * 64})

    assert [method for method, _ in calls].count("getrawtransaction") == 2
    assert first.inputs[0].value_atomic == 1_000_000_000
    assert second.inputs[0].value_atomic == 2_000_000_000
