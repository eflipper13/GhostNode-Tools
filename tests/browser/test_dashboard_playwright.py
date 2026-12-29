"""Browser tests for GhostNode Tools v0.3.x dashboard (legacy).

These tests are for the v0.3.x tab-based dashboard and are skipped for v0.4.0.
See test_dashboard_v4_playwright.py for v0.4.0 tests.
"""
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

# Skip all legacy v0.3.x tests when the new v0.4.0 sidebar-based dashboard is in place.
# This check is template-based (not version-based) so it works regardless of which
# package version is installed in the virtual environment.
if ".sidebar" in TEMPLATE.read_text():
    pytest.skip("Legacy tab-based dashboard tests are not applicable to the v0.4.0 sidebar redesign. See test_dashboard_v4_playwright.py.", allow_module_level=True)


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
        css = rendered.split("<style>", 1)[1].rsplit("</style>", 1)[0].encode()
        js = rendered.split("<script>", 1)[1].rsplit("</script>", 1)[0].encode()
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
    base_url = page.url.rstrip("/")
    proposed = page.request.get(base_url + "/favicon-concept-3.svg")
    previous = page.request.get(base_url + "/favicon-v3.svg")
    assert proposed.status == previous.status == 200
    assert proposed.headers.get("content-type", "").startswith("image/svg+xml")
    assert proposed.headers.get("cache-control") == "no-cache, must-revalidate"
    assert proposed.text() != previous.text()
    assert 'stroke="#B59AFF"' in proposed.text() and 'stroke="#F1EEFA"' in proposed.text()
    assert 'fill="#B6FF00"' in proposed.text()
    expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/favicon-concept-3.svg")
    expect(page.locator(".release-version")).to_have_text(f"v{__version__}")
    expect(page.locator(".release-version")).to_have_attribute("aria-label", "Application version")
    old_asset = page.request.get(base_url + "/favicon.svg")
    assert old_asset.status == 200
    assert old_asset.headers.get("cache-control") == "no-cache, must-revalidate"
    assert old_asset.text() != proposed.text()
    page.evaluate("fetch('/favicon-concept-3.svg').then(response => response.arrayBuffer())")
    assert any(url.endswith("/favicon-concept-3.svg") for url in page.browser_urls)
    assert page.evaluate("parseFloat(getComputedStyle(document.body).fontSize)") >= 16
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for tab in ("Overview", "Staking", "History", "System"):
        page.get_by_role("tab", name=tab).click()
        expect(page.get_by_role("tabpanel", name=tab)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
        if tab == "System":
            panels = page.locator("#system-content > section")
            expect(panels).to_have_count(5)
            expect(panels.nth(2).get_by_role("heading")).to_have_text("System")
            expect(panels.nth(3).get_by_role("heading")).to_have_text("Service diagnostics")
            expect(panels.nth(2).locator(".badge")).to_have_count(0)
            expect(panels.nth(3).locator(".badge")).to_have_count(0)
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


def test_favicon_before_after_previews_rasterize_at_16_and_32_on_light_and_dark_surfaces(page):
    wait_for_dashboard(page)
    base_url = page.url.rstrip("/")
    before_url = base_url + "/favicon-v3.svg"
    after_url = base_url + "/favicon-concept-3.svg"
    page.set_content(f"""<!doctype html><meta charset="utf-8"><style>
      body{{margin:0;padding:24px;background:#d8dfe2;font:14px system-ui;color:#162019}}
      .surface{{padding:16px;margin:0 0 16px;border:1px solid #87918a}}
      .light{{background:#f4f6f7;color:#17221a}}.dark{{background:#111813;color:#e3eee6}}
      .row{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}
      .card{{min-width:0;padding:12px;border:1px solid #87918a}}
      .caption{{margin:0 0 8px;font-weight:700}}
      .tab{{display:flex;align-items:center;gap:8px;padding:7px 12px;margin-bottom:12px;border-radius:8px 8px 0 0}}
      .light .tab{{background:white}}.dark .tab{{background:#202b23}}
      .sizes{{display:flex;align-items:center;gap:18px}}
      .sizes img{{image-rendering:pixelated}}
    </style>
    <section class="surface light"><div class="row">
      <div class="card"><p class="caption">Before · v0.3.5 favicon</p><div class="tab"><img id="before-light-tab" width="16" height="16" src="{before_url}"><span>GhostNode Tools</span></div><div class="sizes"><img id="before-light-16" width="16" height="16" src="{before_url}"><img id="before-light-32" width="32" height="32" src="{before_url}"></div></div>
      <div class="card"><p class="caption">Selected · Concept 3 · Signal</p><div class="tab"><img id="after-light-tab" width="16" height="16" src="{after_url}"><span>GhostNode Tools</span></div><div class="sizes"><img id="after-light-16" width="16" height="16" src="{after_url}"><img id="after-light-32" width="32" height="32" src="{after_url}"></div></div>
    </div></section>
    <section class="surface dark"><div class="row">
      <div class="card"><p class="caption">Before · v0.3.5 favicon</p><div class="tab"><img id="before-dark-tab" width="16" height="16" src="{before_url}"><span>GhostNode Tools</span></div><div class="sizes"><img id="before-dark-16" width="16" height="16" src="{before_url}"><img id="before-dark-32" width="32" height="32" src="{before_url}"></div></div>
      <div class="card"><p class="caption">Selected · Concept 3 · Signal</p><div class="tab"><img id="after-dark-tab" width="16" height="16" src="{after_url}"><span>GhostNode Tools</span></div><div class="sizes"><img id="after-dark-16" width="16" height="16" src="{after_url}"><img id="after-dark-32" width="32" height="32" src="{after_url}"></div></div>
    </div></section>""")
    page.locator("img").first.evaluate("image => image.decode()")
    raster = page.evaluate("""async () => {
      const sample = async (url,size) => {
        const image = new Image(); image.src=url; await image.decode();
        const canvas=document.createElement('canvas'); canvas.width=canvas.height=size;
        const context=canvas.getContext('2d',{willReadFrequently:true}); context.drawImage(image,0,0,size,size);
        const pixels=context.getImageData(0,0,size,size).data;
        let visible=0,minX=size,minY=size,maxX=-1,maxY=-1,signature=0;
        for(let y=0;y<size;y++) for(let x=0;x<size;x++) {
          const offset=(y*size+x)*4;
          if(pixels[offset+3]>0){visible++;minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);signature=(signature+pixels[offset]*3+pixels[offset+1]*5+pixels[offset+2]*7+pixels[offset+3])%2147483647;}
        }
        return {size,visible,width:maxX-minX+1,height:maxY-minY+1,centerY:(minY+maxY)/2,signature};
      };
      return {before:await Promise.all([16,32].map(size=>sample('/favicon-v3.svg',size))),after:await Promise.all([16,32].map(size=>sample('/favicon-concept-3.svg',size)))};
    }""")
    assert [item["size"] for item in raster["after"]] == [16, 32]
    assert all(item["visible"] > item["size"] * 2 for item in raster["after"])
    assert all(item["width"] >= item["size"] * 0.7 and item["height"] >= item["size"] * 0.7 for item in raster["after"])
    assert all(abs(item["centerY"] - (item["size"] - 1) / 2) <= 1 for item in raster["after"]), raster["after"]
    assert all(before["signature"] != after["signature"] for before, after in zip(raster["before"], raster["after"]))
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        for size in (16, 32):
            page.locator(f"#before-{theme}-{size}").screenshot(path=str(VISUAL_ARTIFACTS / f"favicon-before-{theme}-{size}x{size}.png"))
            page.locator(f"#after-{theme}-{size}").screenshot(path=str(VISUAL_ARTIFACTS / f"favicon-after-{theme}-{size}x{size}.png"))
    page.screenshot(path=str(VISUAL_ARTIFACTS / "favicon-before-after-light-dark-16-32.png"), full_page=True)


def test_visual_acceptance_screenshots_before_and_after_all_tabs(page, dashboard_server):
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for phase, path in (("before", "/baseline/"), ("after", "/")):
        page.goto(dashboard_server.url + path, wait_until="domcontentloaded", timeout=5000)
        wait_for_dashboard(page)
        for width, height in ((1920, 1080), (1366, 768)):
            page.set_viewport_size({"width": width, "height": height})
            for tab in ("Overview", "Staking", "History", "System"):
                page.get_by_role("tab", name=tab).click()
                panel = page.get_by_role("tabpanel", name=tab)
                expect(panel).to_be_visible()
                assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if phase == "after" and tab == "Staking":
                    expect(page.locator("#rewards-intelligence dd").first).to_have_text("0,00000001 GHOST")
                page.screenshot(
                    path=str(VISUAL_ARTIFACTS / f"{phase}-{tab.lower()}-{width}x{height}.png"),
                    full_page=True,
                )


def test_three_ghost_favicon_concepts_are_distinct_centered_and_readable(page, dashboard_server):
    wait_for_dashboard(page)
    base_url = dashboard_server.url
    links = [f"{base_url}/favicon-concept-{concept}.svg" for concept in (1, 2, 3)]
    names = ("Silhouette", "Pixel", "Signal")
    def render_cards(surface):
        return "".join(
            f'<article class="card"><h2>Concept {index} · {name}</h2>'
            f'<div class="tab"><img width="16" height="16" src="{url}"><span>GhostNode Tools</span></div>'
            f'<div class="sizes"><figure><img id="{surface}-concept-{index}-16" width="16" height="16" src="{url}"><figcaption>16 × 16</figcaption></figure>'
            f'<figure><img id="{surface}-concept-{index}-32" width="32" height="32" src="{url}"><figcaption>32 × 32</figcaption></figure></div></article>'
            for index, (name, url) in enumerate(zip(names, links), start=1)
        )
    page.set_content(f"""<!doctype html><meta charset="utf-8"><style>
      *{{box-sizing:border-box}}body{{margin:0;padding:24px;background:#d9d8df;color:#1b1924;font:15px system-ui}}
      .surface{{padding:16px;margin:0 0 16px;border:1px solid #827c8e}}.light{{background:#F1F0F5}}
      .dark{{background:#101019;color:#F1EEFA}}.cards{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}
      .card{{min-width:0;padding:14px;border:1px solid #72648F;background:rgba(127,114,158,.08)}}
      h2{{font-size:15px;margin:0 0 12px}}.tab{{display:flex;align-items:center;gap:8px;padding:8px 10px;margin-bottom:12px;border-radius:6px}}
      .light .tab{{background:white;color:#1b1924}}.dark .tab{{background:#242331;color:#F1EEFA}}
      .sizes{{display:flex;align-items:flex-end;gap:20px}}figure{{margin:0;display:grid;justify-items:center;gap:6px}}
      figcaption{{font:11px ui-monospace,monospace;color:#BEB6D0}}.light figcaption{{color:#514a5e}}
    </style><section class="surface light"><div class="cards">{render_cards("light")}</div></section>
    <section class="surface dark"><div class="cards">{render_cards("dark")}</div></section>""")
    page.evaluate("Promise.all([...document.images].map(image => image.decode()))")
    measurements = page.evaluate("""async () => {
      const sample = async (concept,size) => {
        const image = new Image(); image.src = `/favicon-concept-${concept}.svg`; await image.decode();
        const canvas = document.createElement('canvas'); canvas.width = canvas.height = size;
        const context = canvas.getContext('2d',{willReadFrequently:true}); context.drawImage(image,0,0,size,size);
        const pixels = context.getImageData(0,0,size,size).data;
        let visible=0,minX=size,minY=size,maxX=-1,maxY=-1,signature=0;
        for(let y=0;y<size;y++) for(let x=0;x<size;x++) {
          const offset=(y*size+x)*4;
          if(pixels[offset+3]>16){visible++;minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);signature=(signature+pixels[offset]*3+pixels[offset+1]*5+pixels[offset+2]*7+pixels[offset+3])%2147483647;}
        }
        return {size,visible,width:maxX-minX+1,height:maxY-minY+1,centerX:(minX+maxX)/2,centerY:(minY+maxY)/2,signature};
      };
      const result={};
      for(const concept of [1,2,3]) result[concept]=await Promise.all([16,32].map(size=>sample(concept,size)));
      return result;
    }""")
    for size_index, size in enumerate((16, 32)):
        samples = [measurements[str(concept)][size_index] for concept in (1, 2, 3)]
        assert all(item["visible"] > size * size * 0.25 for item in samples)
        assert all(item["width"] >= size * 0.7 and item["height"] >= size * 0.7 for item in samples)
        assert all(abs(item["centerX"] - (size - 1) / 2) <= 1 for item in samples)
        assert all(abs(item["centerY"] - (size - 1) / 2) <= 1 for item in samples), samples
        assert len({item["signature"] for item in samples}) == 3
    assert all(url.startswith(base_url) for url in page.browser_urls)
    for concept in (1, 2, 3):
        for size in (16, 32):
            page.locator(f"#light-concept-{concept}-{size}").screenshot(
                path=str(VISUAL_ARTIFACTS / f"favicon-concept-{concept}-light-{size}x{size}.png")
            )
            page.locator(f"#dark-concept-{concept}-{size}").screenshot(
                path=str(VISUAL_ARTIFACTS / f"favicon-concept-{concept}-dark-{size}x{size}.png")
            )
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (VISUAL_ARTIFACTS / "favicon-concept-raster-metrics.json").write_text(
        json.dumps(measurements, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    page.screenshot(path=str(VISUAL_ARTIFACTS / "favicon-concepts-light-dark-16-32.png"), full_page=True)


def test_purple_neon_palette_separates_surfaces_and_statuses(page):
    wait_for_dashboard(page)
    page.get_by_role("tab", name="Overview").click()
    values = page.evaluate("""() => {
      const root=getComputedStyle(document.documentElement);
      const color=name=>root.getPropertyValue(name).trim().toUpperCase();
      const pageColor=getComputedStyle(document.body).backgroundColor;
      const mainPanel=getComputedStyle(document.querySelector('.overview-primary')).backgroundColor;
      const card=getComputedStyle(document.querySelector('.metric')).backgroundColor;
      const border=getComputedStyle(document.querySelector('.metric')).borderTopColor;
      const active=getComputedStyle(document.querySelector('.tab[aria-selected="true"]'));
      const healthy=getComputedStyle(document.querySelector('.metric-value.emphasis')).color;
      const luminance=color=>{
        const rgb=color.startsWith('#')?[1,3,5].map(i=>parseInt(color.slice(i,i+2),16)/255):color.match(/[0-9.]+/g).slice(0,3).map(Number).map(v=>v/255);
        const linear=rgb.map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
        return .2126*linear[0]+.7152*linear[1]+.0722*linear[2];
      };
      const ratio=(a,b)=>{const [hi,lo]=[luminance(a),luminance(b)].sort((x,y)=>y-x);return Number(((hi+.05)/(lo+.05)).toFixed(2));};
      return {
        palette:{background:color('--bg'),panel:color('--panel'),raised:color('--raised'),line:color('--line'),purple:color('--purple'),active:color('--active'),healthy:color('--mint'),text:color('--text'),muted:color('--muted')},
        rendered:{pageColor,mainPanel,card,border,activeTabBackground:active.backgroundColor,activeTabText:active.color,healthy},
        ratios:{primaryTextOnPanel:ratio(getComputedStyle(document.body).color,mainPanel),mutedLabelOnRaised:ratio(getComputedStyle(document.querySelector('.metric-label')).color,card),healthyValue:ratio(healthy,card),activeTabText:ratio(active.color,active.backgroundColor),panelBorder:ratio(border,card),raisedToPanel:ratio(card,mainPanel),panelToPage:ratio(mainPanel,pageColor)}
      };
    }""")
    expected = {"background":"#070810","panel":"#2B273B","raised":"#423C5C","line":"#71658B","purple":"#B59AFF","active":"#493479","healthy":"#B6FF00","text":"#F1EEFA","muted":"#BEB6D0"}
    assert values["palette"] == expected
    assert values["rendered"]["healthy"] == "rgb(182, 255, 0)"
    assert values["ratios"]["primaryTextOnPanel"] >= 4.5
    assert values["ratios"]["mutedLabelOnRaised"] >= 4.5
    assert values["ratios"]["healthyValue"] >= 4.5
    assert values["ratios"]["activeTabText"] >= 4.5
    assert values["ratios"]["panelBorder"] >= 3
    assert values["ratios"]["panelToPage"] >= 1.35
    assert values["ratios"]["raisedToPanel"] >= 1.3
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (VISUAL_ARTIFACTS / "purple-neon-surface-measurements.json").write_text(
        json.dumps(values, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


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


def test_theme_contrast_meets_wcag_aa_for_actual_text_status_and_boundaries(page, dashboard_server):
    measurements = {}
    for phase, path in (("before", "/baseline/"), ("after", "/")):
        page.goto(dashboard_server.url + path, wait_until="domcontentloaded", timeout=5000)
        wait_for_dashboard(page)
        page.get_by_role("tab", name="Staking").click()
        measurements[phase] = page.evaluate("""() => {
          const luminance=color=>{
            const values=color.startsWith('#')
              ? [1,3,5].map(index=>parseInt(color.slice(index,index+2),16)/255)
              : color.match(/[0-9.]+/g).slice(0,3).map(Number).map(value=>value/255);
            const linear=values.map(value=>value<=.04045?value/12.92:((value+.055)/1.055)**2.4);
            return .2126*linear[0]+.7152*linear[1]+.0722*linear[2];
          };
          const ratio=(foreground,background)=>{
            const [high,low]=[luminance(foreground),luminance(background)].sort((a,b)=>b-a);
            return Number(((high+.05)/(low+.05)).toFixed(2));
          };
          const style=node=>getComputedStyle(node);
          const body=style(document.body);
          const card=style(document.querySelector('#staking-reward-summary'));
          const label=style(document.querySelector('#staking-reward-summary dt'));
          const active=style(document.querySelector('.tab[aria-selected="true"]'));
          const root=style(document.documentElement);
          const metric=document.querySelector('.metric');
          const metricStyle=style(metric);
          const borderColor=metricStyle.borderTopColor;
          const states={};
          for(const state of ['OK','WARN','ERROR']){
            const badge=document.createElement('span'); badge.className=`badge ${state}`; badge.textContent=state;
            document.body.appendChild(badge); const badgeStyle=style(badge);
            states[state]=ratio(badgeStyle.color,badgeStyle.backgroundColor); badge.remove();
          }
          return {
            primaryTextOnBody:ratio(body.color,body.backgroundColor),
            primaryTextOnPanel:ratio(body.color,card.backgroundColor),
            mutedLabelOnPanel:ratio(label.color,card.backgroundColor),
            activeTabText:ratio(active.color,active.backgroundColor),
            okStatusText:states.OK,warnStatusText:states.WARN,errorStatusText:states.ERROR,
            panelBorderAgainstPanel:ratio(borderColor,metricStyle.backgroundColor),
            panelBorderAgainstPage:ratio(borderColor,body.backgroundColor),
            panelAgainstPage:ratio(card.backgroundColor,body.backgroundColor),
            raisedAgainstPanel:ratio(metricStyle.backgroundColor,card.backgroundColor),
            focusAgainstActive:ratio(root.getPropertyValue('--purple').trim()||root.getPropertyValue('--mint').trim(),active.backgroundColor)
          };
        }""")
    before=measurements["before"]
    after=measurements["after"]
    for key in ("primaryTextOnBody","primaryTextOnPanel","mutedLabelOnPanel","activeTabText","okStatusText","warnStatusText","errorStatusText"):
        assert after[key] >= 4.5, f"{key} contrast {after[key]}:1 is below WCAG AA"
    assert after["panelBorderAgainstPanel"] >= 3
    assert after["panelBorderAgainstPage"] >= 3
    assert after["focusAgainstActive"] >= 3
    assert after["panelAgainstPage"] >= 1.35
    assert after["raisedAgainstPanel"] >= 1.3
    VISUAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (VISUAL_ARTIFACTS / "contrast-ratios.json").write_text(json.dumps(measurements, indent=2, sort_keys=True) + "\n")
    print("GNT_UX06_CONTRAST=" + json.dumps(measurements, sort_keys=True))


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
        (123456789012345, "1\u202f234\u202f567,89012345 GHOST"),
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
    dashboard_server.state.delays["rewards"] = 2.0
    page.goto(dashboard_server.url, wait_until="domcontentloaded", timeout=5000)
    page.get_by_role("tab", name="History").click()
    expect(page.locator("#reward-history .panel-state-note.loading")).to_be_visible(timeout=2000)
    expect(page.locator("#performance-history > h2 .badge")).to_have_text("OK", timeout=2000)
    expect(page.locator("#chain-history > h2 .badge")).to_have_text("OK", timeout=2000)
    expect(page.locator("#reward-history > h2 .badge")).to_have_text("OK", timeout=6000)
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


def test_chain_counts_render_from_real_backend_on_synthetic_database(page, dashboard_server, tmp_path):
    from ghostnode.intelligence.db import IntelligenceDB
    from ghostnode.intelligence.views import blocks

    path = tmp_path / "browser-chain.sqlite3"
    with IntelligenceDB(path) as db:
        db.save_block({"hash": "b1", "height": 1, "tx": [{"txid": "p"}]}, "main", True, "p")
        db.rebuild_validation_counters("main")
    real_response = blocks(path)
    assert real_response["blocks"]["observed_blocks"] == 1
    dashboard_server.state.responses["blocks"] = real_response
    page.reload()
    wait_for_dashboard(page)
    page.get_by_role("tab", name="Overview").click()
    expect(page.locator("#chain-monitoring-metrics")).to_contain_text("Observed")
    expect(page.locator("#chain-monitoring-metrics")).to_contain_text("1")


@pytest.mark.parametrize("width,height", ((1440, 900), (1024, 768), (390, 844)))
def test_metric_values_stay_on_one_line_at_desktop_and_mobile_widths(page, width, height):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": width, "height": height})
    page.get_by_role("tab", name="Overview").click()
    values = page.locator("#user-overview .metric-value")
    expect(values).to_have_count(4)
    rows = values.evaluate_all("""nodes => nodes.map(node => ({
      text: node.textContent,
      height: node.getBoundingClientRect().height,
      lineHeight: parseFloat(getComputedStyle(node).lineHeight),
      fontSize: parseFloat(getComputedStyle(node).fontSize),
      scrollWidth: node.scrollWidth,
      clientWidth: node.clientWidth
    }))""")
    assert rows
    for row in rows:
        assert row["height"] <= row["lineHeight"] * 1.5, rows
        assert row["scrollWidth"] <= row["clientWidth"] + 1, rows
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_charts_fill_their_quarter_and_label_min_max_and_current(page, dashboard_server):
    wait_for_dashboard(page)
    series = dashboard_server.state.responses["performance"]["series"]
    series["network_weight"] = [{"value": 9000000000 + index} for index in range(5)]
    series["difficulty"] = [{"value": 1.25 + index} for index in range(5)]
    series["expected_time"] = [{"value": 3600 * (index + 1)} for index in range(5)]
    series["cumulative_confirmed_rewards"] = [{"value_atomic": index} for index in range(5)]
    page.set_viewport_size({"width": 1440, "height": 900})
    page.get_by_role("tab", name="History").click()
    page.get_by_role("button", name="Refresh").click()
    expect(page.locator(".chart-stats").first).to_contain_text("Current: 9\u202f000\u202f000\u202f004")
    expect(page.locator("#performance-history")).to_be_attached()
    charts = page.locator(".chart svg")
    expect(charts).to_have_count(4)
    geometry = charts.evaluate_all("""nodes => nodes.map(svg => {
      const path = svg.querySelector('path');
      const svgRect = svg.getBoundingClientRect();
      const pathRect = path.getBoundingClientRect();
      return {
        svgWidth: svgRect.width,
        pathWidth: pathRect.width,
        preserveAspectRatio: svg.getAttribute('preserveAspectRatio'),
        vectorEffect: path.getAttribute('vector-effect'),
        ariaLabel: svg.getAttribute('aria-label'),
        role: svg.getAttribute('role')
      };
    })""")
    for chart in geometry:
        assert chart["preserveAspectRatio"] == "none"
        assert chart["vectorEffect"] == "non-scaling-stroke"
        assert chart["role"] == "img"
        assert "minimum" in chart["ariaLabel"] and "maximum" in chart["ariaLabel"] and "current" in chart["ariaLabel"]
        assert chart["pathWidth"] >= chart["svgWidth"] * 0.9, chart
    stats = page.locator(".chart-stats")
    expect(stats).to_have_count(4)
    expect(stats.first).to_contain_text("Min:")
    expect(stats.first).to_contain_text("Max:")
    expect(stats.first).to_contain_text("Current:")


def test_desktop_tabs_are_40px_and_visible_text_is_at_least_12px(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1440, "height": 900})
    page.get_by_role("tab", name="Overview").click()
    heights = page.get_by_role("tab").evaluate_all("nodes => nodes.map(node => node.getBoundingClientRect().height)")
    assert heights and all(height >= 40 for height in heights)
    min_font_size = page.evaluate("""() => {
      let minimum = Infinity;
      for (const element of document.querySelectorAll('*')) {
        const rect = element.getBoundingClientRect();
        if (!rect.width || !rect.height) continue;
        const style = getComputedStyle(element);
        if (style.display === 'none' || style.visibility === 'hidden') continue;
        const text = [...element.childNodes].filter(node => node.nodeType === 3).map(node => node.textContent.trim()).join(' ');
        if (!text) continue;
        minimum = Math.min(minimum, parseFloat(style.fontSize));
      }
      return minimum;
    }""")
    assert min_font_size >= 12


@pytest.mark.parametrize("width,height", ((1920, 1080), (1440, 900), (1366, 768), (1024, 768)))
def test_long_metric_values_stay_on_one_line_and_node_summary_renders(page, dashboard_server, width, height):
    wait_for_dashboard(page)
    staking = dashboard_server.state.snapshot["data"]["staking"]["data"]
    staking.update({"expected_time": 12 * 86400, "wallet_weight": "123456789012345"})
    page.set_viewport_size({"width": width, "height": height})
    page.get_by_role("tab", name="Overview").click()
    page.get_by_role("button", name="Refresh").click()
    expect(page.locator("#connection")).to_have_text("API connected", timeout=7000)
    rows = page.locator("#user-overview .metric-value").evaluate_all("""nodes => nodes.map(node => ({
      height: node.getBoundingClientRect().height,
      lineHeight: parseFloat(getComputedStyle(node).lineHeight),
      scrollWidth: node.scrollWidth,
      clientWidth: node.clientWidth
    }))""")
    assert rows
    for row in rows:
        assert row["height"] <= row["lineHeight"] * 1.5, rows
        assert row["scrollWidth"] <= row["clientWidth"] + 1, rows
    summary = page.locator("#node-summary")
    expect(summary).to_be_visible()
    expect(summary).to_contain_text("Block height")
    expect(summary).to_contain_text("1 200")
    expect(summary).to_contain_text("Peers")
    expect(summary).to_contain_text("Uptime")
    expect(summary).to_contain_text("CPU")
    expect(summary).to_contain_text("12.50%")


def test_overview_proportions_at_1920(page):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.get_by_role("tab", name="Overview").click()
    geometry = page.evaluate("""() => {
      const rect = (node) => { const r = node.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height, bottom: r.bottom}; };
      return {
        cards: [...document.querySelectorAll('#user-overview .metric')].map(rect),
        primary: rect(document.querySelector('.overview-primary')),
        status: rect(document.querySelector('#user-status')),
        node: rect(document.querySelector('#node-summary')),
        health: [...document.querySelectorAll('#user-status .health-item')].map(rect),
        panel: rect(document.querySelector('#panel-overview')),
        single: [...document.querySelectorAll('#user-overview .metric-value')].every(node =>
          node.getBoundingClientRect().height <= parseFloat(getComputedStyle(node).lineHeight) * 1.5 &&
          node.scrollWidth <= node.clientWidth + 1),
      };
    }""")
    cards = geometry["cards"]
    assert len(cards) == 4
    assert all(180 <= card["h"] <= 240 for card in cards), cards
    assert geometry["primary"]["h"] <= 560
    assert geometry["primary"]["bottom"] <= 1080
    # 2x2 KPI grid on the left, status/node column on the right.
    assert cards[1]["x"] > cards[0]["x"] + 100
    assert cards[2]["y"] > cards[0]["y"] + 100
    assert abs(cards[2]["x"] - cards[0]["x"]) < 5
    assert geometry["status"]["x"] >= cards[0]["x"] + cards[0]["w"] - 5
    assert geometry["node"]["y"] > geometry["status"]["y"]
    assert geometry["health"][1]["x"] > geometry["health"][0]["x"] + 100
    assert geometry["single"] is True
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")


def test_background_refresh_pauses_while_page_hidden(page, dashboard_server):
    wait_for_dashboard(page)
    with dashboard_server.state.lock:
        initial = dict(dashboard_server.state.counts)
    page.evaluate("""() => {
      Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    try:
        page.evaluate("refreshData()")
        page.wait_for_timeout(700)
        with dashboard_server.state.lock:
            assert dashboard_server.state.counts == initial
    finally:
        page.evaluate("""() => {
          Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
    wait_for_counts(dashboard_server.state, {name: count + 1 for name, count in initial.items()})


@pytest.mark.parametrize("width,height", ((390, 844), (360, 640)))
def test_mobile_health_and_node_strips_are_two_column_without_wrapping(page, width, height):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": width, "height": height})
    page.get_by_role("tab", name="Overview").click()
    geometry = page.evaluate("""() => {
      const rects = (selector) => [...document.querySelectorAll(selector)].map(node => {
        const r = node.getBoundingClientRect();
        return {x: r.x, y: r.y, w: r.width, h: r.height};
      });
      const singleLine = (selector) => [...document.querySelectorAll(selector)].every(node => {
        const style = getComputedStyle(node);
        const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.45;
        return node.getBoundingClientRect().height <= lineHeight * 1.5 && node.scrollWidth <= node.clientWidth + 1;
      });
      return {
        health: rects('#user-status .health-item'),
        node: rects('#node-summary .node-item'),
        healthValuesSingle: singleLine('#user-status .health-value'),
        nodeValuesSingle: singleLine('#node-summary .node-value'),
        tabsFit: [...document.querySelectorAll('[role="tab"]')].every(node => node.scrollWidth <= node.clientWidth + 1),
        primaryH: document.querySelector('.overview-primary').getBoundingClientRect().height,
        overflowX: document.documentElement.scrollWidth - innerWidth,
      };
    }""")
    assert len(geometry["health"]) == 4 and len(geometry["node"]) == 4
    assert geometry["health"][1]["x"] > geometry["health"][0]["x"] + 50
    assert geometry["health"][2]["y"] > geometry["health"][0]["y"] + 20
    assert geometry["node"][1]["x"] > geometry["node"][0]["x"] + 50
    assert geometry["node"][2]["y"] > geometry["node"][0]["y"] + 20
    assert geometry["healthValuesSingle"] is True
    assert geometry["nodeValuesSingle"] is True
    assert geometry["tabsFit"] is True
    assert geometry["primaryH"] <= 950
    assert geometry["overflowX"] <= 0


@pytest.mark.parametrize("width,height", ((390, 844), (360, 640)))
def test_mobile_overview_has_no_metric_captions_and_stays_compact(page, width, height):
    wait_for_dashboard(page)
    page.set_viewport_size({"width": width, "height": height})
    page.get_by_role("tab", name="Overview").click()
    expect(page.locator("#user-overview .metric-caption")).to_have_count(0)
    expect(page.locator("#user-overview .metric")).to_have_count(4)
    geometry = page.evaluate("""() => ({
      primaryH: document.querySelector('.overview-primary').getBoundingClientRect().height,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      single: [...document.querySelectorAll('#user-overview .metric-value')].every(node =>
        node.getBoundingClientRect().height <= parseFloat(getComputedStyle(node).lineHeight) * 1.5 &&
        node.scrollWidth <= node.clientWidth + 1),
    })""")
    assert geometry["primaryH"] <= 720
    assert geometry["single"] is True
    assert geometry["overflowX"] <= 0
