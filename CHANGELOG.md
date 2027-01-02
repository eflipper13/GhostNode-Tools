# Changelog

## Unreleased

## 0.4.13

- Extend the tracked-file scanner from secrets to personal identifiers:
  operator hostname/username, email addresses, tailnet and LAN
  addresses, home-directory paths, wallet addresses and real chain
  identifiers (64-hex block hashes/txids outside the hash-pinned
  lockfiles; synthetic repeating-unit fixture ids stay allowed).
  The scanner gains a `--staged` mode, wired as pre-commit hooks
  (`.pre-commit-config.yaml` and `.githooks/pre-commit`) so leaks are
  rejected before commit; CI re-runs it over the whole tracked tree.
- Remove real chain identifiers from test fixtures and probe-script
  defaults: fixtures now use synthetic ids and the RPC probe scripts
  require their block/txid inputs from the environment.
- No API schema, database, RPC, or reward-accounting changes.

## 0.4.12

- Audit the hash-locked dependencies for known vulnerabilities with
  pip-audit in CI on every push and pull request, plus a weekly scheduled
  run so advisories published without a commit are still caught.
- Refuse a dashboard token file that is accessible to group or other
  users: no token is loaded and there is no environment fallback, so LAN
  modes fail closed until the file permissions are fixed (e.g. `chmod 600`).
- Remove the legacy unpinned `requirements.txt`; `requirements.lock`
  (exact pins with SHA-256 hashes) is the only supported dependency list.
- No API schema, database, RPC, or reward-accounting changes.

## 0.4.11

- Replace the sidebar hexagon with a ghost mark and redraw the favicon
  as a filled ghost on the purple tile, readable at tab size. Give the
  Staking navigation a stacked-coins icon and System a CPU icon, on
  desktop and mobile.
- Make the eight-decimal GHOST fraction easier to read: larger
  fractional digits with tabular numerals and letter spacing, in the
  wallet balance, reward history and every other amount. Full
  precision and accounting are unchanged.
- Show the full block hash in Chain History with wrapping monospace
  formatting and a copy button, instead of a truncated prefix.
- Label recovered-history reward sources in plain language instead of
  the raw `history_recovery:...` RPC string.

## 0.4.10

- Show GHOST rewards and balances at full eight-decimal precision in
  the dashboard (staking weight, confirmed income, wallet balance,
  reward summary, reward history, network and performance weights),
  with a smaller fractional part so long amounts do not break cards
  on desktop or mobile. Accounting and stored values are unchanged.
- Replace the single reward progress bar with two labelled bars: time
  since the last reward relative to the expected interval (capped at
  100%, amber past the average) and the Poisson statistical chance
  that a reward was due, explicitly not a countdown.

## 0.4.9

- Fix visual audit findings: reward progress percent no longer overlaps
  its label on desktop; reward history table fits mobile (optional
  columns hidden, dates do not wrap, always-empty Block Reward column
  removed); Overview and System CPU use the same value and format.
- Unify number formatting to pl-PL (decimal comma), cap GHOST amounts
  at four decimal places in the UI, show human-readable status labels
  instead of raw enums, hide redundant OK badges, keep card badges in
  the top-right corner on mobile, add bottom clearance above the
  mobile navigation, and show data freshness in the mobile header.
- Network ping summary now includes `median_ms`; the dashboard shows
  min / median / max. No database, RPC, or reward-accounting changes.

## 0.4.8

- Make inactive navigation icons visible on desktop and mobile:
  SVG icons now inherit `currentColor` instead of the default black
  fill that nearly disappeared on the dark sidebar.
- Select `last_matured_time` by parsed instant (timezone-aware)
  instead of string comparison; confirmed reward accounting is
  unchanged and malformed timestamps are ignored for this
  display-only field.
- Strengthen panel and separator borders (higher alpha on the same
  palette) so surfaces separate more clearly on weaker displays.
- No API schema, database, RPC, or reward-accounting changes.

## 0.4.7

- Fix the reward progress bar: it now shows the Poisson
  probability that a reward was due within the elapsed time
  (1 − exp(−elapsed/expected)) instead of a linear ratio clamped
  at 100%, and the label shows the real time since the last reward
  instead of repeating the expected interval.
- Show Ghost Core version (read from `status.data.network`) instead
  of `N/A`, and round sync progress to 100% when essentially
  complete (≥99.995%).
- Sample host CPU utilization over 1s instead of 0.1s so momentary
  idle slices no longer show as a flat 0.0%.
- Remove the decorative green dots from status labels, metric
  subtexts, and badges; the single API connection indicator remains.
- No API schema, database, RPC, or reward-accounting changes.

## 0.4.6

- Shorten the mobile bottom navigation bar (smaller icons and
  padding, about 56px tall while keeping 44px touch targets) so it
  no longer covers the bottom of the Overview panel; the content
  bottom clearance matches the new bar height.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.5

- Give the single-screen mobile Overview a small safety margin
  (tighter bottom padding and grid gap) so it fits without any
  scrolling at 390x844 on real data as well as synthetic fixtures.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.4

- Fix Collector and Database rows stuck on "Unknown": the Overview
  read them from the wrong payload level; the system badge now also
  reflects the real state ("Attention needed" when degraded).
- Fit the Overview on one screen without scrolling on phones and
  short desktop windows: compact header outside the scroller
  (`100dvh`), two-column metric cards and tighter spacing on mobile,
  compact desktop layout below 980px height.
- Remove the corner icons and captions from the Active Staking
  Weight and Confirmed Income cards, and add thematic icons to the
  Overview, Staking, and System section headings.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.3

- Fix phone layout: collapse the 240px sidebar grid column below
  1024px (content previously occupied only the left ~250px), keep the
  API status visible in the header on mobile, and ensure 44px touch
  targets with safe-area padding on the bottom navigation.
- Accessibility: visible `:focus-visible` outlines, labelled region
  panels, no infinite or replayed animations, and transitions limited
  to background, border, color, and transform.
- Escape endpoint strings interpolated into the reward and chain
  history tables so they render as text, never markup.
- Migrate key legacy browser assertions (contrast, stale-on-failure,
  silent refresh, favicon, atomic amounts) to the v4 suite and delete
  the legacy browser module.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.2

- Fix unit labels rendered below 12px on some panels: generated GHOST
  unit spans no longer carry an inline 0.7em size that overrode the
  12px floor from the `.unit` class.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.1

- Fix long Overview values overflowing or wrapping on phones: cap the
  hero expected-time value at 14px and metric values at 13px on narrow
  screens, and never render unit labels below 12px.
- No API, database schema, RPC, or reward-accounting changes.

## 0.4.0

- Complete dashboard redesign with modern sidebar navigation for desktop and bottom navigation for mobile.
- New layout: hero panel with staking status and reward progress bar, metric cards with icons, system status table.
- Four dedicated panels: Overview, Staking (configuration, probabilities, reward summary), History (performance, reward history table), System (blockchain, network, host, service diagnostics).
- Progress bar for expected reward time (purple-to-green gradient).
- API status badge with connection indicator in sidebar (desktop) and header (mobile).
- Responsive breakpoints: Full HD (sidebar + 2-column grid), Desktop (sidebar + adaptive), Tablet/Mobile (bottom nav + single column).
- Dark purple theme with neon-green accents, glassmorphism effects, hover animations.
- Auto-refresh with visibility-aware pausing (pauses when tab is hidden).
- All intelligence API endpoints integrated for real-time data.
- Breaking UI change: tab-based navigation replaced with sidebar/bottom-nav.

## 0.3.20

- Remove the caption lines under Overview KPI values; cards now show
  only the label and the value.
- Fit the full Overview on one phone screen without scrolling at
  390x844: compact KPI cards (68px min-height on phones), hidden section
  kicker, and tighter health/node tile spacing at <=520px, while keeping
  44px touch targets, 12px minimum text, and single-line values at
  360px wide.
- Document the GitHub workflow (branch, PR, CI, merge, release archive,
  production deployment, V1-V6 verification, rollback) in
  `docs/GITHUB_WORKFLOW.md`, linked from `CONTRIBUTING.md`.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.19

- Polish the dashboard with premium dark surfaces: layered gradients,
  softer derived borders, depth shadows, and micro-animations on
  controls and status dots.
- Make the slow-endpoint browser test timing robust on slower hosts.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.18

- Fix CodeQL findings: the read-only network proposal endpoint now returns
  controlled validation messages without exception text, and the browser QA
  test extracts rendered CSS/JS using literal boundaries instead of an HTML
  tag regexp.
- No database schema, RPC, or reward-accounting changes.

## 0.3.17

- Full HD polish: on very wide screens (>=1680px) Overview KPI cards grow
  to ~200px with larger metric values (up to 2rem), a 28px title, 20px
  section headings and 13px health/node labels, while keeping every
  value on one line and the panel compact.
- Mobile portrait polish: at <=520px the health and node-summary strips
  become compact two-column vertical chips (label above value) instead
  of eight full-width rows, making Overview noticeably shorter on
  phones; tab padding is tightened so all tab labels fit at 360px.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.16

- Fix Overview proportions on wide desktop screens: KPI cards no longer
  stretch to the full panel height. At 1200px and above, Overview uses a
  two-column hero layout — a 2x2 grid of KPI cards on the left and the
  health and node-summary tiles stacked on the right at matching height.
- Metrics now switch to two columns already at up to 1199px wide.
- No other visual system, API, database schema, RPC, or
  reward-accounting changes.

## 0.3.15

- Overview now fills the desktop viewport height with taller KPI cards,
  and gains a compact node summary strip (block height, peers, uptime,
  CPU) built from already-fetched snapshot data — no extra requests.
- Metrics switch to two columns at up to 1100px wide, so long values such
  as the expected reward time stay on one line at tablet widths.
- Mobile and tablet touch targets grow to 44px; the stacked mobile
  header, 1-column phone cards and 2-column tablet cards keep narrow
  layouts readable without horizontal scrolling.
- Deepen the surfaces within the existing palette family (darker
  navy-purple backgrounds and cards) while keeping every contrast
  threshold; healthy states are visually quieter so warnings stand out.
- Background refresh is silent: once data is present, periodic refreshes
  no longer flash LOADING states, and auto-refresh pauses entirely while
  the page is hidden, resuming with a single refresh on return.
- No API, database schema, RPC, or reward-accounting changes, and no new
  dependencies or external resources.

## 0.3.14

- Refresh the dashboard visual design within the existing palette:
  subtler 1px surfaces with unified radii instead of heavy multi-weight
  borders, and row separators in definition lists.
- Larger, clearer typography hierarchy: 24px title, 18px section
  headings, sans field labels, no text below 12px, and larger KPI values
  with a smaller unit span.
- Reworked header and navigation: segmented tab control with 40px tabs
  and buttons on desktop, stacked non-cramped header on mobile.
- Taller Overview KPI cards and compact health tiles with status dots.
- Charts gain subtle grid lines, a translucent area fill, and an
  end-point marker; chart labels are now 12px.
- Limited 140ms hover/focus transitions; reduced-motion behaviour
  unchanged.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.13

- Update GitHub Actions pins (checkout, setup-python, upload-artifact) to
  the v7 series.
- Update psutil to 7.2.2 (requirement widened to `<8`) and refresh its
  lockfile hashes.
- Update Playwright to 1.66.1 and refresh the hash-pinned browser QA
  lockfile; browser QA documentation updated accordingly.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.12

- Remove a tracked file that contained a revoked access secret; the service
  it belonged to no longer exists, and history is preserved without rewrite.
- Add a tracked-secret content scanner (`scripts/check_tracked_secrets.py`)
  and run it in CI alongside the tracked-artifact policy.
- Harden CI: pin GitHub Actions by full commit SHA, restrict workflow token
  permissions to `contents: read`, add weekly Dependabot updates for pip and
  GitHub Actions, and install browser QA dependencies from a hash-pinned
  lockfile.
- Add a CodeQL analysis workflow for Python.
- Remove historical proposal and audit documents that no longer describe
  the current system.
- Cap the dashboard content container at 1600px on wide screens; the dark
  theme remains the only dashboard theme.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.11

- Make the wheel-outside-checkout packaging test hermetic when run from a
  repository virtual environment, by importing the child environment's
  site-packages first and asserting the exact installed location.
- Keep dashboard metric numbers on one line: group thousands with a narrow
  no-break space, size metric values to their card, and stop breaking
  inside numbers.
- Stretch dashboard history charts to their full width and label each
  series with its minimum, maximum, and current value.
- Strengthen small purple dashboard text to WCAG AA contrast, raise the
  smallest captions, suppress purely informational OK/COMPLETE section
  badges, and enlarge mobile tab and history-range touch targets.
- Reject wallet, RPC credential, cookie, certificate, and key files as
  tracked artifacts in the repository artifact policy and `.gitignore`.
- No API, database schema, RPC, or reward-accounting changes.

## 0.3.10

- Classify observed blocks with the deployed Ghost Core 0.23.1.0 transaction rules. Preserve UNKNOWN when RPC evidence is incomplete.
- Require canonical chain evidence before historical reward orphaning and preserve status history.
- Populate chain activity counters after collector scans and expose them in the blocks API.
- Keep legacy zero PoS flags unclassified until a separate historical correction is authorized.

## 0.3.9

- Include the dashboard template and local static assets in installed wheels,
  so a wheel installation serves the dashboard outside the source checkout.
- Use supported MIT SPDX license metadata and include the unchanged LICENSE
  in source and wheel artifacts.
- Validate console-script shebangs and create production virtual environments
  directly at their final path to keep entry points executable.

## 0.3.8

- Bound dashboard snapshot collection across both listener event loops, with
  short-lived caching and explicit unavailable/stale states during RPC outages.
- Report the full validated listener configuration while preserving the primary
  bind field and accepted trusted-LAN access.
- Record degraded collector outcomes accurately and include snapshot RPC health
  and freshness in intelligence overview status, without rewriting historical data.
- Harden exact hashed setuptools, wheel and pytest pins; retire obsolete repository
  checksum lists and validate the canonical installation version reference.
- Share duplicate network RPC reads within a snapshot, reduce no-op history log
  noise, and use WAL-safe SQLite backups before migration initialization.

## 0.3.7

- Align stable package, CLI, README, installation guidance, and changelog
  metadata for the final v0.3.7 maintenance and production-baseline release.
- Include the six verified unused import cleanups from PR #60; make no feature,
  financial-accounting, wallet-RPC, collector, dashboard, or database changes.
- Record the verified release and production baseline for the next independent
  audit without claiming unmeasured performance improvements.

## 0.3.6

- Finalize the purple and neon-green dashboard identity with stronger panel and
  card separation, a selected purple navigation state, near-white values, and
  bright `#B6FF00` healthy states.
- Select the locally served Signal ghost favicon, verify it at 16x16 and 32x32,
  and keep unselected concepts in browser-test fixtures only.
- Verify all dashboard tabs at desktop and mobile sizes using isolated ARM64
  Playwright QA; preserve exact financial formatting and read-only operation.
- Preserve wallet history, staking state, financial records, and the forward-only
  chain baseline; no backend or SQLite schema changes.

## 0.3.5

- Show the running application version in the dashboard, improve favicon
  optical alignment, strengthen dashboard contrast and typography consistency,
  and move unavailable chain metrics into quiet advanced diagnostics.
- Keep chain-baseline context readable at full width on mobile and preserve the
  compact desktop layout.
- Align stable package, CLI, README, installation guidance and changelog version
  metadata for v0.3.5.

## 0.3.4

- Repair Reward Summary alignment and make wallet reward values readable on
  desktop and mobile without changing atomic-unit financial calculations.
- Improve terminal-theme text contrast and panel separation; organize chain
  baseline, observed activity and collector diagnostics for readable layouts.
- Replace the dashboard ghost favicon with a purpose-designed versioned SVG,
  verified at 16x16 and 32x32 pixels with cache-safe delivery.
- Preserve read-only wallet APIs, historical reward evidence, forward-only
  chain monitoring and the existing SQLite schema.
- Publish verified ARM64 source archives and SHA-256 checksums for stable v0.3.4.

## 0.3.3

- Add a locally served ghost SVG favicon and improve dashboard typography and
  status badge association while retaining compact desktop viewport behavior.
- Modernize Raspberry Pi ARM64 support and hash-locked installation guidance.
- Add resumable, evidence-based historical staking reward recovery with exact
  principal/reward attribution and conservative completeness accounting.
- Redesign the dashboard with accessible tabs, resilient independent API
  states, exact atomic-unit display, and ARM64 Playwright Chromium QA.
- Preserve read-only wallet integration, forward-only chain monitoring, and
  existing production database and wallet safety boundaries.

- Redesigned the dashboard around a compact dark monitoring interface, with
  staking status, estimate, active weight, verified income, and service health
  prioritized in Overview; detailed diagnostics remain available in other tabs.
- Added ARM64 Playwright viewport checks and retained desktop/mobile dashboard
  screenshots and asset/request measurements as CI artifacts.
- Documented the stable-versus-development version policy and added validation
  for package metadata, dependency locks, and deterministic source archives.
- Recorded the historical `v0.3.2` tag/package metadata mismatch and the
  required SHA-based rollback verification; published history remains intact.
- Removed unused dashboard formatting helpers that could invite approximate
  floating-point formatting for Ghost amounts. Exact atomic-unit formatting
  and displayed unconfirmed wallet balances remain unchanged.
- Added isolated ARM64 Playwright Chromium dashboard tests for responsive
  layout, accessible tabs, alerts, exact rewards, independent API failures,
  stale-state recovery, and bounded refresh behavior.
- Added a pinned QA-only Playwright dependency, CI browser installation and
  regression probe, failure screenshots/traces, and browser QA documentation.
- Replaced the long dashboard section navigation with accessible Overview,
  Staking, History and System tabs, viewport-aware desktop scrolling, and a
  responsive mobile layout.
- Kept node, Intelligence and incomplete-reward alerts visible across tabs
  while preserving existing read-only APIs and exact atomic-unit formatting.
- Clarified the primary dashboard location for operational, staking, history,
  and system information, removing repeated wallet/staking summary metrics.
- Isolated Intelligence panel failures, labeled stale/empty/partial states,
  bounded requests with timeouts, and limited History range changes to the
  performance endpoint.
- Clarified that direct browser access in token-required LAN mode needs a client
  or proxy that supplies the bearer header; documented the trusted-LAN tradeoff.
- Added a read-only dashboard view of wallet-history indexing status, coverage
  limits, cursors, and unresolved candidates, separately from live monitoring.
- Displayed each reward's historical event time separately from its record
  creation time to avoid presenting recovered history as newly earned.
- Set the supported runtime to Python 3.13 on Debian ARM64, aligned package
  metadata with the unreleased 0.3.3 development version, and moved CI to a
  native ARM64 runner.
- Rewrote installation and recovery guidance around pinned commit installs,
  private data separation, verified SQLite backups, and tested rollback.
- Added bounded, resumable historical wallet staking recovery with an
  independent SQLite checkpoint and strict principal/reward evidence rules.
- Avoided replaying unchanged completed wallet history, retained periodic
  reorg validation, and persisted verified cross-page prevout context.
- Serialized historical schema initialization and migration with the shared
  collector writer lock.
- Kept historical recovery independent from block cursor state and snapshots.
- Added offline coverage for empty history, pagination restart, RPC failures,
  and changing wallet-history page windows.
- Persisted an intra-page wallet-history cursor so RPC-budget exhaustion resumes
  at the unprocessed candidate without replaying completed entries.
- Kept verified block event time separate from first-ingestion time and used it
  for historical reward timelines and date filtering.
- Attributed combined Ghost PoS outputs with multiple verified wallet inputs
  using exact atomic-unit principal and reward evidence.
- Ignored RPC-supplied PoS output labels and required explicit Ghost
  carry-forward structure for every non-monetary output.
- Removed the public donation address from the README while keeping support
  voluntary and optional.

## 0.3.2

- Corrected Ghost-specific PoS block detection and exact atomic-unit reward
  accounting.
- Added conservative historical prevout and wallet-ownership evidence handling.
- Corrected PoS reward maturity to 101 confirmations when
  `COINBASE_MATURITY=100`.
- Preserved `NULL`/`PARTIAL`/`UNKNOWN` states for incomplete network-wide data;
  incomplete evidence cannot increase confirmed income.
- Added idempotent reward persistence, reorg-safe handling, and focused
  regression coverage for the reward pipeline.
- Added public Debian/Ubuntu installation documentation.

## 0.3.1

- Added an explicit `trusted_lan` mode for direct, unauthenticated read-only
  dashboard access on a configured private LAN address.
- Preserved `token_required` as the default for new LAN configurations.
- Kept network settings and other administrative endpoints token-protected in
  `trusted_lan` mode.
- Added focused regression coverage for LAN modes, persistence, rollback
  compatibility, and wildcard rejection.

`trusted_lan` is intentionally opt-in: every reachable LAN client can read
the dashboard, and plain HTTP does not provide confidentiality. Use it only on
a trusted network; prefer `token_required` or an SSH tunnel otherwise.

## 0.3.0

- Version-neutral README with a latest-release link.
- Validated dashboard network modes: localhost-only by default, or localhost
  plus one explicitly assigned private LAN IPv4 address.
- Bearer-token authentication for LAN listeners with no default password.
- Read-only network settings display and validated, non-applying change proposals.
- Atomic private network configuration persistence and port-conflict checks.
- First-run network review options with explicit confirmation before persistence.

LAN mode uses plain HTTP unless deployed behind an independently secured HTTPS
layer; GhostNode Tools does not claim confidentiality for plain LAN traffic.

## 0.2.0

- Read-only Ghost Core detection and RPC/network diagnostics.
- Wallet readiness diagnostics and safe wallet setup, backup, passphrase, and
  recovery guidance.
- Integrated `ghostnode init` first-run workflow for `NODE_ONLY`,
  `LOCAL_WALLET`, and `REMOTE_NODE` modes.
- Local wallet location metadata detection without opening wallet storage.
- Localhost-only dashboard readiness summary and expanded regression coverage.

This release does not install Ghost Core, change wallet state, create or
verify backups, manage services, or expose RPC publicly. Ghost Core
  installation, wallet creation, backup, and recovery are guidance-only. The
  first-run workflow is read-only.

## 0.1.0

- Initial isolated release.
- Localhost-only dashboard default.
- Portable configuration and systemd templates.
- Read-only Intelligence and conservative reward-accounting test suite.
