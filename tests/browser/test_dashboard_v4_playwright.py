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


def test_sidebar_navigation_desktop(page, dashboard_server):
    """Test sidebar navigation is visible and functional on desktop."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Sidebar should be visible
    sidebar = page.locator(".sidebar")
    expect(sidebar).to_be_visible()
    
    # All nav items should be present
    nav_items = page.locator(".nav-item")
    expect(nav_items).to_have_count(4)
    
    # Overview should be active by default
    active_nav = page.locator(".nav-item.active")
    expect(active_nav.first).to_contain_text("Overview")
    
    # Click Staking
    page.locator(".nav-item", has_text="Staking").click()
    expect(page.locator("#panel-staking")).to_be_visible()
    active_nav = page.locator(".nav-item.active")
    expect(active_nav.first).to_contain_text("Staking")
    
    # Click History
    page.locator(".nav-item", has_text="History").click()
    expect(page.locator("#panel-history")).to_be_visible()
    
    # Click System
    page.locator(".nav-item", has_text="System").click()
    expect(page.locator("#panel-system")).to_be_visible()


def test_bottom_navigation_mobile(page, dashboard_server):
    """Test bottom navigation appears on mobile."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})
    
    # Sidebar should be hidden on mobile
    sidebar = page.locator(".sidebar")
    expect(sidebar).not_to_be_visible()
    
    # Bottom nav should be visible
    bottom_nav = page.locator(".bottom-nav")
    expect(bottom_nav).to_be_visible()
    
    # All nav items should be present
    nav_items = page.locator(".bottom-nav-item")
    expect(nav_items).to_have_count(4)


def test_overview_panel_renders_all_metrics(page, dashboard_server):
    """Test Overview panel displays all metric cards."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Hero panel should be visible
    hero = page.locator(".hero-panel")
    expect(hero).to_be_visible()
    
    # Staking status should show
    staking_status = page.locator("#staking-status")
    expect(staking_status).to_be_visible()
    
    # Expected time should show
    expected_time = page.locator("#expected-time")
    expect(expected_time).to_be_visible()
    
    # Progress bar should exist
    progress_bar = page.locator(".progress-bar")
    expect(progress_bar).to_be_visible()
    
    # All 4 metric cards should be visible
    metric_cards = page.locator(".metric-card")
    expect(metric_cards).to_have_count(4)
    
    # Specific metrics
    expect(page.locator("#staking-weight")).to_be_visible()
    expect(page.locator("#confirmed-income")).to_be_visible()
    expect(page.locator("#block-height")).to_be_visible()
    expect(page.locator("#peers")).to_be_visible()


def test_system_status_table_renders(page, dashboard_server):
    """Test System Status table displays all rows."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # System status panel should be visible
    status_panel = page.locator(".status-panel").first
    expect(status_panel).to_be_visible()
    
    # Status badge
    status_badge = page.locator("#system-status-badge")
    expect(status_badge).to_be_visible()
    
    # All 6 status rows
    expect(page.locator("#ghost-core-status")).to_be_visible()
    expect(page.locator("#sync-status")).to_be_visible()
    expect(page.locator("#collector-status")).to_be_visible()
    expect(page.locator("#database-status")).to_be_visible()
    expect(page.locator("#uptime-value")).to_be_visible()
    expect(page.locator("#cpu-value")).to_be_visible()
    
    # CPU progress bar
    cpu_progress = page.locator("#cpu-progress")
    expect(cpu_progress).to_be_visible()


def test_staking_panel_renders(page, dashboard_server):
    """Test Staking panel displays all sections."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Navigate to Staking
    page.locator(".nav-item", has_text="Staking").click()
    
    # Staking configuration
    expect(page.locator("#staking-config-status")).to_be_visible()
    expect(page.locator("#staking-enabled")).to_be_visible()
    expect(page.locator("#network-weight")).to_be_visible()
    
    # Probabilities
    expect(page.locator("#wallet-share")).to_be_visible()
    expect(page.locator("#prob-24h")).to_be_visible()
    expect(page.locator("#prob-7d")).to_be_visible()
    expect(page.locator("#prob-30d")).to_be_visible()
    
    # Reward summary
    expect(page.locator("#reward-confirmed")).to_be_visible()
    expect(page.locator("#reward-pending")).to_be_visible()


def test_history_panel_renders(page, dashboard_server):
    """Test History panel displays performance and reward history."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Navigate to History
    page.locator(".nav-item", has_text="History").click()
    
    # Performance section
    expect(page.locator("#performance-status")).to_be_visible()
    expect(page.locator("#snapshots-count")).to_be_visible()
    
    # Reward history table
    expect(page.locator("#reward-history-status")).to_be_visible()
    expect(page.locator("#reward-history-body")).to_be_visible()


def test_system_panel_renders(page, dashboard_server):
    """Test System panel displays all sections."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Navigate to System
    page.locator(".nav-item", has_text="System").click()
    
    # Blockchain
    expect(page.locator("#chain-name")).to_be_visible()
    expect(page.locator("#chain-height")).to_be_visible()
    
    # Network
    expect(page.locator("#total-peers")).to_be_visible()
    expect(page.locator("#ping-stats")).to_be_visible()
    
    # Host system
    expect(page.locator("#hostname")).to_be_visible()
    expect(page.locator("#host-cpu")).to_be_visible()
    expect(page.locator("#memory-usage")).to_be_visible()
    
    # Service diagnostics
    expect(page.locator("#service-name")).to_be_visible()
    expect(page.locator("#service-active")).to_be_visible()


def test_refresh_button_works(page, dashboard_server):
    """Test Refresh button triggers data reload."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    refresh_btn = page.locator("#refresh-btn")
    expect(refresh_btn).to_be_visible()
    expect(refresh_btn).not_to_be_disabled()
    
    # Click refresh
    refresh_btn.click()
    
    # Button should be disabled during refresh
    expect(refresh_btn).to_be_disabled()
    
    # Button should re-enable after refresh
    expect(refresh_btn).not_to_be_disabled(timeout=5000)


def test_visual_screenshots_all_panels(page, dashboard_server):
    """Capture visual regression screenshots for all panels."""
    wait_for_dashboard(page)
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    
    viewport_sizes = [
        ("desktop-1920", 1920, 1080),
        ("tablet-768", 768, 1024),
        ("mobile-390", 390, 844),
    ]
    
    for label, width, height in viewport_sizes:
        page.set_viewport_size({"width": width, "height": height})
        
        # Overview
        page.locator("[data-tab='overview']").first.click()
        page.wait_for_timeout(500)
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"{label}_overview.png"), full_page=True)
        
        # Staking
        page.locator("[data-tab='staking']").first.click()
        page.wait_for_timeout(500)
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"{label}_staking.png"), full_page=True)
        
        # History
        page.locator("[data-tab='history']").first.click()
        page.wait_for_timeout(500)
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"{label}_history.png"), full_page=True)
        
        # System
        page.locator("[data-tab='system']").first.click()
        page.wait_for_timeout(500)
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"{label}_system.png"), full_page=True)


def test_version_displayed_in_header(page, dashboard_server):
    """Test version is displayed in header."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    version_badge = page.locator(".header-version")
    expect(version_badge).to_be_visible()
    expect(version_badge).to_contain_text(__version__)


def test_no_horizontal_overflow_desktop(page, dashboard_server):
    """Test no horizontal overflow on desktop."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    overflow = page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
    assert not overflow, "Horizontal overflow detected on desktop"


def test_no_horizontal_overflow_mobile(page, dashboard_server):
    """Test no horizontal overflow on mobile."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})
    
    overflow = page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
    assert not overflow, "Horizontal overflow detected on mobile"


def test_dark_theme_colors(page, dashboard_server):
    """Test dark theme colors are applied."""
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    
    # Check background color
    bg_color = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    assert bg_color in ("rgb(7, 8, 16)", "rgb(10, 11, 20)"), f"Unexpected background: {bg_color}"
    
    # Check text color
    text_color = page.evaluate("() => getComputedStyle(document.body).color")
    assert text_color == "rgb(241, 238, 250)", f"Unexpected text color: {text_color}"
