import json
from pathlib import Path

import pytest

from ghostnode.intelligence.reward_adapter import EvidenceStatus, OwnershipStatus, normalize_reward_transaction
from ghostnode.intelligence.rewards import DataCompleteness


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


def _three_input_pos_block(output_values=(1003.1878,)):
    prevouts = [("a" * 64, 0), ("b" * 64, 1), ("c" * 64, 2)]
    outputs = [
        {"n": 0, "value": None, "type": "data",
         "treasury_fund_cfwd": "fixture", "gvr_fund_cfwd": "fixture",
         "scriptPubKey": {"asm": "OP_RETURN"}},
    ]
    outputs.extend(
        {"n": index, "value": value, "scriptPubKey": {
            "asm": "OP_ISCOINSTAKE", "addresses": ["wallet-address"]}}
        for index, value in enumerate(output_values, start=1)
    )
    block = {"hash": "e" * 64, "height": 1682432, "tx": [{
        "txid": "d" * 64,
        "vin": [{"txid": txid, "vout": vout} for txid, vout in prevouts],
        "vout": outputs,
    }]}
    return block, prevouts


def test_three_input_ghost_coinstake_attributes_exact_reward():
    block, prevouts = _three_input_pos_block()
    input_values = dict(zip(prevouts, (991.0, 8.0, 1.0)))
    calls = []

    def rpc(method, args):
        calls.append((method, args))
        if method == "gettxout":
            value = input_values.get((args[0], args[1]))
            return ({"value": value, "scriptPubKey": {"addresses": ["wallet-address"]}}
                    if value is not None else None), None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)

    assert result.status is EvidenceStatus.VERIFIED
    assert len(result.inputs) == 3
    assert all(item.ownership_status is OwnershipStatus.CONFIRMED for item in result.inputs)
    assert result.attribution.input_value_atomic == 100_000_000_000
    assert result.outputs[0].output_class == "data"
    assert result.outputs[0].value_atomic is None
    assert result.outputs[1].output_class == "principal"
    assert result.outputs[1].principal_value_atomic == 100_000_000_000
    assert result.attribution.principal_return_atomic == 100_000_000_000
    assert result.attribution.wallet_reward_atomic == 318_780_000
    assert result.attribution.completeness is DataCompleteness.COMPLETE
    assert [method for method, _ in calls].count("gettxout") == 3


@pytest.mark.parametrize("input_value,owned", [(None, True), (991.0, False)])
def test_multi_input_missing_value_or_unknown_owner_fails_closed(input_value, owned):
    block, prevouts = _three_input_pos_block()
    input_values = dict(zip(prevouts, (991.0, 8.0, 1.0)))
    input_values[prevouts[0]] = input_value

    def rpc(method, args):
        if method == "gettxout":
            value = input_values.get((args[0], args[1]))
            if value is None:
                return None, None
            return {"value": value, "scriptPubKey": {"addresses": ["wallet-address"]}}, None
        if method == "getaddressinfo":
            return {"ismine": owned}, None
        raise AssertionError(method)

    context = {txid: PREV_BLOCK for txid, _ in prevouts}
    result = normalize_reward_transaction(block, rpc, context)

    assert result.status is EvidenceStatus.PARTIAL
    assert result.attribution.wallet_reward_atomic is None
    assert result.attribution.completeness is DataCompleteness.PARTIAL


def test_multi_input_duplicate_reference_cannot_inflate_principal():
    block, prevouts = _three_input_pos_block()
    block["tx"][0]["vin"][2] = dict(block["tx"][0]["vin"][1])

    def rpc(method, args):
        if method == "gettxout":
            return {"value": 8.0, "scriptPubKey": {"addresses": ["wallet-address"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)
    assert result.status is EvidenceStatus.PARTIAL
    assert result.attribution.wallet_reward_atomic is None


def test_multiple_monetary_outputs_remain_ambiguous():
    block, _ = _three_input_pos_block(("1000.5", "2.6878"))

    def rpc(method, args):
        if method == "gettxout":
            value = {"a" * 64: 991.0, "b" * 64: 8.0, "c" * 64: 1.0}[args[0]]
            return {"value": value, "scriptPubKey": {"addresses": ["wallet-address"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)
    assert result.status is EvidenceStatus.PARTIAL
    assert all(output.output_class == "unknown" for output in result.outputs[1:])
    assert result.attribution.wallet_reward_atomic is None


@pytest.mark.parametrize("output_value", ["-1", "not-an-amount", "92233720368.54775808", None])
def test_invalid_or_missing_monetary_output_never_becomes_complete(output_value):
    block, _ = _three_input_pos_block((output_value,))

    def rpc(method, args):
        if method == "gettxout":
            return {"value": {"a" * 64: 991.0, "b" * 64: 8.0, "c" * 64: 1.0}[args[0]],
                    "scriptPubKey": {"addresses": ["wallet-address"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)
    assert result.status is EvidenceStatus.PARTIAL
    assert result.attribution.wallet_reward_atomic is None


def test_output_below_summed_principal_is_not_inferred_as_reward():
    block, _ = _three_input_pos_block(("999.99999999",))

    def rpc(method, args):
        if method == "gettxout":
            return {"value": {"a" * 64: 991.0, "b" * 64: 8.0, "c" * 64: 1.0}[args[0]],
                    "scriptPubKey": {"addresses": ["wallet-address"]}}, None
        if method == "getaddressinfo":
            return {"ismine": True}, None
        raise AssertionError(method)

    result = normalize_reward_transaction(block, rpc)
    assert result.status is EvidenceStatus.PARTIAL
    assert result.attribution.wallet_reward_atomic is None
