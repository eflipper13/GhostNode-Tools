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
    assert "Staking" in page.text
    assert "History" in page.text
    assert "System" in page.text
    assert "Dashboard" in page.text or "GhostNode" in page.text
    assert f'<link rel="icon" type="image/svg+xml" href="/favicon-concept-3.svg">' in page.text
    assert f'v{__version__}' in page.text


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
    assert 'fill="#7C3AED"' in signal.text
    assert 'fill="#F1EEFA"' in signal.text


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
    assert "Last successful status" in response.text


def test_template_has_safe_nested_rendering_and_units():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "[object Object]" not in template
    assert "groupedNumber" in template
    assert "N/A" in template
    assert "Disk" in template or "Memory" in template
    assert "History" in template
    assert "not guaranteed" in template


def test_atomic_money_formatter_preserves_exact_small_values():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    start = template.index("const atomicGhost =")
    end = template.index("};\n    const expected =", start)
    formatter = template[start:end]
    assert "Number(value)" not in formatter
    assert "padStart(9" in formatter
    assert "slice(-8)" in formatter
    assert "slice(0, 4)" not in formatter
    assert "fraction" in formatter


def test_unused_dashboard_formatters_are_removed():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    for pattern in (
        r"\bconst\s+label\s*=\s*value\s*=>",
        r"\bfunction\s+display\s*\(",
        r"\bconst\s+ghost\s*=",
    ):
        assert re.search(pattern, script) is None


def test_dashboard_has_navigation_and_keyboard_accessibility():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    markup, script = template.split("<script>", 1)
    # Check for navigation items (sidebar + bottom nav)
    nav_items = re.findall(r'data-tab="([a-z]+)"', markup)
    assert "overview" in nav_items
    assert "staking" in nav_items
    assert "history" in nav_items
    assert "system" in nav_items
    # Check panels exist
    assert 'id="panel-overview"' in markup
    assert 'id="panel-staking"' in markup
    assert 'id="panel-history"' in markup
    assert 'id="panel-system"' in markup
    # Check tab switching logic
    assert "switchTab" in script
    assert "nav-item" in script


def test_dashboard_renders_each_intelligence_endpoint():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    endpoint_paths = {
        "overview": "/api/intelligence/overview",
        "performance": "/api/intelligence/performance",
        "rewards": "/api/intelligence/rewards",
        "blocks": "/api/intelligence/blocks",
        "collector": "/api/intelligence/collector",
        "history": "/api/intelligence/history",
    }
    assert "Promise.allSettled" in script
    assert "fetchEndpoint" in script
    for name, path in endpoint_paths.items():
        assert path in script


def test_dashboard_states_are_explicit():
    script = (web.BASE_DIR / "templates" / "dashboard.html").read_text().split("<script>", 1)[1]
    for phase in ("LOADING", "OK", "UNAVAILABLE", "STALE"):
        assert phase in script


def test_dashboard_refresh_is_bounded():
    script = (web.BASE_DIR / "templates" / "dashboard.html").read_text().split("<script>", 1)[1]
    assert "const requestTimeoutMs = 8000" in script
    assert "new AbortController()" in script
    assert "controller.abort()" in script
    assert "setInterval(refreshData,30000)" in script
    assert "document.addEventListener('visibilitychange'" in script
    assert "clearInterval(refreshTimer)" in script


def test_dashboard_keeps_atomic_format_and_financial_labels():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    assert "const atomicGhost =" in template
    formatter = template[template.index("const atomicGhost ="):template.index("const expected =")]
    assert "Number(value)" not in formatter
    assert "padStart(9" in formatter
    assert "atomicGhostHtml" in template
    assert "reward-time-progress" in template
    assert "Statistical chance a reward was due" in template


def test_dashboard_keeps_existing_read_only_data_endpoints():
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


def test_dashboard_colors_meets_aa_contrast():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    purple_text = _css_variable(template, "--purple-text")
    for background_name in ("--raised", "--panel"):
        ratio = _wcag_contrast(purple_text, _css_variable(template, background_name))
        assert ratio >= 4.6, f"{background_name} contrast {ratio:.2f}:1 is below the 4.6:1 target"
    assert _wcag_contrast(_css_variable(template, "--muted"), _css_variable(template, "--raised")) >= 4.5
    assert _wcag_contrast(_css_variable(template, "--text"), _css_variable(template, "--panel")) >= 4.5


def test_dashboard_numbers_use_narrow_no_break_grouping():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    formatter = template[template.index("const atomicGhost ="):template.index("const localDate =")]
    assert r"'\u202F'" in formatter
    assert "groupedNumber" in script


def test_dashboard_responsive_design():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "@media(max-width:1023px)" in template
    assert "@media(max-width:640px)" in template
    assert ".sidebar" in template
    assert ".bottom-nav" in template


def test_dashboard_background_refresh_is_silent_and_paused_when_hidden():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    assert "document.addEventListener('visibilitychange'" in script
    assert "clearInterval(refreshTimer)" in script
    assert "if (document.hidden) return;" in script
    assert "function refreshData()" in script


def test_dashboard_endpoint_failure_keeps_last_successful_response():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    script = template.split("<script>", 1)[1]
    assert "previous.data ? {phase: 'STALE', data: previous.data" in script
    assert "{phase: 'UNAVAILABLE', data: null" in script
    assert "'Stale data'" in script


def test_dashboard_metric_value_guards_single_line():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "--font-value:clamp(1.5rem,4cqw,2rem)" in template
    metric_value_rule = re.search(r"\.metric-value\{([^}]*)\}", template)
    assert metric_value_rule is not None
    assert "overflow-wrap:anywhere" not in metric_value_rule.group(1)
    assert ".metric-card{" in template
    assert ".unit{font-size:max(12px,.6em)" in template
    assert 'class="unit" style=' not in template


def test_dashboard_no_text_below_12px():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    for token in ("font-size:.65rem", "font-size:.7rem", "font:600 .7rem", "font:700 .7rem", "font: .7rem"):
        assert token not in template, token


def test_dashboard_panels_are_labelled_regions_with_keyboard_focus():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert ":focus-visible" in template
    assert "outline:2px solid var(--purple)" in template
    assert template.count('role="region"') == 4
    for label in ("Overview", "Staking", "History", "System"):
        assert f'aria-label="{label}"' in template


def test_dashboard_has_no_infinite_or_replayed_animations():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "transition:all" not in template
    assert "@keyframes" not in template
    assert "animation:fadeIn" not in template
    assert "infinite" not in template


def test_dashboard_tables_escape_interpolated_fields():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "const escHtml =" in template
    for token in (
        "escHtml(humanLabel(r.status)",
        "escHtml(humanLabel(r.data_completeness)",
        "humanLabel(r.source_rpc)",
        "escHtml(b.height)",
        "escHtml(b.block_time_display",
        "escHtml(b.hash",
        "escHtml(humanLabel(b.active_label",
        "escHtml(b.tx_count_display",
    ):
        assert token in template, token


def test_dashboard_collector_status_reads_nested_payload():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "collectorData.last_run" in template
    assert "collectorData.sqlite_integrity" in template
    assert "endpointStates.collector.data?.last_run" not in template
    assert "endpointStates.collector.data?.sqlite_integrity" not in template
    assert "'Attention needed'" in template
    assert ".status-badge.warn" in template


def test_dashboard_reward_progress_and_system_details_are_truthful():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    # Reward progress: Poisson CDF of elapsed time, truthful elapsed label.
    assert "Math.exp(-elapsedSeconds / expectedSeconds)" in template
    assert "`Last reward ${expected(elapsedSeconds)} ago" in template
    assert "`Since last reward · ${expected(expectedTime)} expected`" not in template
    # Sync progress rounds to 100% when essentially complete.
    assert "99.995" in template
    # Ghost Core version lives under status.data.network.
    assert "d.status?.data?.network?.version" in template
    # No decorative green bullets on labels/subtexts/badges; the single
    # API connection dot remains.
    for token in ("status-label::before", "metric-sub::before", "status-badge::before", "hero-note::before"):
        assert token not in template, token
    assert "api-status-dot" in template


def test_dashboard_nav_icons_and_panel_borders_are_visible():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert ".nav-item svg{width:20px;height:20px;flex:none;opacity:.7;fill:currentColor}" in template
    assert ".bottom-nav-item svg{width:20px;height:20px;fill:currentColor}" in template
    assert "--border-soft:rgba(160,144,193,.38)" in template
    assert "--border-raised:rgba(160,144,193,.55)" in template
    assert "rgba(181,154,255,.1)" not in template


def test_dashboard_overview_fits_one_screen():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert "height:100dvh" in template
    assert "@media(min-width:1024px) and (max-height:1100px)" in template
    assert "#panel-overview .status-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in template
    assert ".main-header{display:flex;flex:none" in template
    assert ".content{padding:6px 16px 24px}" in template
    assert "#panel-overview .panels-grid{gap:6px}" in template


def test_dashboard_staking_weight_and_confirmed_cards_have_no_captions():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    assert 'id="staking-weight-sub"' not in template
    assert 'id="confirmed-income-sub"' not in template
    assert "Across 1 stake" not in template
    assert "GHOST total" not in template
    assert template.count('class="panel-title"') == 10


def test_dashboard_mobile_layout_collapses_sidebar_grid_column():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    media = template.split("@media(max-width:1023px)", 1)[1].split("@media", 1)[0]
    assert ".app-layout{grid-template-columns:minmax(0,1fr)}" in media
    assert 'id="api-status-mobile"' in template
    assert "min-height:44px" in template
    assert "env(safe-area-inset-bottom" in template
    assert ".bottom-nav-item svg{width:20px;height:20px;fill:currentColor}" in template
    assert "padding-bottom:calc(60px + env(safe-area-inset-bottom,0px))" in template


def test_dashboard_ghost_mark_icons_full_hash_and_source_labels():
    template = (web.BASE_DIR / "templates" / "dashboard.html").read_text()
    # Sidebar logo is a ghost (eyes + smile), not the old hexagon.
    assert 'M12 2L2 7v10l10 5 10-5V7L12 2z' not in template
    assert 'cx="9.4" cy="11"' in template
    # Staking = stacked coins, System = CPU, in sidebar and bottom nav.
    assert template.count('<ellipse cx="12" cy="4.8"') == 2
    assert template.count('<rect x="6.5" y="6.5" width="11" height="11"') == 2
    # Full block hash with copy button, never truncated.
    assert ".slice(0, 16)" not in template
    assert 'class="block-hash"' in template
    assert "data-copy-hash" in template
    assert "navigator.clipboard.writeText" in template
    # Recovered-history source gets a human label.
    assert "'history_recovery:getblock+listtransactions+attribution':'Recovered history'" in template
    # Fraction digits stay readable: tabular numerals, larger fraction.
    assert "font-variant-numeric:tabular-nums" in template
    assert ".ghost-amount .frac{font-size:.88em" in template
    assert '.nav-item svg[fill="none"]' in template
