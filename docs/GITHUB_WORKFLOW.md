# GitHub workflow, release and production deployment

This document describes the delivery process used for every change that
reaches production. The principles are fixed:

- **GitHub is the only source of code.** Production reproduces the tree of
  a published, annotated release tag 1:1. There are no production-only
  edits, and the production checkout is never developed in.
- **Read-only safety boundaries always apply** (see `SECURITY.md` and
  `AGENTS.md`): no transactions, wallet changes, permission changes, or
  production data in commits, PRs, release notes, screenshots, or logs.
- Tests use synthetic data only, in isolated environments. Browser/QA
  dependencies are never installed into the production `.venv`.

## 1. Branch and commits

1. Branch from `origin/main`, e.g. `fix/<topic>` or `release/<version>`.
   Enable the pre-commit scanners once per clone (`pre-commit install`
   or `git config core.hooksPath .githooks`); they reject staged
   secret-like or personal literals before commit, and CI re-runs the
   same scanners over the whole tracked tree.
2. Make logical commits (implementation, then release metadata as its own
   commit). After each commit: run the targeted tests for the touched
   subsystem and `git diff --check`.
3. Before pushing, run the full pre-push package:
   - application suite (`GNT_QA_SKIP_BROWSER=1 python -m pytest -q`),
   - browser suite in an isolated QA venv (see `docs/BROWSER_QA.md`),
   - `python scripts/release.py validate`,
   - `python scripts/check_tracked_artifacts.py` and
     `python scripts/check_tracked_secrets.py`,
   - a leak audit of the staged/branch diff for secret-like patterns
     (private keys, bearer tokens, `password=` assignments, concrete
     home paths, environment secret values). Synthetic test fixtures
     must be built from fragments at runtime so the scanners stay green.

## 2. Pull request and CI

1. Push the branch and open a PR against `main` with a generic
   description: scope, verification results, and the leak-audit outcome.
   Never include secret values, production values, screenshots, or raw
   logs in the PR.
2. Wait for green checks. The intended branch-protection policy for
   `main` is the required `test` status check (strict/up to date) and
   required conversation resolution; PR review is not necessarily required.
   These settings **must be verified using an authorized read-only API/UI
   check** before being reported as active. A protected-branch flag alone
   does not establish the individual rules. If the branch falls behind,
   update it first (merge `origin/main` into the branch, resolve, push).
3. At most two fix iterations on the branch. A PR that cannot go green
   is closed with an explanatory comment — closing with a reason is a
   valid closure, not a failure to hide.
4. Merge with a merge commit (`gh pr merge --merge --delete-branch`).
   The merge commit SHA becomes the candidate release SHA. Confirm CI
   is green on `main` for that exact SHA before proceeding.

## 3. Release (when the change is versioned)

1. On a `release/<version>` branch, bump the version in `pyproject.toml`
   and `ghostnode/__init__.py`, add the changelog section, update the
   latest-stable references (`README.md`, `INSTALL.md`,
   `docs/INSTALLATION.md`), and update the version assertions in
   `tests/test_release.py` / `tests/test_packaging.py`.
   `scripts/release.py validate` must pass: package version, module
   version, latest stable changelog section, and README/INSTALL
   references must all agree.
2. Build the source archive **twice** from the exact merge SHA into two
   empty directories; both SHA-256 hashes must be identical and
   `sha256sum -c SHA256SUMS` must pass. Review the tar listing: only
   public tracked source, no local artifacts, databases, or secrets.
   Scan the extracted tree with
   `python scripts/check_tracked_secrets.py --root <tree>`.
3. Rehearse in isolation (`/tmp/...`): install the candidate from the
   archive with the hash-pinned lock and verify the CLI version.
   Separately rehearse the rollback source (previous release) the same
   way. Never point rehearsals at production configuration, RPC, or
   SQLite.
4. Create an annotated tag `v<version>` on the exact merge SHA, push it,
   and publish a GitHub Release with the verified archive and
   `SHA256SUMS` attached. Download the published assets again and verify
   they are byte-identical to the local build. Historical tags and
   releases are never moved or replaced.

## 4. Production deployment

1. In the production checkout: check out the release tag (detached,
   clean `git status`, HEAD equals the peeled tag).
2. Install from the **downloaded, verified release archive** unpacked
   outside the repository — never an editable install:
   - lock first: `pip install --require-hashes -r requirements.lock`
     (if the network is unavailable and the lock is unchanged and
     `pip check` is clean, document the deviation and continue),
   - then the package: `pip install --no-build-isolation --no-deps .`
3. Verify `scripts/check_venv_entrypoints.py .venv` passes and
   `ghostnode --version` reports the release version.
4. Restart only the two GhostNode services
   (`ghostnode-dashboard@<user>` and
   `ghostnode-intelligence-collector@<user>`, via `sudo -n` when
   configured). Do not modify units, firewall, env files, databases, or
   Ghost Core configuration as part of a deployment.

## 5. Post-deployment verification (V1–V6)

All items are mandatory; results go into the final report.

- **V1 — application suite:** full pytest run in the production `.venv`
  (0 failed), plus `compileall`, `release.py validate`, both tracked-file
  scanners, and `pip check`.
- **V2 — browser suite:** full Playwright suite in the isolated QA venv.
- **V3 — GitHub = production:** peeled tag == `main` == checkout HEAD;
  `diff -rq` between the checkout package and `.venv` site-packages is
  empty (excluding `__pycache__`); the version agrees in pip metadata,
  `ghostnode.__version__`, and the dashboard UI pill.
- **V4 — services:** both units `active` with start times after the
  install, dashboard answers HTTP 200 on its configured local port,
  `ghostnode doctor` shows no new errors versus the pre-deploy baseline,
  and the journal shows no `err`-level entries in the last minutes.
- **V5 — visual audit:** live browser checks at the relevant widths
  (overflow 0, no console errors, contrast >= 4.5:1, single-line
  metrics). Screenshots stay local in `/tmp`, are inspected, and are
  deleted afterwards — never committed or uploaded.
- **V6 — release assets:** already verified at publication time
  (downloaded assets match the local build hashes).

## 6. Rollback

On any V1–V6 failure (or a service inactive for over a minute): reinstall
the previous release archive the same way, check out the previous tag,
restart both services, and verify version + `active` + HTTP 200. One
deployment attempt only — then stop and report, without retry loops.

## 7. Branch and settings hygiene

- After merging, delete the PR branch (remote and local). Before deleting
  any unmerged remote branch, archive it locally outside the repository
  (`git bundle` + `format-patch` + an index with tip SHA/date/commit
  count) and verify the bundles.
- Dependabot PRs are left open for the repository owner's decision and
  listed in the task report; they are not merged silently.
- Repository security settings (branch protection, secret scanning,
  Dependabot) are verified by API GET after every change and recorded in
  the report; anything that cannot be enabled via API is reported as a
  plan/UI limitation with the exact observed state, never silently
  assumed enabled.

## 8. Read-only GitHub security-settings audit

Run this audit from a trusted operator environment with a GitHub identity that
has read access to repository administration and security alerts. Do not print
access tokens, API response bodies containing sensitive alert locations, or
private workflow logs in public issues or PRs. These commands do not change
repository settings:

```bash
REPO=eflipper13/GhostNode-Tools
gh auth status
gh api "repos/$REPO/branches/main/protection" --jq '{required_status_checks,required_pull_request_reviews,required_conversation_resolution,allow_force_pushes,allow_deletions}'
gh api "repos/$REPO/code-scanning/alerts?state=open&per_page=100" --jq 'length'
gh api "repos/$REPO/dependabot/alerts?state=open&per_page=100" --jq 'length'
gh api "repos/$REPO/secret-scanning/alerts?state=open&per_page=100" --jq 'length'
```

Check pagination before reporting **zero alerts**; one page is not proof of
absence beyond 100 results. Use the repository's GitHub Security and Settings
pages as a fallback for an authorized repository owner when API access is
unavailable. The precise visibility of alert types depends on repository
features, plan and caller permissions; a 403, 404, or inaccessible settings
page means **NOT VERIFIED**, not zero alerts, disabled scanning, or missing
protection. Record each individual check as PASS / FINDING / NOT VERIFIED with
an observation date, the source of evidence, and a private follow-up owner.

CodeQL workflow success means the analyzer ran successfully; it does not prove
that all findings were resolved. Similarly, a protected branch indicator does
not prove strict status checks, approval rules, or conversation-resolution
requirements. Avoid claiming those controls are active without reading their
actual settings. Review open alerts privately, prioritize true positives,
and open sanitized Issues/PRs without including raw secrets or sensitive code
snippets. Make settings changes only after separate authorization.
