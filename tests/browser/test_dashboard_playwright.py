from __future__ import annotations

import gzip
import json
import os
import re
import time
from pathlib import Path

import pytest

if os.environ.get("GNT_QA_SKIP_BROWSER") == "1":
    pytest.skip("Browser tests are disabled in this environment by explicit request.", allow_module_level=True)

pytest.importorskip("playwright", reason="Install the isolated QA dependencies from requirements-browser.txt")

from playwright.sync_api import expect
from ghostnode import __version__


TEMPLATE = Path(__file__).resolve().parents[2] / "ghostnode" / "templates" / "dashboard.html"
VISUAL_ARTIFACTS = Path("test-results") / "visual-evidence"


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
    history_panel = page.get_by_role("tabpanel", name="History")
    table = page.locator("#chain-history .intelligence-table")
    expect(table).to_be_visible()
    assert history_panel.evaluate("element => element.scrollHeight > element.clientHeight")
    assert not table.evaluate("element => element.scrollHeight > element.clientHeight")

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


@pytest.mark.parametrize("width,height", ((1920, 1080), (1600, 900), (1366, 768)))
def test_terminal_overview_fits_desktop_viewport_and_captures_screenshot(page, dashboard_server, width, height):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": width, "height": height})
    page.get_by_role("tab", name="Overview").click()
    metrics = page.locator("#user-overview .metric")
    expect(metrics).to_have_count(4)
    expect(metrics.nth(0).locator(".metric-value")).to_have_text("Active")
    expect(metrics.nth(1).locator(".metric-value")).to_contain_text("days")
    expect(metrics.nth(2).locator(".metric-value")).to_have_text("2 GHOST")
    expect(metrics.nth(3).locator(".metric-value")).to_have_text("0,00000001 GHOST")
    expect(page.locator("#panel-overview")).not_to_contain_text("N/A")
    for label in ("Ghost Core", "Sync", "Collector", "Database"):
        expect(page.locator("#user-status")).to_contain_text(label)
    expect(page.locator("#global-alerts")).to_contain_text("Synthetic warning")
    measurements = page.evaluate("""() => ({
      bodyHeight: document.body.scrollHeight,
      documentHeight: document.documentElement.scrollHeight,
      viewportHeight: innerHeight,
      panelHeight: document.querySelector('#panel-overview').clientHeight,
      panelContentHeight: document.querySelector('#panel-overview').scrollHeight,
      horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
      metricsInsideViewport: [...document.querySelectorAll('#user-overview .metric')].every(node => {
        const rect = node.getBoundingClientRect();
        return rect.top >= 0 && rect.bottom <= innerHeight;
      }),
      primaryFontSize: parseFloat(getComputedStyle(document.querySelector('.metric-value')).fontSize)
    })""")
    assert measurements["bodyHeight"] <= height
    assert measurements["documentHeight"] <= height
    assert measurements["panelContentHeight"] <= measurements["panelHeight"]
    assert measurements["horizontalOverflow"] is False
    assert measurements["metricsInsideViewport"] is True
    assert measurements["primaryFontSize"] >= 16
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(VISUAL_ARTIFACTS / f"overview-{width}x{height}.png"), full_page=True)

    if (width, height) == (1366, 768):
        template = TEMPLATE.read_text(encoding="utf-8")
        rendered = template.replace("{{ snapshot | tojson }}", json.dumps(dashboard_server.state.snapshot))
        rendered = rendered.replace("{{ snapshot.status }}", str(dashboard_server.state.snapshot["status"]))
        css = re.search(r"<style>(.*?)</style>", rendered, re.S).group(1).encode()
        js = re.search(r"<script>(.*?)</script>", rendered, re.S).group(1).encode()
        with dashboard_server.state.lock:
            request_counts = dict(dashboard_server.state.counts)
        assert request_counts == {"status": 1, "overview": 1, "performance": 1, "rewards": 1, "blocks": 1, "collector": 1, "history": 1}
        assert all(url.startswith(dashboard_server.url) for url in page.browser_urls)
        report = {
            "baseline": {"html_bytes": 46062, "inline_css_bytes": 6528, "inline_js_bytes": 36584, "gzip_html_bytes": 12716, "initial_api_requests": 7},
            "current": {
                "html_bytes": len(rendered.encode()),
                "inline_css_bytes": len(css),
                "inline_js_bytes": len(js),
                "gzip_html_bytes": len(gzip.compress(rendered.encode(), mtime=0)),
                "initial_api_requests": sum(request_counts.values()),
                "request_counts": request_counts,
                "external_requests": 0,
            },
            "viewport": {"width": width, "height": height, **measurements},
        }
        (VISUAL_ARTIFACTS / "metrics.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("GNT_UX_VISUAL_METRICS=" + json.dumps(report, sort_keys=True))


def test_terminal_overview_remains_readable_and_mobile_history_scrolls_naturally(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("tab", name="Overview").click()
    expect(page.locator("#user-overview .metric")).to_have_count(4)
    mobile = page.evaluate("""() => ({
      viewportWidth: innerWidth,
      documentWidth: document.documentElement.scrollWidth,
      bodyOverflowY: getComputedStyle(document.body).overflowY,
      metricFontSize: parseFloat(getComputedStyle(document.querySelector('.metric-value')).fontSize),
      navigationVisible: !!document.querySelector('[role=tablist]').getClientRects().length
    })""")
    assert mobile["documentWidth"] <= mobile["viewportWidth"]
    assert mobile["bodyOverflowY"] == "auto"
    assert mobile["metricFontSize"] >= 16
    assert mobile["navigationVisible"] is True
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(VISUAL_ARTIFACTS / "overview-mobile-390x844.png"), full_page=True)

    page.get_by_role("tab", name="History").click()
    expect(page.locator("#history-indexing details.indexing-diagnostics")).not_to_have_attribute("open", "")
    chart_widths = page.locator("#performance-history > section.full").evaluate("node => ({chart: node.getBoundingClientRect().width, panel: node.parentElement.clientWidth - parseFloat(getComputedStyle(node.parentElement).paddingLeft) - parseFloat(getComputedStyle(node.parentElement).paddingRight)})")
    assert chart_widths["chart"] >= chart_widths["panel"] * 0.95
    indexing_rows = page.locator("#history-indexing-details dl").evaluate("""dl => {
      const bounds = node => { const rect = node.getBoundingClientRect(); return {left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom}; };
      const terms = [...dl.querySelectorAll('dt')], values = [...dl.querySelectorAll('dd')];
      return terms.map((term, index) => ({term: bounds(term), value: bounds(values[index]), container: bounds(dl)}));
    }""")
    assert indexing_rows
    assert all(row["term"]["right"] <= row["value"]["left"] + 1 for row in indexing_rows)
    assert all(row["term"]["left"] >= row["container"]["left"] - 1 and row["value"]["right"] <= row["container"]["right"] + 1 for row in indexing_rows)
    page.screenshot(path=str(VISUAL_ARTIFACTS / "history-mobile-390x844.png"), full_page=True)
    performance_details = page.locator("#performance-summary").bounding_box()
    history_width = page.locator("#history-content").bounding_box()
    assert performance_details and history_width
    assert performance_details["width"] >= history_width["width"] * 0.9
    assert page.evaluate("document.documentElement.scrollHeight > innerHeight")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_favicon_status_badge_association_and_desktop_tab_screenshots(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    response = page.request.get(page.url.rstrip("/") + "/favicon-v3.svg")
    assert response.status == 200
    assert response.headers.get("content-type", "").startswith("image/svg+xml")
    assert response.headers.get("cache-control") == "public, max-age=31536000, immutable"
    assert "<svg" in response.text()
    expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/favicon-v3.svg")
    expect(page.locator(".release-version")).to_have_text(f"v{__version__}")
    expect(page.locator(".release-version")).to_have_attribute("aria-label", "Application version")
    old_versioned_asset = page.request.get(page.url.rstrip("/") + "/favicon-v2.svg")
    assert old_versioned_asset.status == 200
    assert old_versioned_asset.headers.get("cache-control") == "public, max-age=31536000, immutable"
    assert 'transform="translate(0 1.25)"' in response.text()
    assert 'transform="translate(0 1.25)"' not in old_versioned_asset.text()
    assert page.evaluate("parseFloat(getComputedStyle(document.body).fontSize)") >= 16
    old_asset = page.request.get(page.url.rstrip("/") + "/favicon.svg")
    assert old_asset.status == 200
    assert old_asset.headers.get("cache-control") == "no-cache, must-revalidate"
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for tab in ("Overview", "Staking", "History", "System"):
        page.get_by_role("tab", name=tab).click()
        expect(page.get_by_role("tabpanel", name=tab)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
        if tab == "System":
            panels = page.locator("#system-content > section")
            expect(panels).to_have_count(5)
            expect(panels.nth(2).get_by_role("heading")).to_have_text("System OK")
            expect(panels.nth(3).get_by_role("heading")).to_have_text("Service diagnostics OK")
            system_width = panels.nth(2).evaluate("node => node.getBoundingClientRect().width")
            service_width = panels.nth(3).evaluate("node => node.getBoundingClientRect().width")
            assert service_width >= system_width * 0.95
        if tab == "History":
            badge = page.locator("#history-indexing > h2 .badge")
            expect(badge).to_have_text("COMPLETE")
            bounds = badge.evaluate("e => { const r=e.getBoundingClientRect(); return {left:r.left, top:r.top}; }")
            heading = page.locator("#history-indexing > h2").bounding_box()
            assert heading is not None and bounds["left"] < heading["x"] + heading["width"] / 2
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"tab-{tab.lower()}-1366x768.png"), full_page=True)


def test_favicon_rasterizes_at_16_and_32_on_light_and_dark_tab_surfaces(page):
    wait_for_dashboard(page)
    favicon_url = page.url.rstrip("/") + "/favicon-v3.svg"
    page.set_content(f"""<!doctype html><meta charset="utf-8"><style>
      body{{margin:0;padding:24px;background:#d8dfe2;font:14px system-ui;color:#162019}}
      .chrome{{display:flex;align-items:center;gap:12px;padding:18px;margin:0 0 16px;border:1px solid #87918a}}
      .light{{background:#f4f6f7;color:#17221a}}.dark{{background:#111813;color:#e3eee6}}
      .tab{{display:flex;align-items:center;gap:8px;padding:7px 12px;border-radius:8px 8px 0 0}}
      .light .tab{{background:white}}.dark .tab{{background:#202b23}}
      .sizes{{display:flex;align-items:center;gap:18px;margin-left:auto}}
      .sizes img{{image-rendering:pixelated}}
    </style>
    <div class="chrome light"><div class="tab"><img class="tab-icon" width="16" height="16" src="{favicon_url}"><span>GhostNode Tools</span></div><div class="sizes"><img width="16" height="16" src="{favicon_url}"><img width="32" height="32" src="{favicon_url}"></div></div>
    <div class="chrome dark"><div class="tab"><img class="tab-icon" width="16" height="16" src="{favicon_url}"><span>GhostNode Tools</span></div><div class="sizes"><img width="16" height="16" src="{favicon_url}"><img width="32" height="32" src="{favicon_url}"></div></div>""")
    page.locator("img").first.evaluate("image => image.decode()")
    raster = page.evaluate("""async () => {
      const image = new Image(); image.src = '/favicon-v3.svg'; await image.decode();
      return [16, 32].map(size => {
        const canvas = document.createElement('canvas'); canvas.width = canvas.height = size;
        const context = canvas.getContext('2d', {willReadFrequently:true}); context.drawImage(image, 0, 0, size, size);
        const pixels = context.getImageData(0, 0, size, size).data;
        let visible = 0, minX=size, minY=size, maxX=-1, maxY=-1;
        for (let y=0;y<size;y++) for (let x=0;x<size;x++) if (pixels[(y*size+x)*4+3] > 0) {
          visible++; minX=Math.min(minX,x); minY=Math.min(minY,y); maxX=Math.max(maxX,x); maxY=Math.max(maxY,y);
        }
        return {size, visible, width:maxX-minX+1, height:maxY-minY+1, centerY:(minY+maxY)/2};
      });
    }""")
    assert [item["size"] for item in raster] == [16, 32]
    assert all(item["visible"] > item["size"] * 2 for item in raster)
    assert all(item["width"] >= item["size"] * 0.6 and item["height"] >= item["size"] * 0.65 for item in raster)
    assert all(abs(item["centerY"] - (item["size"] - 1) / 2) <= 1 for item in raster)
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(VISUAL_ARTIFACTS / "favicon-preview-light-dark-16-32.png"), full_page=True)


def test_reward_summary_label_values_align_without_overlap_on_desktop_and_mobile(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.get_by_role("tab", name="Staking").click()
    summary = page.locator("#staking-reward-summary")
    values = page.locator("#rewards-intelligence")
    expect(summary).to_be_visible()
    expect(values.locator("dt")).to_have_count(7)
    expect(values.locator("dd").nth(0)).to_have_text("0,00000001 GHOST")
    expect(values.locator("dt").nth(0)).to_have_text("Confirmed income")
    expect(values.locator("dd").last).to_contain_text("MATURED + COMPLETE")
    layout = values.evaluate("""dl => {
      const bounds = node => { const r=node.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom}; };
      const labels=[...dl.querySelectorAll('dt')], amounts=[...dl.querySelectorAll('dd')];
      const panel=dl.parentElement, panelStyle=getComputedStyle(panel);
      const available=panel.clientWidth-parseFloat(panelStyle.paddingLeft)-parseFloat(panelStyle.paddingRight);
      return {container:bounds(dl),available, rows:labels.map((label,index)=>({label:bounds(label),value:bounds(amounts[index]),align:getComputedStyle(amounts[index]).textAlign}))};
    }""")
    assert layout["container"]["right"] - layout["container"]["left"] >= layout["available"] * 0.99
    assert all(row["label"]["right"] <= row["value"]["left"] + 1 for row in layout["rows"])
    assert all(row["align"] == "right" for row in layout["rows"][:-1])
    assert all(a["label"]["top"] >= b["label"]["bottom"] - 1 for a,b in zip(layout["rows"][1:],layout["rows"]))
    values.scroll_into_view_if_needed()
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(VISUAL_ARTIFACTS / "staking-reward-summary-desktop-1366x768.png"), full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    mobile = values.evaluate("""dl => {
      const parent=dl.parentElement, style=getComputedStyle(parent);
      const available=parent.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
      return {width:dl.getBoundingClientRect().width,available,overflow:document.documentElement.scrollWidth>innerWidth};
    }""")
    assert mobile["width"] >= mobile["available"] * 0.99
    assert mobile["overflow"] is False
    page.screenshot(path=str(VISUAL_ARTIFACTS / "staking-reward-summary-mobile-390x844.png"), full_page=True)


def test_theme_contrast_meets_readable_thresholds(page):
    wait_for_dashboard(page)
    contrast = page.evaluate("""() => {
      const style=getComputedStyle(document.documentElement);
      const color=name=>style.getPropertyValue(name).trim();
      const luminance=value=>{
        const rgb=value.match(/[0-9a-f]{2}/gi).map(pair=>parseInt(pair,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
        return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
      };
      const ratio=(a,b)=>{const [high,low]=[luminance(a),luminance(b)].sort((x,y)=>y-x);return (high+.05)/(low+.05);};
      return {text:ratio(color('--text'),color('--panel')),muted:ratio(color('--muted'),color('--panel')),
        border:ratio(color('--line'),color('--panel')),focus:ratio(color('--mint'),color('--panel'))};
    }""")
    assert contrast["text"] >= 7
    assert contrast["muted"] >= 7
    assert contrast["border"] >= 3
    assert contrast["focus"] >= 3


def test_release_version_and_typography_are_consistent(page):
    wait_for_dashboard(page)
    expect(page.locator(".release-version")).to_have_text(f"v{__version__}")
    page.get_by_role("tab", name="Staking").click()
    fonts = page.evaluate("""() => ({
      body:getComputedStyle(document.body).fontFamily,
      tab:getComputedStyle(document.querySelector('.tab')).fontFamily,
      accounting:getComputedStyle(document.querySelector('#rewards-intelligence dd:last-of-type')).fontFamily
    })""")
    assert fonts["body"] == fonts["tab"] == fonts["accounting"]


def test_system_panels_are_balanced_and_activity_labels_stay_wide_on_desktop(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.get_by_role("tab", name="System").click()
    baseline = page.locator("#chain-baseline")
    expect(baseline.locator(".chain-baseline-details")).not_to_have_attribute("open", "")
    expect(baseline).to_contain_text("not the beginning of blockchain history")
    expect(baseline.get_by_text("synthetic-tip-hash", exact=True)).not_to_be_visible()
    observed = page.locator("#chain-monitoring-metrics")
    expect(observed.locator("h2")).to_contain_text("Observed chain activity")
    activity_width = observed.evaluate("node => node.getBoundingClientRect().width")
    history_width = page.locator("#chain-monitoring-state").evaluate("node => node.getBoundingClientRect().width")
    assert activity_width >= history_width * 0.95
    labels = page.locator("#chain-monitoring-metrics dt")
    metrics = labels.evaluate_all("nodes => nodes.map(node => ({text:node.textContent.trim(),height:node.getBoundingClientRect().height,line:parseFloat(getComputedStyle(node).lineHeight)}))")
    for label in ("Active chain", "Proof of Stake", "Wallet staking blocks", "Active blocks with TX count"):
        item = next(row for row in metrics if row["text"] == label)
        assert item["height"] <= item["line"] * 1.5
    collector = page.locator("#collector-health")
    details = page.locator("#collector-run-details")
    assert details.evaluate("node => node.getBoundingClientRect().width") >= collector.evaluate("node => node.getBoundingClientRect().width") * 0.95
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(VISUAL_ARTIFACTS / "system-layout-1366x768.png"), full_page=True)
    page.locator("#overview-intelligence-content").scroll_into_view_if_needed()
    page.screenshot(path=str(VISUAL_ARTIFACTS / "system-advanced-panels-1366x768.png"), full_page=True)


def test_chain_baseline_note_uses_full_mobile_width(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("tab", name="System").click()
    note = page.locator("#chain-baseline .chain-baseline-note")
    widths = note.evaluate("node => ({note:node.getBoundingClientRect().width, panel:node.parentElement.getBoundingClientRect().width})")
    assert widths["note"] >= widths["panel"] * 0.85
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(VISUAL_ARTIFACTS / "system-baseline-mobile-390x844.png"), full_page=True)


def test_unavailable_chain_activity_metrics_are_not_presented_as_ok(page, dashboard_server):
    wait_for_dashboard(page)
    chain = dashboard_server.state.responses["blocks"]
    chain["blocks"]["active_chain_blocks"] = None
    chain["blocks"]["pos_blocks"] = None
    chain["tx_completeness"]["complete_blocks"] = None
    page.get_by_role("button", name="Refresh").click()
    page.get_by_role("tab", name="System").click()
    activity = page.locator("#chain-monitoring-metrics")
    expect(activity.locator("h2 .badge")).to_have_text("PARTIAL")
    details = activity.locator("details.activity-diagnostics")
    expect(details).not_to_have_attribute("open", "")
    expect(details.locator("summary")).to_have_text("Advanced activity diagnostics")
    expect(activity.get_by_text("Active chain", exact=True)).not_to_be_visible()
    expect(activity.get_by_text("The node has not reported chain activity measurements for this interval.")).not_to_be_visible()
    expect(activity.get_by_text("3 optional activity measurements are not reported by this node.", exact=False)).not_to_be_visible()
    details.locator("summary").click()
    expect(details).to_contain_text("3 optional activity measurements are not reported by this node.")
    expect(details.locator("dl dt")).to_have_count(3)


def test_expanded_activity_diagnostics_do_not_clip_at_desktop_or_mobile_bottom(page, dashboard_server):
    chain = dashboard_server.state.responses["blocks"]
    for key in ("observed_blocks", "active_chain_blocks", "orphaned_blocks", "pos_blocks", "wallet_stake_blocks", "reorg_count"):
        chain["blocks"][key] = None
    chain["tx_completeness"].update({"percent": None, "complete_blocks": None, "incomplete_blocks": None})
    wait_for_dashboard(page)
    page.get_by_role("button", name="Refresh").click()
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for name, width, height in (("desktop", 1366, 768), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.get_by_role("tab", name="System").click()
        details = page.locator("#chain-monitoring-metrics details.activity-diagnostics")
        expect(details.locator("summary")).to_be_visible()
        details.locator("summary").click()
        expect(details).to_contain_text("9 optional activity measurements are not reported by this node.")
        last_value = details.locator("dd").last
        last_value.scroll_into_view_if_needed()
        bounds = last_value.evaluate("""node => {
          const box=node.getBoundingClientRect();
          const panel=document.querySelector('#panel-system').getBoundingClientRect();
          return {top:box.top,bottom:box.bottom,panelTop:panel.top,panelBottom:panel.bottom,viewport:innerHeight};
        }""")
        assert bounds["top"] >= bounds["panelTop"]
        assert bounds["bottom"] <= min(bounds["panelBottom"], bounds["viewport"]) + 1
        assert details.evaluate("node => node.scrollHeight >= node.clientHeight")
        if name == "desktop":
            assert page.evaluate("document.documentElement.scrollHeight === innerHeight")
        page.screenshot(path=str(VISUAL_ARTIFACTS / f"activity-diagnostics-expanded-{name}-{width}x{height}.png"), full_page=True)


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
    page.get_by_role("tab", name="Staking").click()
    expect(page.locator("#rewards-intelligence")).to_contain_text("0,00000001 GHOST")


def test_staking_and_financial_unavailable_states_never_look_verified(page, dashboard_server):
    wait_for_dashboard(page)
    staking = dashboard_server.state.snapshot["data"]["staking"]["data"]
    staking.update({"enabled": False, "staking": False, "cause": "disabled", "cause_description": "Staking is disabled"})
    page.get_by_role("button", name="Refresh").click()
    disabled = page.locator("#user-overview .metric").nth(0)
    expect(disabled.locator(".metric-value")).to_have_text("Disabled")
    expect(disabled).to_have_attribute("data-state", "WARN")

    staking.update({"enabled": True, "staking": False, "cause": "locked", "cause_description": "Wallet is locked"})
    page.get_by_role("button", name="Refresh").click()
    locked = page.locator("#user-overview .metric").nth(0)
    expect(locked.locator(".metric-value")).to_have_text("Locked")
    expect(locked).to_have_attribute("data-state", "WARN")

    staking.update({"enabled": None, "staking": None, "cause": None, "cause_description": None})
    dashboard_server.state.responses["overview"]["data"]["rewards"]["confirmed"] = None
    page.get_by_role("button", name="Refresh").click()
    unknown_staking = page.locator("#user-overview .metric").nth(0)
    unknown_income = page.locator("#user-overview .metric").nth(3)
    expect(unknown_staking.locator(".metric-value")).to_have_text("Unknown")
    expect(unknown_staking).to_have_attribute("data-state", "UNKNOWN")
    expect(unknown_income.locator(".metric-value")).to_have_text("Unavailable")
    expect(unknown_income).to_have_attribute("data-state", "UNKNOWN")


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
