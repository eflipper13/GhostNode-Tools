import re

import httpx
import pytest

pytest.importorskip("fastapi")

from ghostnode.config import Config
from ghostnode.models.results import Result, Status
from ghostnode import __version__, web


@pytest.fixture
def anyio_backend():
    return "asyncio"


def snapshot_result(status=Status.OK, data=None):
    return Result(status, data or {"value": "safe"})


@pytest.mark.anyio
async def test_api_and_html_rendering(monkeypatch):
    monkeypatch.setattr(web, "collect_rpc", lambda config: snapshot_result(data={"network": {"version": "0.23.1.0"}}))
    monkeypatch.setattr(web, "collect_network", lambda config: snapshot_result(data={"connections": {"total": 11}, "peers": []}))
    monkeypatch.setattr(web, "collect_service", lambda config: snapshot_result(data={"active_state": "active"}))
    monkeypatch.setattr(web, "collect_system", lambda: snapshot_result(data={"hostname": "safe-host"}))
    monkeypatch.setattr(web, "collect_wallet", lambda config: snapshot_result(data={"wallet_name": "ghostmain", "balance": 12.5}))
    monkeypatch.setattr(web, "collect_staking", lambda config, loaded: snapshot_result(data={"staking": False, "network_weight": 10}))
    transport = httpx.ASGITransport(app=web.create_app(Config()))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        api = await client.get("/api/status")
        page = await client.get("/")
    assert api.status_code == 200
    assert api.json()["data"]["status"]["data"]["network"]["version"] == "0.23.1.0"
    assert api.json()["data"]["wallet"]["data"]["wallet_name"] == "ghostmain"
    assert "staking" in api.json()["data"]
    assert page.status_code == 200
    assert "safe-host" in page.text
    assert "setInterval(refreshData,30000)" in page.text
    assert "API connected" in page.text
    assert "Wallet" in page.text
    assert "Peer Details" in page.text
    assert "Staking Intelligence" in page.text
    assert "Alerts" in page.text
    assert "Dashboard" in page.text
    assert "Setup and readiness" in page.text
    assert f'<link rel="icon" type="image/svg+xml" href="/favicon-concept-3.svg">' in page.text
    assert f'aria-label="Application version">v{__version__}</span>' in page.text


@pytest.mark.anyio
async def test_versioned_favicon_is_cacheable_and_legacy_path_revalidates():
    transport = httpx.ASGITransport(app=web.create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/favicon-v4.svg")
        version_three = await client.get("/favicon-v3.svg")
        version_two = await client.get("/favicon-v2.svg")
        legacy = await client.get("/favicon.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert version_three.status_code == version_two.status_code == 200
    assert version_three.headers["cache-control"] == version_two.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.text != version_three.text
    assert response.content == (web.BASE_DIR / "static" / "favicon-v4.svg").read_bytes()
    assert 'fill="#76E6A3"' in response.text
    assert 'viewBox="0 0 32 32"' in response.text
    assert legacy.status_code == 200
    assert legacy.headers["cache-control"] == "no-cache, must-revalidate"
    assert 'viewBox="0 0 32 32"' in response.text
    assert legacy.text == response.text
    assert len(response.content) < 600


@pytest.mark.anyio
async def test_only_selected_signal_favicon_is_served_by_the_application():
    transport = httpx.ASGITransport(app=web.create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        silhouette = await client.get("/favicon-concept-1.svg")
        pixel = await client.get("/favicon-concept-2.svg")
        signal = await client.get("/favicon-concept-3.svg")
    assert silhouette.status_code == pixel.status_code == 404
    assert signal.status_code == 200
    assert signal.headers["content-type"].startswith("image/svg+xml")
    assert signal.headers["cache-control"] == "no-cache, must-revalidate"
    assert signal.content == (web.BASE_DIR / "static" / "favicon-concept-3.svg").read_bytes()
    assert 'stroke="#B59AFF"' in signal.text
    assert 'fill="#B6FF00"' in signal.text


@pytest.mark.anyio
async def test_api_error_snapshot_and_no_peer_identifiers(monkeypatch):
    monkeypatch.setattr(web, "collect_rpc", lambda config: snapshot_result(Status.ERROR, {"error": "safe"}))
    monkeypatch.setattr(web, "collect_network", lambda config: snapshot_result(data={"peers": [{"subversion": "/GhostCore:0.23.1.0/"}]}))
    monkeypatch.setattr(web, "collect_service", lambda config: snapshot_result(Status.UNKNOWN))
    monkeypatch.setattr(web, "collect_system", lambda: snapshot_result())
    transport = httpx.ASGITransport(app=web.create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/status")
    assert response.json()["status"] == "ERROR"
    assert "203.0.113" not in response.text
    assert "peer-id" not in response.text


@pytest.mark.anyio
async def test_missing_values_render_as_na(monkeypatch):
    missing = snapshot_result(data={"cpu": {"usage_percent": None}, "disk": {"free": None}})
    monkeypatch.setattr(web, "collect_rpc", lambda config: missing)
    monkeypatch.setattr(web, "collect_network", lambda config: missing)
    monkeypatch.setattr(web, "collect_service", lambda config: missing)
    monkeypatch.setattr(web, "collect_system", lambda: missing)
    monkeypatch.setattr(web, "collect_wallet", lambda config: missing)
    monkeypatch.setattr(web, "collect_staking", lambda config, loaded: missing)
    transport = httpx.ASGITransport(app=web.create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert "N/A" in response.text
    assert "Updated" in response.text


def test_template_has_safe_nested_rendering_and_units():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "[object Object]" not in template
    assert "toFixed" in template
    assert "N/A" in template
    assert "Disk used / total" in template
    assert "History" in template
    assert "not guaranteed" in template


def test_atomic_money_formatter_preserves_exact_small_values():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    start = template.index("const atomicGhost =")
    end = template.index("const localDate =", start)
    formatter = template[start:end]
    assert "Number(value)" not in formatter
    assert "padStart(9,'0')" in formatter
    assert "replace(/0+$/,'')" in formatter
    assert "fraction?','+fraction:''" in formatter


def test_unused_dashboard_formatters_are_removed_and_live_pending_balance_remains():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    for pattern in (
        r"\bconst\s+label\s*=\s*value\s*=>",
        r"\bfunction\s+display\s*\(",
        r"\bconst\s+ghost\s*=",
        r"(?<![\w$.])label\s*\(",
        r"(?<![\w$.])display\s*\(",
        r"(?<![\w$.])ghost\s*\(",
    ):
        assert re.search(pattern, script) is None

    overview = script[script.index("function renderUserOverview("):script.index("function rows(")]
    assert re.search(r"\b(?:const|let|var)\s+mine\b", overview) is None
    render = script[script.index("function render(snapshot)"):script.index("function intelligenceSection(")]
    assert "const mine=wallet.balances?.mine||{}" in render
    assert "['Unconfirmed',text(mine.untrusted_pending)]" in render


def test_dashboard_has_four_accessible_tabs_and_keyboard_navigation():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    markup, script = template.split("<script>", 1)
    tabs = re.findall(r'<button id="tab-([a-z]+)"[^>]*role="tab"[^>]*>([^<]+)</button>', markup)
    assert tabs == [
        ("overview", "Overview"),
        ("staking", "Staking"),
        ("history", "History"),
        ("system", "System"),
    ]
    assert 'role="tablist" aria-label="Dashboard views" aria-orientation="horizontal"' in markup
    assert 'id="tab-overview"' in markup and 'aria-selected="true" tabindex="0"' in markup
    for tab in ("overview", "staking", "history", "system"):
        selected = 'aria-selected="true" tabindex="0"' if tab == "overview" else 'aria-selected="false" tabindex="-1"'
        assert f'id="tab-{tab}"' in markup
        assert selected in markup[markup.index(f'id="tab-{tab}"'):markup.index(f'id="tab-{tab}"') + 180]
        assert f'id="panel-{tab}"' in markup
        assert f'role="tabpanel" aria-labelledby="tab-{tab}"' in markup
    assert "event.key === 'ArrowRight'" in script
    assert "event.key === 'ArrowLeft'" in script
    assert "event.key === 'Home'" in script
    assert "event.key === 'End'" in script
    assert "candidate.setAttribute('aria-selected', String(selected))" in script
    assert "panel.hidden = !selected" in script
    assert "activateTab(tabs[nextIndex], true)" in script


def test_dashboard_keeps_critical_alerts_outside_tabs_and_preserves_mobile_scroll():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    markup, script = template.split("<script>", 1)
    assert markup.index('id="global-alerts"') < markup.index('<div class="tab-panels">')
    assert 'role="region" aria-label="Dashboard alerts" aria-live="polite"' in markup
    assert "snapshot.alerts" in script
    assert "function endpointWarnings()" in script
    assert "Some reward records are incomplete or unverified" in script
    assert ".tab-panel{width:100%;min-height:0;overflow-y:auto" in template
    assert "@media(max-width:700px)" in template
    assert "body{overflow-y:auto}main" in template
    assert ".table-wrap{overflow-x:auto;max-width:100%}" in template
    assert ".intelligence-table{margin-top:8px}" in template
    assert "max-height:340px" not in template
    assert '<nav aria-label="Dashboard sections">' not in markup


def test_dashboard_renders_each_intelligence_endpoint_independently():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    endpoint_paths = {
        "overview": "/api/intelligence/overview",
        "performance": "/api/intelligence/performance?period=",
        "rewards": "/api/intelligence/rewards?limit=20",
        "blocks": "/api/intelligence/blocks?active=true&limit=20",
        "collector": "/api/intelligence/collector",
        "history": "/api/intelligence/history",
    }
    assert "Promise.allSettled([statusRequest,...endpointRequests])" in script
    assert "function setEndpointResult(name,result)" in script
    assert "const endpointRequests=Object.keys(endpointPaths).map(async name=>" in script
    assert "setEndpointResult(name,{status:'fulfilled',value:await fetchJson(endpointPaths[name]())})" in script
    for name, path in endpoint_paths.items():
        assert f"{name}:" in script
        assert path in script
        assert f"endpointStates.{name}" in script
    for panel in (
        "chain-baseline", "staking-reward-summary", "chain-monitoring-state",
        "collector-health", "history-indexing", "performance-history",
        "reward-history", "chain-history",
    ):
        assert f"'{panel}'" in script


@pytest.mark.parametrize("endpoint", ("overview", "performance", "rewards", "blocks", "collector", "history"))
def test_each_intelligence_failure_keeps_its_last_successful_response(endpoint):
    script = (web.BASE_DIR / "templates" / "dashboard.html").read_text().split("<script>", 1)[1]
    assert f"endpointStates.{endpoint}" in script
    assert "if (result.status==='fulfilled')" in script
    assert "endpointStates[name]=previous.data?{phase:'STALE',data:previous.data,successfulAt:previous.successfulAt" in script
    assert "Refresh failed. Showing the last successful response" in script
    assert "const endpointRequests=Object.keys(endpointPaths).map(async name=>" in script
    assert "renderIntelligence();\n    });\n    await Promise.allSettled([statusRequest,...endpointRequests])" in script


def test_dashboard_states_are_explicit_and_stale_values_are_marked():
    script = (web.BASE_DIR / "templates" / "dashboard.html").read_text().split("<script>", 1)[1]
    for phase in ("LOADING", "EMPTY", "STALE", "UNAVAILABLE", "PARTIAL"):
        assert phase in script
    assert "Showing the last successful response from ${localDate(state.successfulAt)}" in script
    assert "Refresh failed. Showing the last successful response" in script
    assert "No records are available for this view yet." in script
    assert "endpointStates[name]=previous.data?{phase:'STALE'" in script
    assert "The latest status request failed. Displayed values are from" in script
    assert "if (!status || ['ERROR','UNKNOWN','UNAVAILABLE'].includes(status)) return 'UNAVAILABLE'" in script
    assert "status==='NOT STARTED'" in script
    assert script.index("if (status==='NOT STARTED') return 'EMPTY'") < script.index("if (name==='performance' && (!payload.series")


def test_dashboard_refresh_is_bounded_and_period_filter_refreshes_only_performance():
    script = (web.BASE_DIR / "templates" / "dashboard.html").read_text().split("<script>", 1)[1]
    assert "const requestTimeoutMs = 8000" in script
    assert "new AbortController()" in script
    assert "controller.abort()" in script
    assert "if (refreshPromise) return refreshPromise" in script
    assert "Promise.allSettled([statusRequest,...endpointRequests])" in script
    assert "setInterval(refreshData,30000)" in script
    assert "refreshSelectedPerformance()" in script
    assert "button.addEventListener('click',()=>{selectedPeriod=period;buildTimeFilters();refreshSelectedPerformance();})" in script
    assert "await loadIntelligence()" not in script
    assert "if (performanceRefreshPromise) await performanceRefreshPromise" in script
    assert "if (refreshPromise) { await refreshPromise; return refreshSelectedPerformance(); }" in script
    assert "tab.addEventListener('click', () => activateTab(tab))" in script
    assert "fetch(" not in script[script.index("function activateTab"):script.index("function renderGlobalAlerts")]
    assert "const statusRequest=(async()=>" in script
    assert "const endpointRequests=Object.keys(endpointPaths).map(async name=>" in script
    endpoint_block = re.search(r"const endpointPaths = \{(.*?)\n  \};", script, re.S)
    assert endpoint_block is not None
    assert len(re.findall(r"^\s+[a-z]+: \(\) =>", endpoint_block.group(1), re.M)) == 6


def test_dashboard_keeps_partial_rewards_alerts_atomic_format_and_primary_locations():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    assert "UNVERIFIED" in script and "data_completeness!=='COMPLETE'" in script
    assert "Only MATURED + COMPLETE is confirmed income" in script
    assert "localDate(r.event_time)" in script and "localDate(r.created_at)" in script
    assert "const atomicGhost =" in template
    formatter = template[template.index("const atomicGhost ="):template.index("const localDate =")]
    assert "Number(value)" not in formatter and "padStart(9,'0')" in formatter
    assert "metric('Staking',stakeLabel" in script
    assert "metric('Expected reward time',expectedValue" in script
    assert "metric('Active staking weight',weightValue" in script
    assert "metric('Confirmed income',rewardValue" in script
    assert "healthItem('Ghost Core'" in script and "healthItem('Sync'" in script
    assert "healthItem('Collector'" in script and "healthItem('Database'" in script
    assert "Total wallet balance" in script and "Active staking weight" in script
    assert "Wallet and setup diagnostics" in script
    assert "Staking probabilities" in script


def test_dashboard_keeps_existing_read_only_data_endpoints_and_financial_labels():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    for endpoint in (
        "/api/status",
        "/api/intelligence/overview",
        "/api/intelligence/performance",
        "/api/intelligence/rewards",
        "/api/intelligence/blocks",
        "/api/intelligence/collector",
        "/api/intelligence/history",
    ):
        assert endpoint in template
    for label in ("Lifecycle", "Completeness", "Wallet reward", "Block reward", "Treasury", "GVR"):
        assert label in template
    assert "const atomicGhost =" in template
    assert "Number(value)" not in template[template.index("const atomicGhost ="):template.index("const localDate =")]


def _css_variable(template, name):
    match = re.search(rf"{re.escape(name)}:(#[0-9A-Fa-f]{{6}})", template)
    assert match is not None, name
    return match.group(1)


def _wcag_contrast(foreground, background):
    def luminance(hex_color):
        channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_dashboard_small_purple_text_meets_aa_contrast_on_panel_and_raised():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    purple_text = _css_variable(template, "--purple-text")
    for background_name in ("--raised", "--panel"):
        ratio = _wcag_contrast(purple_text, _css_variable(template, background_name))
        assert ratio >= 4.6, f"{background_name} contrast {ratio:.2f}:1 is below the 4.6:1 target"
    assert _wcag_contrast(_css_variable(template, "--muted"), _css_variable(template, "--raised")) >= 4.5
    assert _wcag_contrast(_css_variable(template, "--text"), _css_variable(template, "--panel")) >= 4.5
    assert ".advanced summary{padding:10px 0 10px 22px;cursor:pointer;color:var(--purple-text)" in template
    assert "summary{cursor:pointer;color:var(--purple-text);font-weight:650;list-style:none" in template


def test_dashboard_numbers_use_narrow_no_break_grouping_everywhere():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    formatter = template[template.index("const atomicGhost ="):template.index("const localDate =")]
    assert r"'\u202F'" in formatter
    assert "groupedNumber(chain.blocks)" in script
    assert "groupedNumber(chain.headers)" in script
    assert "groupedNumber(stake.difficulty,4)" in script
    assert ".toLocaleString()" not in script
    assert "toLocaleString('pl-PL',{useGrouping:true" in script


def test_dashboard_metric_value_never_breaks_inside_a_number():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    metric_rule = re.search(r"\.metric-value\{([^}]*)\}", template)
    assert metric_rule is not None
    assert "overflow-wrap:anywhere" not in metric_rule.group(1)
    assert "overflow-wrap:normal" in metric_rule.group(1)
    assert "container-type:inline-size" in template
    assert "--font-value:clamp(1rem,6.4cqw,1.75rem)" in template
    assert ".metric-unit{font-size:max(12px,.62em)}" in template
    assert ".metric-caption" not in template
    assert ".health-label{font-size:.75rem" in template
    assert ".66rem" not in template


def test_dashboard_charts_fill_their_width_and_label_the_series():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    chart = template[template.index("function chart("):template.index("function intelligenceTable(")]
    assert "setAttribute('preserveAspectRatio','none')" in chart
    assert "setAttribute('vector-effect','non-scaling-stroke')" in chart
    assert "setAttribute('role','img')" in chart
    assert "minimum ${minText}, maximum ${maxText}, current ${currentText}" in chart
    assert "className='chart-stats'" in chart
    assert "N/A — no data" in chart
    assert "'polygon'" in chart
    assert "'line'" in chart
    assert "chart-grid-line" in template


def test_dashboard_section_badges_suppress_purely_informational_ok_and_complete():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    for function_name in ("function section(", "function intelligenceSection("):
        start = script.index(function_name)
        snippet = script[start:start + 600]
        assert "['OK','COMPLETE'].includes(String(status||'').toUpperCase())" in snippet
    # The global header status badge stays rendered from the snapshot.
    assert 'id="dashboard-status" class="badge' in template
    mobile = template[template.index("@media(max-width:520px)"):]
    assert ".tab{font-size:.75rem;min-height:44px;padding:6px 1px}" in mobile
    assert "#time-filters button{min-height:44px}" in mobile


def test_dashboard_wide_screens_cap_the_content_container_at_1600px():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "@media(min-width:1680px){:root{--font-section:1.25rem;--font-value:clamp(1rem,7.5cqw,2rem)}main{width:min(1600px,calc(100% - 40px))}" in template
    assert "main{width:min(1480px,calc(100% - 40px))" in template


def test_dashboard_desktop_tabs_are_40px_and_no_text_below_12px():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert ".tab{min-width:94px;min-height:40px;" in template
    for token in (".62rem", ".66rem", ".68rem", ".72rem", ".74rem"):
        assert token not in template
    assert "font-size:.7rem" not in template
    assert "font:600 .7rem" not in template
    assert "font:700 .7rem" not in template
    assert "font: .7rem" not in template


def test_dashboard_overview_proportions_layout_rules():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    base_rule = template[template.index(".overview-metrics{display:grid"):template.index(".metric{")]
    assert "flex:1" not in base_rule
    assert "grid-auto-rows" not in base_rule
    assert '@media(min-width:1200px){.overview-primary{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(300px,1fr);grid-template-areas:"heading heading" "metrics status" "metrics node"' in template
    assert ".overview-metrics{grid-area:metrics;grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:minmax(148px,1fr)}" in template
    assert "@media(max-width:1199px){.overview-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}}" in template
    assert 'id="node-summary" class="node-summary"' in template
    assert "nodeItem('Block height',groupedNumber(chain.blocks))" in template
    assert "@media(min-width:1680px){:root{--font-section:1.25rem;--font-value:clamp(1rem,7.5cqw,2rem)}" in template
    assert ".metric{min-height:200px;padding:22px 24px}" in template
    assert ".health-strip{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:6px;gap:6px}" in template
    assert ".health-item{flex-wrap:wrap;padding:4px 10px}" in template
    assert ".node-summary{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:6px;gap:6px}" in template
    assert ".node-item{flex-wrap:wrap;padding:4px 10px}" in template


def test_dashboard_background_refresh_is_silent_and_paused_when_hidden():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    assert "if (document.hidden) return;" in script
    assert "const silentRefresh=hasCompletedRefresh;" in script
    assert "if (!old.data) { endpointStates[name]={...old,phase:'LOADING'}; renderIntelligence(); }" in script
    assert "document.addEventListener('visibilitychange'" in script
    assert "clearInterval(refreshTimer)" in script
