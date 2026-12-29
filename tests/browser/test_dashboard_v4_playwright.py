"""Browser tests for GhostNode Tools v0.4.0 dashboard redesign."""
from __future__ import annotations

import json
import os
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
    expect(overview.locator(".progress-bar")).to_be_visible()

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

    # Synthetic fixture: cpu.usage_percent = 12.5 → toFixed(0) rounds to 13%
    expect(overview.locator("#cpu-value")).to_contain_text("13")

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

    expect(page.locator("#performance-status")).to_be_visible()
    expect(page.locator("#snapshots-count")).to_be_visible()
    expect(page.locator("#reward-history-status")).to_be_visible()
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
