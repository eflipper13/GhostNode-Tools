"""Consensus and chain counter regressions for GNT-DATA-CORRECTNESS-FIX-01."""
import httpx
import pytest
from ghostnode import web
from ghostnode.config import Config
from ghostnode.intelligence.collectors import classify_block
from ghostnode.intelligence.db import IntelligenceDB


def block(version=672, outputs=None):
    return {"hash": "stake", "height": 2, "previousblockhash": "parent", "tx": [
        {"txid": "coin", "version": version, "vin": [{"txid": "prev", "vout": 0}],
         "vout": outputs if outputs is not None else [{"type": "data"}, {"type": "standard"}]}]}


def test_core_transaction_rule_ignores_missing_opcode_and_carry_forward():
    assert classify_block(block()) is True
    carry = block(outputs=[{"type": "data", "treasury_fund_cfwd": 1}, {"type": "standard"}])
    assert classify_block(carry) is True
    assert classify_block(block(version=416, outputs=[{"type": "standard"}])) is False
    assert classify_block(block(version=None)) is None
    assert classify_block(block(outputs=[{"type": "standard"}, {"type": "data"}])) is None
    assert classify_block({"hash": "x", "tx": [{"is_coinstake": True}]}) is None


@pytest.mark.anyio
async def test_real_blocks_api_counters_and_legacy_unknown(monkeypatch, tmp_path):
    path = tmp_path / "chain.sqlite3"
    with IntelligenceDB(path) as db:
        db.save_block(block(), "main", True, "coin")
        pow_block = block(version=416, outputs=[{"type": "standard"}])
        pow_block.update(hash="pow", height=3)
        db.save_block(pow_block, "main", False, None)
        db.save_block({"hash": "legacy", "height": 4, "tx": []}, "main", None, None)
        db.connection.execute("UPDATE chain_blocks SET is_pos=0 WHERE hash='legacy'")
        db.connection.commit()
        db.rebuild_validation_counters("main")
    monkeypatch.setattr(web, "_intelligence_path", lambda: path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web.create_app(Config())), base_url="http://test") as client:
        before = path.stat().st_mtime_ns
        response = await client.get("/api/intelligence/blocks")
        assert response.status_code == 200
        payload = response.json()
        assert payload["blocks"]["observed_blocks"] == 3
        assert payload["blocks"]["active_chain_blocks"] == 3
        assert payload["blocks"]["pos_blocks"] == 1
        assert {row["hash"]: row["pos_label"] for row in payload["data"]} == {
            "stake": "PoS", "pow": "PoW", "legacy": "Unknown"}
        assert len((await client.get("/api/intelligence/blocks?pos=false")).json()["data"]) == 1
        assert path.stat().st_mtime_ns == before
