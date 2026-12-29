from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest
from ghostnode import __version__


ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "ghostnode" / "templates" / "dashboard.html"
ARTIFACTS = ROOT / "test-results"
ENDPOINTS = {
    "overview": "/api/intelligence/overview",
    "performance": "/api/intelligence/performance",
    "rewards": "/api/intelligence/rewards",
    "blocks": "/api/intelligence/blocks",
    "collector": "/api/intelligence/collector",
    "history": "/api/intelligence/history",
}


def synthetic_snapshot():
    return {
        "status": "OK",
        "updated_at": "2026-12-12T12:00:00+00:00",
        "alerts": [{"source": "Synthetic warning", "status": "WARN", "message": "Fixture alert remains visible across tabs."}],
        "data": {
            "status": {"status": "OK", "data": {"blockchain": {
                "blocks": 1200, "headers": 1200, "verification_progress": 1.0, "initial_block_download": False,
            }, "network": {"version": "0.99.0-test"}}},
            "network": {"status": "OK", "data": {
                "connections": {"total": 8, "inbound": 3, "outbound": 5},
                "protocol_versions": ["test-protocol"], "ping_summary": {"min_ms": 1, "avg_ms": 2, "max_ms": 3},
                "peers": [], "peer_count": 0,
            }},
            "system": {"status": "OK", "data": {
                "cpu": {"usage_percent": 12.5}, "memory": {"used": {"bytes": 100}, "total": {"bytes": 1000}, "usage_percent": 10},
                "swap": {"used": {"bytes": 0}, "total": {"bytes": 500}, "usage_percent": 0},
                "disk": {"used": {"bytes": 1000}, "total": {"bytes": 10000}, "usage_percent": 10},
                "uptime": {"seconds": 3600}, "hostname": "synthetic-arm64",
            }},
            "service": {"status": "OK", "data": {"service": "ghost-core", "activeState": "active", "subState": "running"}},
            "wallet": {"status": "OK", "data": {
                "wallet_name": "synthetic-wallet", "loaded": True, "total_balance_atomic": "123456789",
                "balances_atomic": {"trusted": "100000000", "blind_trusted": "0", "anon_trusted": "0", "immature": "0", "staked": "0"},
                "balances": {"mine": {"untrusted_pending": 0}}, "readiness": "WALLET_READY", "encryption": "ENCRYPTED",
            }},
            "staking": {"status": "OK", "data": {
                "enabled": True, "staking": True, "wallet_weight": "200000000", "network_weight": "9000000000",
                "minstakeabledepth": 100, "expected_time": 3600, "difficulty": 1.25, "percent_year_reward": 4.0,
                "intelligence": {"wallet_share_percent": 2.22, "probability_24h_percent": 1.5,
                    "probability_7d_percent": 10.1, "probability_30d_percent": 35.2, "historical_data_available": True},
            }},
            "first_run": {"status": "OK", "mode": "READ_ONLY", "wallet_readiness": "WALLET_READY",
                "staking_monitoring": "STAKING_MONITORING_READY", "backup_status": "GUIDANCE_AVAILABLE",
                "dashboard_bind": "LOCALHOST_ONLY", "read_only": True},
        },
    }


def synthetic_responses():
    reward_rows = [
        {"event_time": "2026-12-01T10:00:00+00:00", "created_at": "2026-12-01T10:01:00+00:00",
         "status": "MATURED", "data_completeness": "COMPLETE", "wallet_reward_atomic": 1,
         "block_reward_atomic": 2, "treasury_reward_atomic": 0, "gvr_reward_atomic": 0, "source_rpc": "synthetic"},
        {"event_time": "2026-12-02T10:00:00+00:00", "created_at": "2026-12-02T10:01:00+00:00",
         "status": "UNVERIFIED", "data_completeness": "PARTIAL", "wallet_reward_atomic": None,
         "block_reward_atomic": None, "treasury_reward_atomic": None, "gvr_reward_atomic": None, "source_rpc": "synthetic"},
    ]
    block_rows = [{"height": 1200 - index, "hash": f"synthetic-block-{index}", "block_time_display": "2026-12-01 10:00:00",
        "active_label": "ACTIVE", "tx_count_display": 3, "coinstake_txid": f"synthetic-coinstake-{index}"} for index in range(45)]
    return {
        "overview": {"status": "OK", "data": {"staking": {"wallet_weight": 200000000},
            "rewards": {"confirmed": 1, "pending": 0, "orphaned": 0, "spent": 0, "unverified": 1},
            "chain_state": {"tip_height": 1200, "tip_hash": "synthetic-tip-hash"}, "last_snapshot": "2026-12-12T11:59:00+00:00"}},
        "performance": {"status": "OK", "data": [{"captured_at": "2026-12-12T11:00:00+00:00"}], "series": {
            "network_weight": [{"value": 9000000000}], "difficulty": [{"value": 1.25}], "expected_time": [{"value": 3600}],
            "cumulative_confirmed_rewards": [{"value_atomic": 1}],}},
        "rewards": {"status": "OK", "data": reward_rows},
        "blocks": {"status": "OK", "data": block_rows, "blocks": {"observed_blocks": 1200, "active_chain_blocks": 1198,
            "orphaned_blocks": 2, "pos_blocks": 400, "wallet_stake_blocks": 3, "reorg_count": 1},
            "tx_completeness": {"percent": 98.5, "complete_blocks": 100, "incomplete_blocks": 2}},
        "collector": {"status": "OK", "data": {"last_run": {"status": "SUCCESS", "finished_at": "2026-12-12T11:59:00+00:00", "error_message": None},
            "last_successful_run": {"finished_at": "2026-12-12T11:59:00+00:00"}, "chain_state": {"last_scanned_height": 1200},
            "database_bytes": 1024, "sqlite_integrity": "ok"}},
        "history": {"status": "COMPLETE", "data": {"status": "COMPLETE", "updated_at": "2026-12-12T11:59:00+00:00",
            "pages_scanned": None, "next_skip": 100, "entry_cursor": 0, "unresolved_count": 0, "limit_reached": False,
            "coverage_note": "Synthetic wallet history only; not a full chain scan."}},
    }


@dataclass
class BrowserState:
    snapshot: dict = field(default_factory=synthetic_snapshot)
    responses: dict = field(default_factory=synthetic_responses)
    failures: set[str] = field(default_factory=set)
    partial: set[str] = field(default_factory=set)
    empty: set[str] = field(default_factory=set)
    delays: dict[str, float] = field(default_factory=dict)
    counts: Counter = field(default_factory=Counter)
    active: Counter = field(default_factory=Counter)
    max_active: Counter = field(default_factory=Counter)
    lock: threading.Lock = field(default_factory=threading.Lock)
    regression: str | None = None


class LocalDashboardServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        return

    def send_body(self, status: int, content_type: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        state: BrowserState = self.server.browser_state
        parsed = urlsplit(self.path)
        if parsed.path in ("/favicon-concept-1.svg", "/favicon-concept-2.svg", "/favicon-concept-3.svg"):
            concept = parsed.path.rsplit("-", 1)[1].removesuffix(".svg")
            if concept == "3":
                source = ROOT / "ghostnode" / "static" / "favicon-concept-3.svg"
            else:
                source = ROOT / "tests" / "browser" / "fixtures" / "favicon-concepts" / f"concept-{concept}.svg"
            body = source.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path in ("/favicon-v2.svg", "/favicon-v3.svg", "/favicon-v4.svg", "/favicon.svg"):
            old_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path d="M16 3.5c-5.8 0-10 4.3-10 10v12l4-3.2 3 3.2 3-3.2 3 3.2 3-3.2 4 3.2v-12c0-5.7-4.2-10-10-10Z" fill="#8bd5a2" stroke="#102319" stroke-width="1.6" stroke-linejoin="round"/><path d="M11.5 13.5h1.2m6.6 0h1.2" stroke="#102319" stroke-width="2.3" stroke-linecap="square"/><path d="M14.5 18h3" stroke="#102319" stroke-width="1.5" stroke-linecap="square"/></svg>'
            if parsed.path in ("/favicon-v4.svg", "/favicon.svg"):
                body = (ROOT / "ghostnode" / "static" / "favicon-v4.svg").read_bytes()
            else:
                svg = old_svg if parsed.path == "/favicon-v2.svg" else old_svg.replace('<path d="M16', '<g transform="translate(0 1.25)"><path d="M16').replace('</svg>', '</g></svg>')
                body = svg.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            cache_control = "no-cache, must-revalidate" if parsed.path == "/favicon.svg" else "public, max-age=31536000, immutable"
            self.send_header("Cache-Control", cache_control)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path in ("/", "/baseline/"):
            if parsed.path == "/baseline/":
                template = subprocess.check_output(
                    ["git", "show", "v0.3.5:ghostnode/templates/dashboard.html"],
                    cwd=ROOT,
                    text=True,
                )
            else:
                template = TEMPLATE.read_text()
            html = template.replace("{{ snapshot | tojson }}", json.dumps(state.snapshot))
            html = html.replace("{{ snapshot.status }}", str(state.snapshot["status"]))
            html = html.replace("{{ app_version }}", __version__)
            if state.regression == "remove-tablist":
                html = html.replace('role="tablist"', 'data-regressed-tablist="true"')
            elif state.regression == "remove-sidebar":
                html = html.replace('sidebar-nav', 'sidebar-nav-removed')
            return self.send_body(200, "text/html; charset=utf-8", html.encode())
        endpoint = "status" if parsed.path == "/api/status" else next((name for name, path in ENDPOINTS.items() if parsed.path == path), None)
        if endpoint is None:
            return self.send_body(404, "application/json", b'{"status":"UNAVAILABLE"}')
        with state.lock:
            state.counts[endpoint] += 1
            state.active[endpoint] += 1
            state.max_active[endpoint] = max(state.max_active[endpoint], state.active[endpoint])
            delay = state.delays.get(endpoint, 0)
            failed = endpoint in state.failures
            partial = endpoint in state.partial
            empty = endpoint in state.empty
        try:
            if delay:
                time.sleep(delay)
            if failed:
                return self.send_body(503, "application/json", b'{"status":"UNAVAILABLE","data":[]}')
            payload = copy.deepcopy(state.snapshot if endpoint == "status" else state.responses[endpoint])
            if partial:
                payload["status"] = "PARTIAL"
            if empty and isinstance(payload.get("data"), list):
                payload["data"] = []
            return self.send_body(200, "application/json", json.dumps(payload).encode())
        finally:
            with state.lock:
                state.active[endpoint] -= 1


@dataclass
class DashboardFixture:
    url: str
    state: BrowserState
    server: LocalDashboardServer


@pytest.fixture
def dashboard_server():
    state = BrowserState(regression=os.environ.get("GNT_QA_INJECT_REGRESSION"))
    server = LocalDashboardServer(("127.0.0.1", 0), DashboardHandler)
    server.browser_state = state
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fixture = DashboardFixture(f"http://127.0.0.1:{server.server_address[1]}", state, server)
    try:
        yield fixture
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture(scope="session")
def chromium_browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(chromium_browser, dashboard_server, request):
    context = chromium_browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    urls = []
    page.on("pageerror", lambda error: errors.append(f"page: {error}"))

    def record_console_error(message):
        if message.type != "error":
            return
        location = message.location.get("url", "")
        expected_api_failure = (
            "503 (Service Unavailable)" in message.text
            and location.startswith(dashboard_server.url)
            and any(urlsplit(location).path == ENDPOINTS[name] for name in dashboard_server.state.failures)
        )
        if not expected_api_failure:
            errors.append(f"console: {message.text}")

    page.on("console", record_console_error)
    page.on("request", lambda request: urls.append(request.url))
    page.browser_errors = errors
    page.browser_urls = urls
    page.goto(dashboard_server.url, wait_until="domcontentloaded", timeout=5000)
    yield page
    report = getattr(request.node, "rep_call", None)
    ARTIFACTS.mkdir(exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid)
    if any(not url.startswith(dashboard_server.url) for url in urls):
        errors.append("Browser test attempted a request outside the synthetic local dashboard server.")
    if report and report.failed or errors:
        page.screenshot(path=str(ARTIFACTS / f"{name}.png"), full_page=True, timeout=5000)
        context.tracing.stop(path=str(ARTIFACTS / f"{name}.zip"))
    else:
        context.tracing.stop()
    if errors and not (report and report.failed):
        pytest.fail("Browser reported JavaScript errors: " + "; ".join(errors))
    context.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    setattr(item, f"rep_{call.when}", outcome.get_result())
