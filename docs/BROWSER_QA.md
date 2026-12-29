# Dashboard Chromium browser QA

Browser tests run against a synthetic local HTTP server bound only to
`127.0.0.1`. The server renders the dashboard template and returns synthetic
status and Intelligence JSON. Tests never contact the production dashboard,
wallet RPC, Ghost Core, collector, or SQLite database.

Playwright is pinned to `1.66.1` in `requirements-browser.txt` and
hash-pinned in `requirements-browser.lock`. That version
pins the matching Playwright Chromium revision. Browser dependencies remain
separate from `requirements.lock` and the application runtime dependencies.
The supported browser environment is ARM64 Ubuntu 24.04 in GitHub Actions or a
disposable Debian 13/Ubuntu 24.04 ARM64 development environment. Never install
Chromium or its system libraries on a production node for this test suite.

## Local ARM64 run

Run these commands from a disposable ARM64 test checkout with Python 3.13:

```bash
python3.13 -m venv .venv-browser
. .venv-browser/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e . --no-deps
python -m pip install --require-hashes -r requirements-browser.lock
PLAYWRIGHT_BROWSERS_PATH="$PWD/.playwright-browsers" python -m playwright install --with-deps --only-shell chromium
PLAYWRIGHT_BROWSERS_PATH="$PWD/.playwright-browsers" python -m pytest -q tests/browser/test_dashboard_v4_playwright.py
GNT_QA_SKIP_BROWSER=1 python -m pytest -q
```

The install command downloads only Chromium's headless shell. Browser system
packages are installed only in the disposable test environment. Keep
`.playwright-browsers` and `test-results` out of commits. If the Playwright
Python package happens to be present but browser execution is intentionally
unavailable, `GNT_QA_SKIP_BROWSER=1 python -m pytest -q` skips only the browser
module; CI does not set this opt-out.

## GitHub Actions

`.github/workflows/ci.yml` runs on `ubuntu-24.04-arm`, installs the isolated
Playwright dependency, installs the pinned Chromium headless shell and system
packages in the ephemeral runner, runs the focused browser suite, performs a
deliberate tablist-regression probe, and then runs the full application pytest
suite with only the already completed browser module skipped. The browser suite
runs in its own pytest process so Playwright's synchronous event loop cannot
interfere with the existing AnyIO test runners. The job has a 20-minute limit
and a 30-second browser download connection timeout. Failure screenshots and
traces upload as a seven-day artifact named
`dashboard-playwright-visual-evidence`.

## Coverage

The suite covers desktop viewport-contained scrolling at 1920x1080, 1600x900
and 1366x768, natural mobile page scrolling, bounded tab-panel history scrolling,
accessible tab and tabpanel semantics,
arrow/Home/End keyboard interaction, visible focus, and alert visibility across
tabs. Synthetic rewards exercise incomplete/unverified warnings and exact
one-atomic-unit formatting. API cases cover each endpoint failing separately,
slow responses, `LOADING`, `STALE`, `UNAVAILABLE`, `EMPTY`, `PARTIAL`, recovery,
and request serialization. Manual refresh and range-filter request counts are
asserted. JavaScript console/page errors fail the test and produce a screenshot
and Playwright trace.

Each successful browser run also writes inspectable screenshots for the three
desktop Overview sizes, mobile Overview, and mobile History under
`test-results/visual-evidence/`. It writes a `metrics.json` report with the
synthetic rendered HTML, inline CSS/JavaScript sizes, request counts and
viewport measurements. CI uploads these with failure screenshots and traces
for seven days. The screenshot tests assert that all priority Overview metrics
fit inside the desktop viewport, the body does not scroll, mobile has no
horizontal overflow, and primary text remains at least 16 CSS pixels.

Visual regression coverage also checks Reward Summary label/value alignment,
normal-text contrast, consistent font stacks, displayed package version, wide
System activity and collector details, truthful partial states for missing
measurements, full-width chain-baseline context on mobile, and expanded
diagnostics at the bottom of desktop and mobile panels. The favicon test
rasterizes both the v0.3.5 favicon and proposed v4 mark at 16x16 and 32x32,
captures light/dark tab-scale side-by-side previews and individual raster
files, and verifies the new immutable `/favicon-v4.svg` URL is requested.
Visual acceptance runs compare all four tabs at 1920x1080, 1366x768 and mobile
390x844 against the exact `v0.3.5` template using synthetic API fixtures.
Contrast checks calculate WCAG ratios from rendered foreground/background
colors for primary text, muted labels, tab text, OK/WARN/ERROR badges, panel
borders and focus indicators; the measured values are saved in
`contrast-ratios.json`. Headless screenshots omit native browser chrome, so
the tab-scale preview and decoded favicon images are used to review the icon.

To verify that the accessibility assertion catches an intentional regression,
the CI job removes the tablist role from the test-served HTML and confirms that
the tab-navigation test fails. This mutation exists only in the local test
server and is never applied to the application template.

The visual-selection follow-up captures the exact v0.3.5 release baseline and
the proposed purple/neon-green dashboard for Overview, Staking, History, and
System at 1366x768 and 1920x1080. It also creates three local ghost favicon
concepts with actual 16x16 and 32x32 raster previews against light and dark tab
surfaces. The selected Signal SVG is the only concept served by the application;
the other two designs remain test-only fixtures for visual comparison. Raster
checks measure visible silhouette size, optical centering, and pixel-level
distinction between concepts. Palette checks assert requested
purple and neon-green tokens, minimum 1.35:1 panel-to-page and 1.3:1 card-to-
panel fill separation, and rendered text, status, active-tab, and border
contrast. The selected Signal favicon is checked as the document icon and
rasterized at 16x16 and 32x32. Screenshots are reviewed before visual
acceptance; this suite does not authorize release or production deployment.
