"""Browser tests for GhostNode Tools v0.4.0 dashboard redesign."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

if os.environ.get("GNT_QA_SKIP_BROWSER") == "1":
    pytest.skip("Browser tests are disabled in this environment by explicit request.", allow_module_level=True)

pytest.importorskip("playwright", reason="Install the isolated QA dependencies from requirements-browser.txt")

from playwright.sync_api import expect
from ghostnode import __version__


VISUAL_ARTIFACTS = Path("test-results") / "visual-evidence-v4"


def wait_for_dashboard(page):
    """Wait for dashboard to load with API connected status."""
    expect(page.locator("#api-status-text")).to_have_text("API connected", timeout=7000)


def test_sidebar_navigation_visible_on_desktop(page, dashboard_server):
    """Test sidebar navigation is visible and has 4 nav items on desktop."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    sidebar = page.locator(".sidebar")
    expect(sidebar).to_be_visible()

    nav_items = page.locator(".sidebar-nav .nav-item")
    expect(nav_items).to_have_count(4)

    # Overview active by default
    active = page.locator(".sidebar-nav .nav-item.active")
    expect(active.first).to_contain_text("Overview")
    expect(active.first).to_have_attribute("aria-current", "page")

    # Switching panels moves aria-current to the new active item.
    page.locator(".sidebar-nav .nav-item[data-tab='staking']").click()
    expect(page.locator("#panel-staking")).to_be_visible()
    expect(page.locator(".sidebar-nav .nav-item[data-tab='staking']")).to_have_attribute("aria-current", "page")
    expect(page.locator(".sidebar-nav .nav-item[data-tab='overview']")).not_to_have_attribute("aria-current", "page")


def test_bottom_navigation_visible_on_mobile(page, dashboard_server):
    """Test bottom navigation appears and sidebar hides on mobile."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})

    sidebar = page.locator(".sidebar")
    expect(sidebar).not_to_be_visible()

    bottom_nav = page.locator(".bottom-nav")
    expect(bottom_nav).to_be_visible()

    nav_items = page.locator(".bottom-nav-item")
    expect(nav_items).to_have_count(4)


def test_overview_panel_renders_hero_and_metrics(page, dashboard_server):
    """Test Overview panel displays hero section and 4 metric cards."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    overview = page.locator("#panel-overview")
    expect(overview).to_be_visible()

    expect(overview.locator(".hero-panel")).to_be_visible()
    expect(overview.locator("#staking-status")).to_be_visible()
    expect(overview.locator("#expected-time")).to_be_visible()
    expect(overview.locator(".progress-bar")).to_have_count(2)

    metric_cards = overview.locator(".metric-card")
    expect(metric_cards).to_have_count(4)


def test_overview_renders_synthetic_data_correctly(page, dashboard_server):
    """Test Overview shows correct values from synthetic fixture data."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    overview = page.locator("#panel-overview")

    # Synthetic fixture: staking.staking = True → "Active"
    expect(overview.locator("#staking-status")).to_contain_text("Active")

    # Synthetic fixture: blocks = 1200 (formatted with narrow no-break spaces)
    expect(overview.locator("#block-height")).to_contain_text("1")
    expect(overview.locator("#block-height")).to_contain_text("200")

    # Synthetic fixture: connections.total = 8
    expect(overview.locator("#peers")).to_contain_text("8")

    # Synthetic fixture: cpu.usage_percent = 12.5, pl-PL format
    expect(overview.locator("#cpu-value")).to_have_text("12,5%")

    # Synthetic fixture: uptime.seconds = 3600 → 0d 1h 0m
    expect(overview.locator("#uptime-value")).to_contain_text("0d")
    expect(overview.locator("#uptime-value")).to_contain_text("1h")


def test_system_status_table_renders(page, dashboard_server):
    """Test System Status table displays all 6 rows."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    expect(page.locator("#system-status-badge")).to_be_visible()
    expect(page.locator("#ghost-core-status")).to_have_text("Running")
    expect(page.locator("#sync-status")).to_have_text("Synced")
    expect(page.locator("#collector-status")).to_be_visible()
    expect(page.locator("#database-status")).to_be_visible()
    expect(page.locator("#cpu-progress")).to_be_visible()


def test_staking_panel_renders_sections(page, dashboard_server):
    """Test Staking panel shows configuration, probabilities, and reward summary."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    # Click Staking (sidebar on desktop)
    page.locator("[data-tab='staking']").first.click()
    expect(page.locator("#panel-staking")).to_be_visible()

    expect(page.locator("#staking-config-status")).to_be_visible()
    expect(page.locator("#staking-enabled")).to_be_visible()
    expect(page.locator("#wallet-share")).to_be_visible()
    expect(page.locator("#prob-24h")).to_be_visible()
    expect(page.locator("#reward-confirmed")).to_be_visible()
    expect(page.locator("#reward-pending")).to_be_visible()


def test_history_panel_renders_sections(page, dashboard_server):
    """Test History panel shows performance metrics and reward history table."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    page.locator("[data-tab='history']").first.click()
    expect(page.locator("#panel-history")).to_be_visible()

    expect(page.locator("#performance-status")).to_be_hidden()  # OK badges hidden
    expect(page.locator("#snapshots-count")).to_be_visible()
    expect(page.locator("#reward-history-status")).to_be_hidden()
    expect(page.locator("#reward-history-body")).to_be_visible()


def test_system_panel_renders_sections(page, dashboard_server):
    """Test System panel shows blockchain, network, host, and service sections."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    page.locator("[data-tab='system']").first.click()
    expect(page.locator("#panel-system")).to_be_visible()

    expect(page.locator("#chain-name")).to_be_visible()
    expect(page.locator("#chain-height")).to_be_visible()
    expect(page.locator("#total-peers")).to_be_visible()
    expect(page.locator("#hostname")).to_be_visible()
    expect(page.locator("#host-cpu")).to_be_visible()
    expect(page.locator("#memory-usage")).to_be_visible()
    expect(page.locator("#service-name")).to_be_visible()


def test_refresh_button_works(page, dashboard_server):
    """Test Refresh button is visible, clickable and triggers a refresh cycle."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    refresh_btn = page.locator("#refresh-btn")
    expect(refresh_btn).to_be_visible()
    expect(refresh_btn).not_to_be_disabled()
    expect(refresh_btn).to_contain_text("Refresh")

    # Click triggers refresh cycle; synthetic server responds fast so disabled
    # state is brief — just verify the click does not cause errors.
    refresh_btn.click()
    page.wait_for_timeout(500)
    expect(refresh_btn).not_to_be_disabled()


def test_no_horizontal_overflow_desktop(page, dashboard_server):
    """Test no horizontal overflow on Full HD."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    overflow = page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
    assert not overflow, "Horizontal overflow detected on Full HD"


def test_no_horizontal_overflow_mobile(page, dashboard_server):
    """Test no horizontal overflow on mobile."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})

    overflow = page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
    assert not overflow, "Horizontal overflow detected on mobile"


def test_version_displayed_in_header(page, dashboard_server):
    """Test version badge shows current package version."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    version_badge = page.locator(".header-version")
    expect(version_badge).to_be_visible()
    expect(version_badge).to_contain_text(__version__)


def test_dark_theme_background_color(page, dashboard_server):
    """Test dark theme background is applied correctly."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    bg_color = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    # #070810 → rgb(7, 8, 16)
    assert bg_color in ("rgb(7, 8, 16)", "rgb(10, 11, 20)"), f"Unexpected background: {bg_color}"


def test_long_metric_values_stay_on_one_line_at_1024(page, dashboard_server):
    """Long expected-time and staking-weight values fit on one line at 1024px."""
    wait_for_dashboard(page)
    staking = dashboard_server.state.snapshot["data"]["staking"]["data"]
    staking.update({"expected_time": 12 * 86400, "wallet_weight": "123456789012345"})
    page.set_viewport_size({"width": 1024, "height": 768})
    page.locator("#refresh-btn").click()
    expect(page.locator("#api-status-text")).to_have_text("API connected", timeout=7000)
    rows = page.evaluate("""() => ['#expected-time', '#staking-weight'].map(selector => {
      const node = document.querySelector(selector);
      const style = getComputedStyle(node);
      const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.45;
      return {
        height: node.getBoundingClientRect().height,
        lineHeight,
        scrollWidth: node.scrollWidth,
        clientWidth: node.clientWidth,
      };
    })""")
    for row in rows:
        assert row["height"] <= row["lineHeight"] * 1.5, rows
        assert row["scrollWidth"] <= row["clientWidth"] + 1, rows


def test_long_metric_values_stay_on_one_line_at_390(page, dashboard_server):
    """Long expected-time and staking-weight values fit on one line at phone width."""
    wait_for_dashboard(page)
    staking = dashboard_server.state.snapshot["data"]["staking"]["data"]
    staking.update({"expected_time": 12 * 86400, "wallet_weight": "123456789012345"})
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#refresh-btn").click()
    expect(page.locator("#api-status-text")).to_have_text("API connected", timeout=7000)
    rows = page.evaluate("""() => ['#expected-time', '#staking-weight'].map(selector => {
      const node = document.querySelector(selector);
      const style = getComputedStyle(node);
      const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.45;
      return {
        height: node.getBoundingClientRect().height,
        lineHeight,
        scrollWidth: node.scrollWidth,
        clientWidth: node.clientWidth,
      };
    })""")
    for row in rows:
        assert row["height"] <= row["lineHeight"] * 1.5, rows
        assert row["scrollWidth"] <= row["clientWidth"] + 1, rows


CONTRAST_SCRIPT = """() => {
  const parseColor = color => {
    const values = color.match(/[0-9.]+/g).map(Number);
    return {r: values[0], g: values[1], b: values[2], a: values.length > 3 ? values[3] : 1};
  };
  const luminance = ({r, g, b}) => {
    const channel = value => {
      const scaled = value / 255;
      return scaled <= 0.04045 ? scaled / 12.92 : ((scaled + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  };
  const effectiveBackground = element => {
    const layers = [];
    for (let node = element; node; node = node.parentElement) {
      const color = parseColor(getComputedStyle(node).backgroundColor);
      layers.push(color);
      if (color.a >= 1) break;
    }
    let base = layers[layers.length - 1];
    if (base.a < 1) base = {r: 7, g: 8, b: 16, a: 1};
    let result = {r: base.r, g: base.g, b: base.b};
    for (let index = layers.length - 2; index >= 0; index -= 1) {
      const layer = layers[index];
      result = {
        r: layer.r * layer.a + result.r * (1 - layer.a),
        g: layer.g * layer.a + result.g * (1 - layer.a),
        b: layer.b * layer.a + result.b * (1 - layer.a),
      };
    }
    return result;
  };
  const violations = [];
  for (const element of document.querySelectorAll('body *')) {
    const rect = element.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    const style = getComputedStyle(element);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const hasText = [...element.childNodes].some(node => node.nodeType === 3 && node.textContent.trim());
    if (!hasText) continue;
    const foreground = luminance(parseColor(style.color));
    const background = luminance(effectiveBackground(element));
    const ratio = (Math.max(foreground, background) + 0.05) / (Math.min(foreground, background) + 0.05);
    const fontSize = parseFloat(style.fontSize);
    const fontWeight = parseInt(style.fontWeight, 10) || 400;
    const isLargeText = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
    const threshold = isLargeText ? 3 : 4.5;
    if (ratio < threshold) {
      violations.push({
        text: element.textContent.trim().slice(0, 40),
        ratio: Number(ratio.toFixed(2)),
        threshold,
        fontSize,
      });
    }
  }
  return violations;
}"""


def test_all_visible_text_meets_wcag_aa_contrast(page, dashboard_server):
    """Every visible text element meets WCAG AA (4.5:1, 3:1 for large text)."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    for panel in ("overview", "staking", "history", "system"):
        page.locator(f".sidebar-nav .nav-item[data-tab='{panel}']").click()
        expect(page.locator(f"#panel-{panel}")).to_be_visible()
        violations = page.evaluate(CONTRAST_SCRIPT)
        assert violations == [], f"{panel}: {violations[:5]}"


def test_endpoint_failure_keeps_stale_rewards_and_marks_status(page, dashboard_server):
    """A failed rewards request keeps the last data and shows 'Stale data'."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.locator(".sidebar-nav .nav-item[data-tab='history']").click()
    rows = page.locator("#reward-history-body tr")
    expect(rows.first).to_be_visible()
    before = rows.first.inner_text()
    assert "Matured" in before
    dashboard_server.state.failures.add("rewards")
    page.locator("#refresh-btn").click()
    expect(page.locator("#api-status-text")).to_have_text("Stale data", timeout=7000)
    expect(rows.first).to_contain_text("Matured")
    assert rows.first.inner_text() == before


def test_silent_refresh_never_shows_loading_text(page, dashboard_server):
    """During a slow refresh the status stays calm: no LOADING text appears."""
    wait_for_dashboard(page)
    dashboard_server.state.delays["rewards"] = 1.5
    dashboard_server.state.delays["overview"] = 1.5
    page.locator("#refresh-btn").click()
    page.wait_for_timeout(400)
    assert page.locator("#refresh-btn").is_disabled()
    assert "LOADING" not in page.locator("body").inner_text()
    expect(page.locator("#api-status-text")).to_have_text("API connected", timeout=7000)
    expect(page.locator("#refresh-btn")).not_to_be_disabled(timeout=7000)
    assert "LOADING" not in page.locator("body").inner_text()


def test_favicon_link_serves_and_reward_amounts_are_atomic(page, dashboard_server):
    """The favicon link resolves and reward amounts keep atomic GHOST precision."""
    wait_for_dashboard(page)
    link = page.locator('link[rel="icon"]')
    expect(link).to_have_count(1)
    href = link.get_attribute("href")
    assert href and "favicon" in href
    response = page.request.get(dashboard_server.url + href)
    assert response.status == 200
    page.locator(".sidebar-nav .nav-item[data-tab='history']").click()
    expect(page.locator("#reward-history-body tr").first).to_contain_text("0,00000001 GHOST")


def test_reward_and_chain_tables_escape_hostile_strings(page, dashboard_server):
    """Hostile endpoint strings render as text, never as markup."""
    wait_for_dashboard(page)
    rewards = dashboard_server.state.responses["rewards"]["data"]
    rewards[0]["source_rpc"] = '<img src="x" onerror="alert(1)">'
    rewards[0]["status"] = "<script>alert(2)</script>"
    blocks = dashboard_server.state.responses["blocks"]["data"]
    blocks[0]["hash"] = '<svg onload="alert(3)">abcdef'
    blocks[0]["active_label"] = "<b>ACTIVE</b>"
    page.locator("#refresh-btn").click()
    page.locator(".sidebar-nav .nav-item[data-tab='history']").click()
    reward_row = page.locator("#reward-history-body tr").first
    expect(reward_row).to_contain_text('<img src="x" onerror="alert(1)">')
    expect(reward_row).to_contain_text("<script>alert(2)</script>")
    assert page.locator("#reward-history-body img").count() == 0
    assert page.locator("#reward-history-body script").count() == 0
    chain_row = page.locator("#chain-history-body tr").first
    expect(chain_row).to_contain_text('<svg onload="ale')
    expect(chain_row).to_contain_text("<b>ACTIVE</b>")
    assert page.locator("#chain-history-body svg").count() == 0
    assert page.locator("#chain-history-body b").count() == 0


def test_panels_are_labelled_regions_and_keyboard_focus_is_visible(page, dashboard_server):
    """Panels expose region labels and keyboard focus shows a clear outline."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    panels = page.evaluate("""() => [...document.querySelectorAll('.tab-panel')].map(panel => ({
      role: panel.getAttribute('role'),
      label: panel.getAttribute('aria-label'),
    }))""")
    assert panels == [
        {"role": "region", "label": "Overview"},
        {"role": "region", "label": "Staking"},
        {"role": "region", "label": "History"},
        {"role": "region", "label": "System"},
    ]
    page.keyboard.press("Tab")
    focused = page.evaluate("""() => {
      const active = document.activeElement;
      const style = getComputedStyle(active);
      return {className: String(active.className), outlineStyle: style.outlineStyle, outlineWidth: style.outlineWidth};
    }""")
    assert "nav-item" in focused["className"], focused
    assert focused["outlineStyle"] not in ("none", "hidden"), focused
    assert float(focused["outlineWidth"].removesuffix("px")) >= 2, focused


def test_no_infinite_animations_after_tab_switch(page, dashboard_server):
    """No element animates infinitely and panels do not replay a fade-in."""
    wait_for_dashboard(page)
    page.locator(".sidebar-nav .nav-item[data-tab='staking']").click()
    expect(page.locator("#panel-staking")).to_be_visible()
    infinite = page.evaluate("""() => [...document.querySelectorAll('body *')]
      .filter(element => getComputedStyle(element).animationIterationCount.split(',').includes('infinite'))
      .map(element => typeof element.className === 'string' && element.className ? element.className : element.tagName)""")
    assert infinite == []
    animation_name = page.evaluate("() => getComputedStyle(document.querySelector('#panel-staking')).animationName")
    assert animation_name == "none"


def test_mobile_layout_uses_full_width_and_visible_api_status(page, dashboard_server):
    """At phone widths the layout is single-column full width with visible status."""
    wait_for_dashboard(page)
    for width, height in ((390, 844), (360, 640)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(300)
        geometry = page.evaluate("""() => {
          const rect = selector => {
            const box = document.querySelector(selector).getBoundingClientRect();
            return {left: box.left, right: box.right, width: box.width, height: box.height};
          };
          return {
            docOverflow: document.documentElement.scrollWidth - innerWidth,
            main: rect('.main-content'),
            header: rect('.main-header'),
            firstPanel: rect('.panels-grid > *'),
            title: rect('.header-title h1'),
            mobileStatus: rect('#api-status-mobile'),
            navItem: rect('.bottom-nav-item'),
          };
        }""")
        assert geometry["docOverflow"] <= 0, geometry
        assert geometry["main"]["width"] == width, geometry
        assert geometry["header"]["width"] >= width - 1, geometry
        assert geometry["firstPanel"]["width"] >= width * 0.85, geometry
        assert geometry["firstPanel"]["right"] <= width + 1, geometry
        assert geometry["title"]["height"] <= 36, geometry
        assert geometry["mobileStatus"]["height"] > 0, geometry
        assert geometry["navItem"]["width"] >= 44, geometry
        assert geometry["navItem"]["height"] >= 44, geometry
        assert geometry["navItem"]["height"] <= 60, geometry
    expect(page.locator("#api-status-mobile")).to_be_visible()
    expect(page.locator("#api-status-mobile .api-status-text")).to_have_text("API connected")


def test_overview_collector_and_database_status_are_truthful(page, dashboard_server):
    """Collector/Database rows read the collector payload correctly (not Unknown)."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    expect(page.locator("#collector-status")).to_have_text("Success")
    expect(page.locator("#database-status")).to_have_text("Healthy")
    expect(page.locator("#system-status-badge")).to_have_text("All systems operational")
    expect(page.locator("#system-status-badge")).not_to_have_class("warn")

    dashboard_server.state.failures.add("collector")
    page.locator("#refresh-btn").click()
    expect(page.locator("#system-status-badge")).to_have_text("Attention needed", timeout=7000)
    expect(page.locator("#system-status-badge")).to_have_class("status-badge warn")


def _overview_fit_geometry(page):
    return page.evaluate("""() => {
      const content = document.querySelector('.content');
      const panel = document.querySelector('#panel-overview').getBoundingClientRect();
      const nav = document.querySelector('.bottom-nav').getBoundingClientRect();
      return {
        scrollHeight: content.scrollHeight,
        clientHeight: content.clientHeight,
        panelBottom: panel.bottom,
        navTop: nav.top,
        headerBottom: document.querySelector('.main-header').getBoundingClientRect().bottom,
        panelTop: panel.top,
      };
    }""")


@pytest.mark.parametrize(("width", "height"), ((390, 844), (1440, 900), (1920, 1080)))
def test_overview_fits_one_screen_without_scrolling(page, dashboard_server, width, height):
    """Overview fits the viewport height: header fixed, no content scrolling."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(500)
    expect(page.locator("#panel-overview")).to_be_visible()
    geometry = _overview_fit_geometry(page)
    assert geometry["scrollHeight"] <= geometry["clientHeight"] + 1, geometry
    assert geometry["panelTop"] >= geometry["headerBottom"] - 1, geometry
    if width < 1024:
        assert geometry["panelBottom"] <= geometry["navTop"] + 1, geometry


def test_reward_progress_uses_probability_and_elapsed_label(page, dashboard_server):
    """Progress is the Poisson CDF of elapsed time; label shows real elapsed."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    last_reward = datetime.now(timezone.utc) - timedelta(days=5)
    dashboard_server.state.responses["overview"]["data"]["rewards"]["last_matured_time"] = last_reward.isoformat()
    dashboard_server.state.snapshot["data"]["staking"]["data"]["expected_time"] = 10 * 86400
    page.locator("#refresh-btn").click()
    # 1 - exp(-5/10) = 39.3% -> 39% (the old linear ratio would show 50%).
    expect(page.locator("#progress-percent")).to_have_text("39%", timeout=7000)
    expect(page.locator("#progress-labels")).to_contain_text("Last reward 5,0 days")
    expect(page.locator("#progress-labels")).to_contain_text("avg every 10,0 days")
    # Time bar is the linear elapsed/expected ratio, capped at 100%.
    expect(page.locator("#reward-time-label")).to_have_text("5,0 / 10,0 days")
    time_width = page.evaluate("() => document.querySelector('#reward-time-progress').style.width")
    assert time_width == "50%", time_width
    expect(page.locator("#panel-overview")).to_contain_text("Statistical chance a reward was due")
    expect(page.locator("#panel-overview")).to_contain_text("not a countdown")


def test_system_panel_shows_core_version_and_rounded_sync(page, dashboard_server):
    """Core version comes from status.network; near-complete sync rounds to 100%."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    blockchain = dashboard_server.state.snapshot["data"]["status"]["data"]["blockchain"]
    blockchain["verification_progress"] = 0.9999999
    page.locator("#refresh-btn").click()
    expect(page.locator("#api-status-text")).to_have_text("API connected", timeout=7000)
    page.locator(".sidebar-nav .nav-item[data-tab='system']").click()
    expect(page.locator("#panel-system")).to_be_visible()
    expect(page.locator("#core-version")).to_have_text("0.99.0-test")
    expect(page.locator("#sync-progress")).to_have_text("100%")


def test_nav_icons_inherit_text_color_on_desktop_and_mobile(page, dashboard_server):
    """Inactive nav stroke icons use the muted text color, not default black."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    sidebar_stroke = page.evaluate(
        "() => getComputedStyle(document.querySelector('.sidebar-nav .nav-item[data-tab=\"staking\"] svg')).stroke"
    )
    assert sidebar_stroke == "rgb(190, 182, 208)", sidebar_stroke
    page.set_viewport_size({"width": 390, "height": 844})
    bottom_stroke = page.evaluate(
        "() => getComputedStyle(document.querySelector('.bottom-nav-item[data-tab=\"staking\"] svg')).stroke"
    )
    assert bottom_stroke == "rgb(190, 182, 208)", bottom_stroke


def test_visual_screenshots_all_panels_and_viewports(page, dashboard_server):
    """Capture visual regression screenshots for all panels at all viewports."""
    wait_for_dashboard(page)
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)

    viewport_sizes = [
        ("desktop-1920", 1920, 1080),
        ("tablet-768", 768, 1024),
        ("mobile-390", 390, 844),
    ]

    panels = ["overview", "staking", "history", "system"]

    for label, width, height in viewport_sizes:
        page.set_viewport_size({"width": width, "height": height})
        for panel in panels:
            # Use sidebar nav on desktop, bottom nav on mobile
            if width >= 1024:
                nav_selector = f".sidebar .nav-item[data-tab='{panel}']"
            else:
                nav_selector = f".bottom-nav .bottom-nav-item[data-tab='{panel}']"
            page.locator(nav_selector).click()
            page.wait_for_timeout(500)
            page.screenshot(
                path=str(VISUAL_ARTIFACTS / f"{label}_{panel}.png"),
                full_page=True,
            )


def test_visual_audit_critical_fixes(page, dashboard_server):
    """Regression: progress label overlap, mobile history fit, CPU parity."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.wait_for_timeout(500)
    overlap = page.evaluate("""() => {
      const label = document.querySelector('#progress-labels').getBoundingClientRect();
      const pct = document.querySelector('#progress-percent').getBoundingClientRect();
      return label.right > pct.left + 1 && label.bottom > pct.top && pct.bottom > label.top;
    }""")
    assert overlap is False
    # CPU parity between Overview and System (same snapshot, same format)
    overview_cpu = page.locator("#cpu-value").inner_text()
    page.locator(".sidebar-nav .nav-item[data-tab='system']").click()
    expect(page.locator("#panel-system")).to_be_visible()
    assert page.locator("#host-cpu").inner_text() == overview_cpu
    # Mobile history table fits without horizontal clipping of visible cells
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator(".bottom-nav-item[data-tab='history']").click()
    expect(page.locator("#panel-history")).to_be_visible()
    page.wait_for_timeout(500)
    clipped = page.evaluate("""() => {
      const table = document.querySelector('#reward-history-table table');
      const wrap = document.querySelector('#reward-history-table');
      return table.scrollWidth > wrap.clientWidth + 1;
    }""")
    assert clipped is False
    expect(page.locator("#panel-history")).not_to_contain_text("Block Reward")
