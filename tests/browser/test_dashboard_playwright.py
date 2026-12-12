from __future__ import annotations

import time
import os

import pytest

if os.environ.get("GNT_QA_SKIP_BROWSER") == "1":
    pytest.skip("Browser tests are disabled in this environment by explicit request.", allow_module_level=True)

pytest.importorskip("playwright", reason="Install the isolated QA dependencies from requirements-browser.txt")

from playwright.sync_api import expect


def wait_for_dashboard(page):
    expect(page.locator("#connection")).to_have_text("API connected", timeout=7000)
    expect(page.locator("#reward-history")).to_be_attached(timeout=7000)


def wait_for_counts(state, expected, timeout=7):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with state.lock:
            if all(state.counts[name] >= count for name, count in expected.items()):
                return
        time.sleep(0.02)
    raise AssertionError(f"Timed out waiting for synthetic API counts: {expected}")


def test_desktop_and_mobile_layout_scroll_in_the_expected_regions(page):
    wait_for_dashboard(page)
    desktop = page.evaluate("""() => ({
      bodyOverflow: getComputedStyle(document.body).overflowY,
      documentHeight: document.documentElement.scrollHeight,
      viewportHeight: innerHeight
    })""")
    assert desktop["bodyOverflow"] == "hidden"
    assert desktop["documentHeight"] <= desktop["viewportHeight"]

    page.get_by_role("tab", name="History").click()
    expect(page.get_by_role("tabpanel", name="History")).to_be_visible()
    table = page.locator("#chain-history .intelligence-table")
    expect(table).to_be_visible()
    assert table.evaluate("element => element.scrollHeight > element.clientHeight")

    page.set_viewport_size({"width": 390, "height": 640})
    mobile = page.evaluate("""() => ({
      bodyOverflow: getComputedStyle(document.body).overflowY,
      documentHeight: document.documentElement.scrollHeight,
      viewportHeight: innerHeight,
      documentWidth: document.documentElement.scrollWidth,
      viewportWidth: innerWidth
    })""")
    assert mobile["bodyOverflow"] == "auto"
    assert mobile["documentHeight"] > mobile["viewportHeight"]
    assert mobile["documentWidth"] <= mobile["viewportWidth"]
    assert page.get_by_role("tablist").is_visible()


def test_tabs_and_keyboard_navigation(page):
    wait_for_dashboard(page)
    tablist = page.get_by_role("tablist", name="Dashboard views")
    expect(tablist).to_be_visible()
    tabs = page.get_by_role("tab")
    assert tabs.count() == 4
    expect(tabs.nth(0)).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tabpanel", name="Overview")).to_be_visible()

    tabs.nth(0).focus()
    page.keyboard.press("ArrowRight")
    expect(tabs.nth(1)).to_be_focused()
    expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
    assert tabs.nth(1).evaluate("element => getComputedStyle(element).outlineStyle !== 'none'")
    page.keyboard.press("End")
    expect(tabs.nth(3)).to_be_focused()
    expect(tabs.nth(3)).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Home")
    expect(tabs.nth(0)).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(tabs.nth(3)).to_have_attribute("aria-selected", "true")


def test_global_alerts_incomplete_rewards_and_atomic_precision_survive_tab_switching(page):
    wait_for_dashboard(page)
    reward = page.locator("#reward-history .intelligence-table tbody tr").first
    expect(reward.locator("td").nth(4)).to_have_text("0,00000001 GHOST")
    expect(page.locator("#global-alerts")).to_contain_text("Synthetic warning")
    expect(page.locator("#global-alerts")).to_contain_text("incomplete or unverified")
    assert page.locator("#global-alerts").evaluate("element => !element.closest('[role=tabpanel]')")
    for tab in ("Staking", "History", "System", "Overview"):
        page.get_by_role("tab", name=tab).click()
        expect(page.locator("#global-alerts")).to_be_visible()
        expect(page.locator("#global-alerts")).to_contain_text("Synthetic warning")


def test_atomic_currency_formatting_handles_zero_large_and_negative_values_exactly(page, dashboard_server):
    wait_for_dashboard(page)
    values = (
        (0, "0 GHOST"),
        (1, "0,00000001 GHOST"),
        (123456789012345, "1 234 567,89012345 GHOST"),
        (-1, "-0,00000001 GHOST"),
    )
    dashboard_server.state.responses["rewards"]["data"] = [
        {
            "event_time": "2026-12-01T10:00:00+00:00",
            "created_at": "2026-12-01T10:01:00+00:00",
            "status": "MATURED",
            "data_completeness": "COMPLETE",
            "wallet_reward_atomic": amount,
            "block_reward_atomic": amount,
            "treasury_reward_atomic": 0,
            "gvr_reward_atomic": 0,
            "source_rpc": "synthetic",
        }
        for amount, _expected in values
    ]
    page.get_by_role("tab", name="History").click()
    page.get_by_role("button", name="Refresh").click()

    rows = page.locator("#reward-history .intelligence-table tbody tr")
    expect(rows).to_have_count(len(values))
    for index, (_amount, expected) in enumerate(values):
        expect(rows.nth(index).locator("td").nth(2)).to_have_text("MATURED")
        expect(rows.nth(index).locator("td").nth(3)).to_have_text("COMPLETE")
        expect(rows.nth(index).locator("td").nth(4)).to_have_text(expected)


def test_slow_endpoint_does_not_delay_successful_panels_or_loading_feedback(page, dashboard_server):
    dashboard_server.state.delays["rewards"] = 0.6
    page.goto(dashboard_server.url, wait_until="domcontentloaded", timeout=5000)
    page.get_by_role("tab", name="History").click()
    expect(page.locator("#reward-history .panel-state-note.loading")).to_be_visible(timeout=2000)
    expect(page.locator("#performance-history > h2 .badge")).to_have_text("OK", timeout=2000)
    expect(page.locator("#chain-history > h2 .badge")).to_have_text("OK", timeout=2000)
    expect(page.locator("#reward-history > h2 .badge")).to_have_text("OK", timeout=3000)
    expect(page.locator("#connection")).to_have_text("API connected", timeout=3000)


@pytest.mark.parametrize(
    ("endpoint", "panel_id", "label"),
    (
        ("overview", "staking-reward-summary", "Staking intelligence"),
        ("performance", "performance-history", "Staking performance"),
        ("rewards", "reward-history", "Reward history"),
        ("blocks", "chain-monitoring-state", "Chain history"),
        ("collector", "collector-health", "Collector health"),
        ("history", "history-indexing", "Wallet history indexing"),
    ),
)
def test_each_intelligence_api_failure_is_isolated_and_marks_cached_data_stale(page, dashboard_server, endpoint, panel_id, label):
    wait_for_dashboard(page)
    dashboard_server.state.failures.add(endpoint)
    page.get_by_role("button", name="Refresh").click()
    expect(page.locator(f"#{panel_id} > h2 .badge")).to_have_text("STALE", timeout=7000)
    expect(page.locator(f"#{panel_id} .panel-state-note.stale")).to_contain_text("last successful response")
    unaffected_panel = "performance-history" if endpoint == "collector" else "collector-health"
    expect(page.locator(f"#{unaffected_panel} > h2 .badge")).to_have_text("OK")
    expect(page.locator("#global-alerts")).to_contain_text(label)
    expect(page.locator("#global-alerts")).to_contain_text("Synthetic warning")
    assert page.browser_errors == []


def test_unavailable_empty_partial_and_recovery_states(page, dashboard_server):
    dashboard_server.state.failures.add("rewards")
    dashboard_server.state.empty.update(("performance", "blocks"))
    dashboard_server.state.partial.add("history")
    page.goto(dashboard_server.url, wait_until="domcontentloaded", timeout=5000)
    expect(page.locator("#reward-history > h2 .badge")).to_have_text("UNAVAILABLE", timeout=7000)
    expect(page.locator("#performance-history > h2 .badge")).to_have_text("EMPTY")
    expect(page.locator("#chain-history > h2 .badge")).to_have_text("EMPTY")
    expect(page.locator("#history-indexing > h2 .badge")).to_have_text("PARTIAL")
    expect(page.locator("#global-alerts")).to_contain_text("Reward history")
    expect(page.locator("#global-alerts")).to_contain_text("Wallet history indexing")

    dashboard_server.state.failures.remove("rewards")
    dashboard_server.state.partial.remove("history")
    page.get_by_role("button", name="Refresh").click()
    expect(page.locator("#reward-history > h2 .badge")).to_have_text("OK", timeout=7000)
    expect(page.locator("#reward-history .intelligence-table tbody tr").first.locator("td").nth(4)).to_have_text("0,00000001 GHOST")
    expect(page.locator("#history-indexing > h2 .badge")).to_have_text("COMPLETE")


def test_partial_response_keeps_its_data_and_other_panels_available(page, dashboard_server):
    dashboard_server.state.partial.add("blocks")
    page.goto(dashboard_server.url, wait_until="domcontentloaded", timeout=5000)
    expect(page.locator("#chain-monitoring-state > h2 .badge")).to_have_text("PARTIAL", timeout=7000)
    expect(page.locator("#chain-monitoring-metrics")).to_contain_text("Observed chain activity")
    expect(page.locator("#collector-health > h2 .badge")).to_have_text("OK")
    expect(page.locator("#global-alerts")).to_contain_text("Chain history")


def test_tab_switches_and_period_filter_do_not_duplicate_unrelated_requests(page, dashboard_server):
    wait_for_dashboard(page)
    state = dashboard_server.state
    with state.lock:
        initial = dict(state.counts)
    assert initial == {"status": 1, "overview": 1, "performance": 1, "rewards": 1, "blocks": 1, "collector": 1, "history": 1}

    page.get_by_role("tab", name="System").click()
    page.get_by_role("tab", name="Staking").click()
    with state.lock:
        assert state.counts == initial

    page.get_by_role("tab", name="History").click()
    page.get_by_role("button", name="7d").click()
    wait_for_counts(state, {"performance": 2})
    with state.lock:
        assert state.counts["performance"] == 2
        assert all(state.counts[name] == 1 for name in ("status", "overview", "rewards", "blocks", "collector", "history"))

    state.delays.update({name: 0.2 for name in ("status", *state.responses.keys())})
    page.evaluate("Promise.all([refreshData(), refreshData(), refreshData()])")
    wait_for_counts(state, {name: 2 for name in ("status", "overview", "performance", "rewards", "blocks", "collector", "history")})
    with state.lock:
        assert state.counts == {"status": 2, "overview": 2, "performance": 3, "rewards": 2, "blocks": 2, "collector": 2, "history": 2}
        assert all(state.max_active[name] == 1 for name in state.max_active)


def test_manual_refresh_uses_the_same_bounded_cycle(page, dashboard_server):
    wait_for_dashboard(page)
    dashboard_server.state.delays.update({name: 0.15 for name in ("status", *dashboard_server.state.responses.keys())})
    page.get_by_role("button", name="Refresh").click()
    page.evaluate("document.getElementById('refresh').click(); document.getElementById('refresh').click();")
    wait_for_counts(dashboard_server.state, {name: 2 for name in ("status", *dashboard_server.state.responses.keys())})
    with dashboard_server.state.lock:
        assert dashboard_server.state.counts == {name: 2 for name in ("status", *dashboard_server.state.responses.keys())}
        assert all(dashboard_server.state.max_active[name] == 1 for name in dashboard_server.state.max_active)
