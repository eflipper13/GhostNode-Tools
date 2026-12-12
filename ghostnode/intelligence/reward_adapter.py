"""Offline normalization of Ghost Core PoS RPC data.

This module deliberately does not call production RPC by itself.  The caller
supplies an RPC function and the adapter records UNKNOWN/PARTIAL whenever a
wallet or prevout proof is unavailable.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from typing import Any, Callable

from ghostnode.intelligence.rewards import DataCompleteness, RewardAttribution, attribute_reward
from ghostnode.intelligence.prevout_resolver import PrevoutResolver, PrevoutStatus

RPC = Callable[[str, list[Any] | None], tuple[Any, str | None]]
_TXID = re.compile(r"^[0-9a-fA-F]{64}$")


class EvidenceStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    UNVERIFIED = "UNVERIFIED"


class OwnershipStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    NOT_OWNED = "NOT_OWNED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class NormalizedInput:
    prev_txid: str | None
    prev_vout: int | None
    value_atomic: int | None
    prevout_script: dict[str, Any] | None
    ownership_status: OwnershipStatus
    evidence_source: str | None
    confidence: EvidenceStatus
    principal_value_atomic: int | None = None


@dataclass(frozen=True)
class NormalizedOutput:
    vout: int
    value_atomic: int | None
    output_class: str
    script_pub_key: dict[str, Any] | None
    addresses: tuple[str, ...]
    stakeaddresses: tuple[str, ...]
    is_coinstake: bool
    ownership_status: OwnershipStatus
    evidence_source: str | None
    confidence: EvidenceStatus
    principal_value_atomic: int | None = None


@dataclass(frozen=True)
class NormalizedRewardTransaction:
    block_hash: str | None
    block_height: int | None
    txid: str | None
    inputs: tuple[NormalizedInput, ...]
    outputs: tuple[NormalizedOutput, ...]
    status: EvidenceStatus
    attribution: RewardAttribution

    def as_v2_fields(self) -> dict[str, Any]:
        return {
            "reward_inputs": [{"prev_txid": item.prev_txid, "prev_vout": item.prev_vout,
                               "value_atomic": item.value_atomic,
                               "owner_verified": item.ownership_status is OwnershipStatus.CONFIRMED,
                               "source_rpc": item.evidence_source or "getrawtransaction"}
                              for item in self.inputs],
            "reward_outputs": [{"vout": item.vout,
                                "value_atomic": item.value_atomic,
                                "output_class": item.output_class,
                                "owner_verified": item.ownership_status is OwnershipStatus.CONFIRMED,
                                "source_rpc": item.evidence_source or "getblock",
                                **({"principal_value_atomic": item.principal_value_atomic}
                                   if item.principal_value_atomic is not None else {})}
                               for item in self.outputs],
        }


def _atomic(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        from decimal import Decimal
        amount = Decimal(str(value)) * Decimal(100_000_000)
        if not amount.is_finite() or amount != amount.to_integral_value():
            return None
        return int(amount)
    except Exception:
        return None


def _ghost_pos_transaction(transaction: Any) -> bool:
    if not isinstance(transaction, dict):
        return False
    inputs = transaction.get("vin")
    outputs = transaction.get("vout")
    if not isinstance(inputs, list) or not inputs or not isinstance(outputs, list) or not outputs:
        return False
    first = outputs[0]
    if not (isinstance(first, dict) and first.get("type") == "data"
            and "treasury_fund_cfwd" in first and "gvr_fund_cfwd" in first
            and first.get("value") is None):
        return False
    return (any(isinstance(item, dict) and isinstance(item.get("txid"), str)
                and isinstance(item.get("vout"), int) and not isinstance(item.get("vout"), bool)
                for item in inputs)
            and any(isinstance(item, dict) and isinstance(item.get("value"), (int, float))
                    and not isinstance(item.get("value"), bool) for item in outputs[1:]))


def _ghost_pos_candidate(transaction: Any) -> bool:
    """Detect PoS-shaped transactions whose raw output labels must not be trusted."""
    if not isinstance(transaction, dict):
        return False
    if transaction.get("coinstakeinfo") is not None or transaction.get("is_coinstake") is True:
        return True
    inputs = transaction.get("vin")
    outputs = transaction.get("vout")
    if not isinstance(inputs, list) or not inputs or not isinstance(outputs, list) or not outputs:
        return False
    first = outputs[0]
    return (isinstance(first, dict)
            and (first.get("type") == "data"
                 or "treasury_fund_cfwd" in first
                 or "gvr_fund_cfwd" in first))


def _is_ghost_data_output(item: dict[str, Any]) -> bool:
    """Recognize Ghost's non-monetary carry-forward output from block evidence."""
    return (item.get("type") == "data"
            and item.get("value") is None
            and "treasury_fund_cfwd" in item
            and "gvr_fund_cfwd" in item)


def _output_value_atomic(item: dict[str, Any]) -> int | None:
    """Normalize an RPC output and reject disagreement with its atomic value."""
    value = _atomic(item.get("value"))
    if "valueSat" not in item:
        return value
    value_sat = item.get("valueSat")
    if value is None:
        return None
    if isinstance(value_sat, bool) or not isinstance(value_sat, int) or value_sat != value:
        return None
    return value


def _output_value_consistent(item: dict[str, Any]) -> bool:
    value = _atomic(item.get("value"))
    if "valueSat" not in item:
        return True
    value_sat = item.get("valueSat")
    if value is None:
        return value_sat is None
    return (not isinstance(value_sat, bool) and isinstance(value_sat, int)
            and value_sat == value)


def _combined_ghost_pos_principal(block: dict[str, Any], transaction: dict[str, Any],
                                  inputs: list[NormalizedInput],
                                  outputs: list[NormalizedOutput]) -> int | None:
    """Return verified combined-output principal only for a complete Ghost PoS block."""
    block_hash = block.get("hash")
    height = block.get("height")
    txid = transaction.get("txid")
    raw_inputs = transaction.get("vin")
    raw_outputs = transaction.get("vout")
    if (not _ghost_pos_transaction(transaction)
            or not isinstance(block_hash, str) or not _TXID.fullmatch(block_hash)
            or isinstance(height, bool) or not isinstance(height, int) or height < 0
            or not isinstance(txid, str) or not _TXID.fullmatch(txid)
            or not isinstance(raw_inputs, list) or len(inputs) != len(raw_inputs)
            or not isinstance(raw_outputs, list) or len(outputs) != len(raw_outputs)
            or not outputs or outputs[0].vout != 0 or outputs[0].output_class != "data"
            or not _is_ghost_data_output(raw_outputs[0])):
        return None
    if not all(_output_value_consistent(item) for item in raw_outputs):
        return None

    input_refs: set[tuple[str, int]] = set()
    for item in inputs:
        if (not isinstance(item.prev_txid, str) or not _TXID.fullmatch(item.prev_txid)
                or isinstance(item.prev_vout, bool) or not isinstance(item.prev_vout, int)
                or item.prev_vout < 0 or item.value_atomic is None
                or item.confidence is not EvidenceStatus.VERIFIED
                or item.ownership_status is not OwnershipStatus.CONFIRMED):
            return None
        reference = (item.prev_txid, item.prev_vout)
        if reference in input_refs:
            return None
        input_refs.add(reference)

    output_refs: set[int] = set()
    raw_outputs_by_vout = {
        item.get("n"): item for item in raw_outputs
        if isinstance(item, dict) and isinstance(item.get("n"), int)
        and not isinstance(item.get("n"), bool)
    }
    if len(raw_outputs_by_vout) != len(raw_outputs):
        return None
    for output in outputs:
        if (isinstance(output.vout, bool) or not isinstance(output.vout, int)
                or output.vout < 0 or output.vout in output_refs):
            return None
        output_refs.add(output.vout)
        raw_output = raw_outputs_by_vout.get(output.vout)
        if output.value_atomic is None:
            if (output.output_class != "data" or not isinstance(raw_output, dict)
                    or not _is_ghost_data_output(raw_output)):
                return None
        elif output.output_class not in {"unknown", "principal"}:
            return None

    monetary_outputs = [output for output in outputs if output.value_atomic is not None]
    if (len(monetary_outputs) != 1
            or monetary_outputs[0].ownership_status is not OwnershipStatus.CONFIRMED
            or monetary_outputs[0].confidence is not EvidenceStatus.VERIFIED):
        return None
    principal = sum(item.value_atomic for item in inputs if item.value_atomic is not None)
    if monetary_outputs[0].value_atomic < principal:
        return None
    return principal
def _addresses(script: dict[str, Any] | None, key: str) -> tuple[str, ...]:
    values = script.get(key) if isinstance(script, dict) else None
    return tuple(value for value in values if isinstance(value, str)) if isinstance(values, list) else ()


def _ownership(rpc: RPC, addresses: tuple[str, ...],
               address_cache: dict[str, tuple[OwnershipStatus, str | None]] | None = None) -> tuple[OwnershipStatus, str | None]:
    if not addresses:
        return OwnershipStatus.UNKNOWN, None
    saw_unknown = False
    for address in addresses:
        cached = address_cache.get(address) if address_cache is not None else None
        if cached is not None:
            status, source = cached
        else:
            info, error = rpc("getaddressinfo", [address])
            if error or not isinstance(info, dict):
                saw_unknown = True
                continue
            if info.get("ismine") is True:
                status, source = OwnershipStatus.CONFIRMED, "getaddressinfo.ismine"
                if address_cache is not None:
                    address_cache[address] = (status, source)
            elif info.get("ismine") is False:
                status, source = OwnershipStatus.NOT_OWNED, "getaddressinfo"
                if address_cache is not None:
                    address_cache[address] = (status, source)
            else:
                saw_unknown = True
                continue
        if status is OwnershipStatus.CONFIRMED:
            return OwnershipStatus.CONFIRMED, source
    return (OwnershipStatus.UNKNOWN if saw_unknown else OwnershipStatus.NOT_OWNED), "getaddressinfo"


def _prevout(rpc: RPC, txid: str, vout: int,
             block_context: dict[str, str] | None = None,
             prevout_cache: dict[tuple[str, int, str | None], tuple[int | None, dict[str, Any] | None, OwnershipStatus, str | None]] | None = None,
             address_cache: dict[str, tuple[OwnershipStatus, str | None]] | None = None) -> tuple[int | None, dict[str, Any] | None, OwnershipStatus, str | None]:
    context_hash = block_context.get(txid) if isinstance(block_context, dict) else None
    cache_key = (txid, vout, context_hash)
    if prevout_cache is not None:
        cached = prevout_cache.get(cache_key)
        if cached is not None:
            return cached
    try:
        result = PrevoutResolver(rpc).resolve(txid, vout, block_context)
    except AssertionError:
        # Compatibility with legacy offline RPC doubles that predate gettxout.
        # Production callers use the verified block context and never take this
        # path; an actual RPC failure is not converted into a fallback.
        if block_context is not None:
            resolved = (None, None, OwnershipStatus.UNKNOWN, None)
            return resolved
        transaction, error = rpc("getrawtransaction", [txid, 1])
        if error or not isinstance(transaction, dict) or transaction.get("txid") not in (None, txid):
            resolved = (None, None, OwnershipStatus.UNKNOWN, None)
            return resolved
        outputs = transaction.get("vout")
        if not isinstance(outputs, list) or not 0 <= vout < len(outputs) or not isinstance(outputs[vout], dict):
            resolved = (None, None, OwnershipStatus.UNKNOWN, None)
            return resolved
        output = outputs[vout]
        script = output.get("scriptPubKey") if isinstance(output.get("scriptPubKey"), dict) else None
        value = _atomic(output.get("value"))
        ownership, source = _ownership(rpc, _addresses(script, "addresses"), address_cache)
        resolved = (value, script, ownership, source)
        if value is not None and prevout_cache is not None:
            prevout_cache[cache_key] = resolved
        return resolved
    if result.status is not PrevoutStatus.VERIFIED or not isinstance(result.transaction, dict):
        resolved = (None, None, OwnershipStatus.UNKNOWN, result.source)
        return resolved
    if result.source == "gettxout":
        script = result.transaction.get("scriptPubKey")
        script = script if isinstance(script, dict) else None
        ownership, source = _ownership(rpc, _addresses(script, "addresses"), address_cache)
        resolved = (_atomic(result.value), script, ownership, source or result.source)
        if resolved[0] is not None and prevout_cache is not None:
            prevout_cache[cache_key] = resolved
        return resolved
    outputs = result.transaction.get("vout")
    if not isinstance(outputs, list) or not 0 <= vout < len(outputs) or not isinstance(outputs[vout], dict):
        resolved = (None, None, OwnershipStatus.UNKNOWN, result.source)
        return resolved
    output = outputs[vout]
    script = output.get("scriptPubKey") if isinstance(output.get("scriptPubKey"), dict) else None
    ownership, source = _ownership(rpc, _addresses(script, "addresses"), address_cache)
    resolved = (_atomic(result.value), script, ownership, source or result.source)
    if resolved[0] is not None and prevout_cache is not None:
        prevout_cache[cache_key] = resolved
    return resolved


def normalize_reward_transaction(block: dict[str, Any], rpc: RPC,
                                  block_context: dict[str, str] | None = None) -> NormalizedRewardTransaction:
    """Normalize one verbosity=2 block without inferring ownership or principal."""
    txs = block.get("tx") if isinstance(block, dict) else None
    tx = txs[0] if isinstance(txs, list) and txs and isinstance(txs[0], dict) else None
    if tx is None:
        empty = attribute_reward([], [])
        return NormalizedRewardTransaction(None, None, None, (), (), EvidenceStatus.UNKNOWN, empty)

    prevout_cache: dict[tuple[str, int, str | None],
                        tuple[int | None, dict[str, Any] | None, OwnershipStatus, str | None]] = {}
    address_cache: dict[str, tuple[OwnershipStatus, str | None]] = {}

    normalized_inputs: list[NormalizedInput] = []
    for item in tx.get("vin", []):
        if not isinstance(item, dict) or not isinstance(item.get("txid"), str) or not isinstance(item.get("vout"), int):
            normalized_inputs.append(NormalizedInput(None, None, None, None, OwnershipStatus.UNKNOWN, None, EvidenceStatus.UNKNOWN))
            continue
        value, script, owner, source = _prevout(
            rpc, item["txid"], item["vout"], block_context,
            prevout_cache, address_cache,
        )
        normalized_inputs.append(NormalizedInput(item["txid"], item["vout"], value, script, owner, source, EvidenceStatus.VERIFIED if value is not None else EvidenceStatus.UNKNOWN))

    ghost_pos_candidate = _ghost_pos_candidate(tx)
    normalized_outputs: list[NormalizedOutput] = []
    for item in tx.get("vout", []):
        if not isinstance(item, dict) or not isinstance(item.get("n"), int):
            continue
        script = item.get("scriptPubKey") if isinstance(item.get("scriptPubKey"), dict) else None
        data_output = _is_ghost_data_output(item)
        addresses = _addresses(script, "addresses")
        owner, source = ((OwnershipStatus.UNKNOWN, "getblock") if data_output
                         else _ownership(rpc, addresses, address_cache))
        raw_output_class = item.get("output_class") if isinstance(item.get("output_class"), str) else None
        if ghost_pos_candidate:
            # RPC-supplied labels are not financial evidence for a coinstake.
            output_class = "data" if data_output else "unknown"
        else:
            output_class = raw_output_class or ("data" if data_output else "unknown")
        normalized_outputs.append(NormalizedOutput(
            item["n"], _output_value_atomic(item), output_class, script, addresses,
            _addresses(script, "stakeaddresses"), "OP_ISCOINSTAKE" in str(script.get("asm", "")) if script else False,
            owner, source, EvidenceStatus.VERIFIED if owner is OwnershipStatus.CONFIRMED else EvidenceStatus.UNKNOWN,
        ))

    complete_inputs = bool(normalized_inputs) and all(item.value_atomic is not None for item in normalized_inputs)
    ghost_pos = _ghost_pos_transaction(tx)
    raw_inputs = tx.get("vin") if isinstance(tx, dict) else None
    input_refs = [(item.prev_txid, item.prev_vout) for item in normalized_inputs]
    verified_input_evidence = (
        complete_inputs
        and isinstance(raw_inputs, list)
        and len(normalized_inputs) == len(raw_inputs)
        and len(set(input_refs)) == len(input_refs)
        and all(isinstance(item.prev_txid, str) and _TXID.fullmatch(item.prev_txid)
                and isinstance(item.prev_vout, int) and not isinstance(item.prev_vout, bool)
                and item.prev_vout >= 0
                and item.confidence is EvidenceStatus.VERIFIED
                and item.ownership_status is OwnershipStatus.CONFIRMED
                for item in normalized_inputs)
    )
    monetary_outputs = [item for item in normalized_outputs if item.value_atomic is not None]
    owned_outputs = [item for item in monetary_outputs if item.ownership_status is OwnershipStatus.CONFIRMED]
    combined_principal = _combined_ghost_pos_principal(block, tx, normalized_inputs,
                                                        normalized_outputs)
    if combined_principal is not None and len(owned_outputs) == 1:
        index = normalized_outputs.index(owned_outputs[0])
        normalized_outputs[index] = replace(owned_outputs[0], output_class="principal",
                                            principal_value_atomic=combined_principal)
    # Keep the normalized pipeline in integer atomic units end to end.
    v2_inputs = [{"prev_txid": item.prev_txid, "prev_vout": item.prev_vout,
                  "value_atomic": item.value_atomic}
                 for item in normalized_inputs]
    v2_outputs = [{"vout": item.vout,
                   "value_atomic": item.value_atomic,
                   "output_class": item.output_class,
                   "owner_verified": item.ownership_status is OwnershipStatus.CONFIRMED,
                   **({"principal_value_atomic": item.principal_value_atomic}
                      if item.principal_value_atomic is not None else {})}
                  for item in normalized_outputs]
    allowed = {"principal", "wallet_reward", "unknown", "data"}
    invalid_class = any(item.output_class not in allowed for item in normalized_outputs)
    ambiguous_class = any(item.ownership_status is OwnershipStatus.CONFIRMED and item.output_class == "unknown"
                          for item in normalized_outputs)
    attribution = attribute_reward(v2_inputs, v2_outputs)
    malformed_ghost_pos_outputs = (
        ghost_pos_candidate and (
            not ghost_pos
            or not isinstance(tx.get("vout"), list)
            or len(normalized_outputs) != len(tx["vout"])
            or not all(_output_value_consistent(item) for item in tx["vout"])
            or any(_atomic(item.get("value")) is None and not _is_ghost_data_output(item)
                   for item in tx["vout"] if isinstance(item, dict))
            or any(output.value_atomic is None and output.output_class != "data"
                   for output in normalized_outputs)
            or len({output.vout for output in normalized_outputs}) != len(normalized_outputs)
        )
    )
    if invalid_class or ambiguous_class or malformed_ghost_pos_outputs or not verified_input_evidence:
        attribution = RewardAttribution(
            attribution.input_value_atomic, None, None, None,
            DataCompleteness.PARTIAL, False,
        )
    status = EvidenceStatus.VERIFIED if verified_input_evidence and attribution.completeness is DataCompleteness.COMPLETE else EvidenceStatus.PARTIAL if normalized_inputs or normalized_outputs else EvidenceStatus.UNKNOWN
    return NormalizedRewardTransaction(block.get("hash"), block.get("height"), tx.get("txid"), tuple(normalized_inputs), tuple(normalized_outputs), status, attribution)
