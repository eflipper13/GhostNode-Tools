"""Offline audit regressions. Never invoke production RPC or production SQLite."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import threading
import time

import httpx
import pytest

from ghostnode import web
from ghostnode.config import Config
from ghostnode.dashboard_snapshot import SnapshotFlight
from ghostnode.intelligence.db import IntelligenceDB
from ghostnode.intelligence.runner import operation_run_status
from ghostnode.intelligence.views import overview
from ghostnode.network import NetworkSettings


def snapshot():
    return {"status": "OK", "updated_at": datetime.now(timezone.utc).isoformat(),
            "data": {"first_run": {"status": "OK"}}, "alerts": []}


def test_two_listener_loops_share_one_hanging_collection(monkeypatch, tmp_path):
    release = threading.Event()
    started = threading.Event()
    calls = []

    def hanging(config):
        calls.append(1)
        started.set()
        assert release.wait(5)
        return snapshot()

    monkeypatch.setattr(web, "collect_dashboard", hanging)
    monkeypatch.setattr(web, "SnapshotFlight", lambda collect: SnapshotFlight(collect, wait_seconds=.1))
    monkeypatch.setattr(web, "_intelligence_path", lambda: tmp_path / 'missing.sqlite3')
    monkeypatch.setattr('ghostnode.network.available_lan_ipv4', lambda: ('192.168.10.2',))
    app = web.create_app(Config(), network_settings=NetworkSettings('localhost_lan', '192.168.10.2', 44678, 'trusted_lan'))

    async def listener(host):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=f'http://{host}:44678') as client:
            requests = [asyncio.create_task(client.get('/api/status')) for _ in range(20)]
            await asyncio.sleep(.02)
            before = time.monotonic()
            for path in ('/api/network/settings', '/api/intelligence/overview', '/favicon.svg'):
                assert (await asyncio.wait_for(client.get(path), .3)).status_code == 200
            elapsed = time.monotonic() - before
            responses = await asyncio.gather(*requests)
            assert all(x.json()['collection_status'] == 'UNAVAILABLE' for x in responses)
            assert all(x.json()['status'] == 'UNKNOWN' for x in responses)
            return elapsed

    try:
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(asyncio.run, listener(host)) for host in ('127.0.0.1', '192.168.10.2')]
            elapsed = [f.result(timeout=3) for f in futures]
        assert started.is_set()
        assert len(calls) == 1
        print('two-listener health/intelligence latency seconds:', elapsed)
    finally:
        release.set()


@pytest.mark.asyncio
async def test_snapshot_timeout_cache_failure_and_cancellation():
    release = threading.Event()
    calls = []
    def collect():
        calls.append(1)
        release.wait(2)
        return snapshot()
    flight = SnapshotFlight(collect, wait_seconds=.02, cache_seconds=.1)
    first = asyncio.create_task(flight.get())
    await asyncio.sleep(.005)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    try:
        assert (await flight.get())['status'] == 'UNKNOWN'
        assert len(calls) == 1
    finally:
        release.set()
    await asyncio.sleep(.03)
    assert (await flight.get())['status'] == 'OK'
    assert len(calls) == 1
    await asyncio.sleep(.11)
    flight.collect = lambda: (_ for _ in ()).throw(RuntimeError('synthetic unavailable'))
    unavailable = await flight.get()
    assert unavailable['stale'] is True
    assert unavailable['status'] == 'UNKNOWN'
    assert unavailable['data']['first_run']['status'] == 'UNKNOWN'


@pytest.mark.parametrize('auth', ['token_required', 'trusted_lan'])
@pytest.mark.parametrize('mode', ['localhost', 'localhost_lan'])
@pytest.mark.asyncio
async def test_snapshot_reports_complete_validated_listener_set(monkeypatch, mode, auth):
    monkeypatch.setattr('ghostnode.network.available_lan_ipv4', lambda: ('192.168.10.2',))
    monkeypatch.setattr(web, 'collect_dashboard', lambda config: snapshot())
    settings = NetworkSettings(mode, '192.168.10.2' if mode == 'localhost_lan' else None, 44678, auth)
    app = web.create_app(Config(), network_settings=settings, dashboard_token='fixture-token')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:44678') as client:
        response = await client.get('/api/status')
    first_run = response.json()['data']['first_run']
    assert first_run['dashboard_bind'] == '127.0.0.1'
    network = first_run['dashboard_listeners']
    assert network['mode'] == mode
    assert network['bind_addresses'] == (['127.0.0.1', '192.168.10.2'] if mode == 'localhost_lan' else ['127.0.0.1'])
    assert network['lan_auth_mode'] == (auth if mode == 'localhost_lan' else 'token_required')


@pytest.mark.parametrize('result,expected', [
    ({'status':'OK'}, 'SUCCESS'), ({'rpc_status':'OK'}, 'SUCCESS'),
    ({'status':'COMPLETE','processed':0}, 'SUCCESS'),
    ({'status':'PARTIAL'}, 'PARTIAL'), ({'rpc_status':'UNKNOWN'}, 'PARTIAL'),
    ({'status':'RPC_BUDGET_EXHAUSTED'}, 'PARTIAL'), ({'status':'STALE'}, 'PARTIAL'),
    ({'status':'UNAVAILABLE'}, 'FAILED'), ({'status':'RPC_ERROR'}, 'FAILED'),
    ({}, 'PARTIAL'), (None, 'PARTIAL'),
    ({'blocks':{'status':'OK'}, 'snapshot':{'rpc_status':'UNKNOWN'}, 'history_recovery':{'status':'COMPLETE'}}, 'PARTIAL'),
])
def test_operation_status_policy(result, expected):
    assert operation_run_status(result) == expected


@pytest.mark.parametrize('rpc_status,age,expected', [('OK',0,'OK'), ('UNKNOWN',0,'UNKNOWN'), ('PARTIAL',0,'UNKNOWN'), ('OK',31,'STALE')])
def test_overview_snapshot_health(tmp_path, rpc_status, age, expected):
    path = tmp_path / 'fixture.sqlite3'
    now = datetime.now(timezone.utc)
    with IntelligenceDB(path) as db:
        db.save_snapshot({'captured_at':(now-timedelta(minutes=age)).isoformat(), 'wallet_name':'fixture', 'rpc_status':rpc_status})
    assert overview(path, now=now)['status'] == expected


def test_duplicate_network_rpc_is_shared_only_within_snapshot(monkeypatch):
    from ghostnode.collectors.rpc import _call, snapshot_rpc_cache
    calls = []
    monkeypatch.setattr('ghostnode.collectors.rpc._execute_call', lambda *args: (calls.append(args) or ({'connections':3}, None)))
    with snapshot_rpc_cache():
        assert _call('getnetworkinfo', Config()) == _call('getnetworkinfo', Config())
    assert len(calls) == 1
    _call('getnetworkinfo', Config())
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_rpc_timeout_burst_is_bounded_and_failures_are_visible(monkeypatch):
    import subprocess
    from ghostnode.models.results import Result, Status
    calls = []
    active = []
    maximum = []
    def timeout_run(command, **kwargs):
        calls.append(command[-1])
        active.append(1)
        maximum.append(len(active))
        try:
            time.sleep(.025)
            assert kwargs['timeout'] == .02
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        finally:
            active.pop()
    monkeypatch.setattr('ghostnode.collectors.rpc.subprocess.run', timeout_run)
    monkeypatch.setattr(web, 'collect_wallet', lambda config: Result(Status.UNKNOWN, {}))
    monkeypatch.setattr(web, 'collect_staking', lambda *args: Result(Status.UNKNOWN, {}))
    monkeypatch.setattr(web, 'collect_service', lambda config: Result(Status.OK, {}))
    monkeypatch.setattr(web, 'collect_system', lambda: Result(Status.OK, {}))
    config = Config(cli_path='synthetic-ghost-cli', timeout=.02)
    flight = SnapshotFlight(lambda: web.collect_dashboard(config), wait_seconds=.01)
    results = await asyncio.gather(*(flight.get() for _ in range(30)))
    assert all(x['status'] == 'UNKNOWN' for x in results)
    await asyncio.sleep(.15)
    result = await flight.get()
    assert result['status'] == 'ERROR'
    assert any('timed out' in x['message'] for x in result['alerts'])
    assert sorted(calls) == ['getblockchaininfo', 'getnetworkinfo', 'getpeerinfo']
    assert max(maximum) == 1


def test_worker_records_degraded_outcome_and_diagnostic(tmp_path):
    from ghostnode.intelligence.runner import CollectorRunner
    runner = CollectorRunner(Config(), tmp_path/'fixture.sqlite3')
    runner.preflight = lambda: (True, None)
    def operation():
        runner.stop_event.set()
        return {'rpc_status':'UNKNOWN'}
    runner._worker('snapshot', 900, operation)
    with IntelligenceDB(runner.db_path) as db:
        row = db.connection.execute('SELECT * FROM collector_runs').fetchone()
        assert row['status'] == 'PARTIAL'
        assert row['error_code'] == 'COLLECTION_DEGRADED'
        assert 'UNKNOWN' in row['error_message']


@pytest.mark.parametrize("value", [None, {}, []])
def test_missing_snapshot_responses_are_not_healthy(value):
    from ghostnode.intelligence.collectors import prepare_snapshot
    assert prepare_snapshot(lambda method, args: (value, None))["rpc_status"] == "UNKNOWN"


def test_once_missing_result_is_partial(tmp_path):
    from ghostnode.intelligence.runner import CollectorRunner
    runner = CollectorRunner(Config(), tmp_path/"fixture.sqlite3")
    runner.preflight = lambda: (True, None)
    runner.run_snapshot = lambda: {"rpc_status":"OK"}
    runner.run_blocks = lambda: None
    runner.run_history_recovery = lambda: {"status":"COMPLETE"}
    assert runner.once() == 1
    with IntelligenceDB(runner.db_path) as db:
        assert db.connection.execute("SELECT status FROM collector_runs").fetchone()[0] == "PARTIAL"
