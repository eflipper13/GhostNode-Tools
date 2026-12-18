# Release policy and procedure

## Version states

- Stable releases use a `vMAJOR.MINOR.PATCH` Git tag. The package metadata and
  `ghostnode.__version__` use the matching unprefixed version, and the changelog
  has a matching stable section.
- The development branch uses the next package version with `.dev0`, for
  example `0.3.5.dev0` after a `0.3.4` release. This is not a public release
  and must not be described or installed as the matching stable version.
- A public release candidate such as `0.3.5rc1` is optional. It may be used
  when a separate public candidate is useful; it is never a stable tag.
- The README's latest stable version must match the newest stable changelog
  section. The automated release check enforces these relationships and checks
  that locked dependency versions satisfy package and build requirements.

The audit baseline described below predates the `v0.3.3` publication. At the
start of GNT-UX-04, `v0.3.3` was the latest stable release and the reviewed main
and production source baseline was `13c5a63e18d48132db3beb0d6af9c9bcd00a6369`
with package version `0.3.3`. This release-preparation change advances stable
metadata to `0.3.4`; it does not rewrite `v0.3.3`. The approved `v0.3.4` tag
must point to the exact reviewed release merge, and production must be deployed
to that same commit after the release artifacts are independently verified.

## Historical release metadata finding

The published GitHub release is labeled `v0.3.2`, but its immutable annotated
tag points to source whose `pyproject.toml`, `ghostnode.__version__`, and
changelog identify package version `0.3.1`. Its GitHub release has no uploaded
project artifacts; the two visible source downloads are GitHub-generated
archives. Do not move or rewrite the published tag or release. A rollback to
that release must be pinned to its reviewed commit and the installed CLI will
report `0.3.1`; operators must verify both the tag SHA and actual package
version. The immutable `v0.3.3` release is preserved; the `v0.3.4`
release-preparation PR follows the UX-04 merge and must align its tag, package
metadata and changelog.

## Change set after v0.3.2

The audit compared tag `v0.3.2` (peeled commit `e86d160`) with source baseline
`173f8d056313d38b85cc47af467dadba1659bfb1`: 23 commits touching 46 files
(`git diff --stat v0.3.2..173f8d0` reports 3,969 insertions and 619 deletions).
The exact commit and file delta is available in the
[GitHub comparison](https://github.com/eflipper13/GhostNode-Tools/compare/v0.3.2...173f8d056313d38b85cc47af467dadba1659bfb1).

- **Platform and operations:** Native Raspberry Pi ARM64 / Debian 13 / Python
  3.13 support, hash-locked installs, ARM64 CI, corrected systemd paths and
  SQLite WAL permissions, plus pinned-source install and rollback guidance.
- **Staking history:** Bounded, resumable wallet-history recovery using
  paginated wallet transactions; separate progress checkpoint; verified
  multi-input principal/reward attribution; explicit output ownership and
  carry-forward validation; historical event timestamps; no chain-baseline
  rewind.
- **Dashboard:** Accessible Overview, Staking, History and System tabs,
  responsive viewport layout, clear content hierarchy, independent API
  loading/stale/empty/partial handling, and Playwright Chromium QA on ARM64.
- **Financial and security behavior:** Exact atomic-unit formatting,
  maturity/completeness gates for confirmed income, incomplete evidence stays
  non-confirmed, read-only wallet operations, and removal of the public
  donation address from the README.
- **Verification and documentation:** Focused offline fixtures, expanded
  application tests, browser tests with screenshots/traces, explicit setup,
  recovery, coverage-limit, and deployment guidance.

The release-preparation change adds version/dependency validation and the
checksummed source-archive process; it does not change application behavior or
reward accounting.

## Distribution model

The official distribution is a source archive generated from one exact reviewed
commit, accompanied by a SHA-256 manifest. The project does not publish Python
wheels or a PyPI package. GitHub's automatically generated source archives for
tags remain available; the versioned `.tar.gz` plus `SHA256SUMS` attached to a
GitHub Release are the verified distribution artifacts.

The archive builder uses `git archive`, so it contains tracked source from the
selected commit and excludes `.git`, untracked local files, virtual
environments, browser downloads, runtime databases, and local configuration.
It normalizes gzip timestamps. Wheel and sdist QA are required for packaging
changes; the official GitHub release distribution remains the source archive
and SHA256SUMS. Rebuilds from the same commit produce the same
archive bytes; the procedure still records and verifies the generated digest
rather than assuming reproducibility.

## Checks before a release candidate

From a clean checkout of the exact reviewed SHA on Debian 13 ARM64 / Python
3.13:

```bash
python3.13 -m venv .venv-release
.venv-release/bin/python -m pip install --no-cache-dir \
  --index-url https://pypi.org/simple --require-hashes -r requirements.lock
.venv-release/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv-release/bin/python -m pip check
.venv-release/bin/python scripts/release.py validate
.venv-release/bin/python -m pytest -q
.venv-release/bin/python -m compileall -q ghostnode scripts
.venv-release/bin/python scripts/check_tracked_artifacts.py
git diff --check
```

Run the separate Chromium browser suite as described in
[`BROWSER_QA.md`](BROWSER_QA.md). Do not install browser dependencies on a
production host.

Build the source candidate outside the checkout, using the SHA checked out in
the clean worktree:

```bash
GHOSTNODE_TOOLS_SHA="$(git rev-parse HEAD)"
mkdir -m 700 -p /tmp/ghostnode-release-candidate
.venv-release/bin/python scripts/release.py archive \
  --commit "$GHOSTNODE_TOOLS_SHA" \
  --output-dir /tmp/ghostnode-release-candidate
cd /tmp/ghostnode-release-candidate
sha256sum -c SHA256SUMS
```

Build twice into separate empty directories and compare the archive SHA-256
values before claiming byte-for-byte reproducibility. Review the tar listing
and confirm the archive contains only public tracked source and documentation.
Keep the candidate archive and manifest local until the publication task is
explicitly authorized.

## Install rehearsal

Extract the candidate in a disposable ARM64 directory, then follow the normal
hash-locked installation steps:

```bash
tar -xzf ghostnode-tools-<version>-src-<sha12>.tar.gz
cd ghostnode-tools-<version>-src-<sha>
python3.13 -m venv .venv
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL
export PIP_CONFIG_FILE=/dev/null
.venv/bin/python -m pip install --no-cache-dir \
  --index-url https://pypi.org/simple --require-hashes -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pip check
.venv/bin/ghostnode --version
```

Run this rehearsal in an isolated checkout and virtual environment. Never point
it at production configuration, wallet RPC, or SQLite. For upgrade/rollback
rehearsal, install the previous reviewed stable SHA and candidate SHA into
separate isolated checkouts, verify each CLI version, then restore the
previous SHA and reinstall its lock. This validates the documented source
switch and dependency recreation without replacing the active production
installation or database.

## Publication gate

Before publishing a stable release, require a reviewed release-preparation
commit with matching package metadata, CLI version, README and changelog,
successful ARM64 application and Playwright QA, isolated installation,
upgrade/rollback rehearsal, and matching reproducible archive/checksum evidence.
Verify the proposed annotated tag points to the exact approved merge SHA. Only
after all mandatory checks pass and publication is authorized, create the
immutable stable tag and GitHub Release, attach the verified source archive and
`SHA256SUMS`, then download and verify both assets independently. Never delete,
move or replace historical releases, tags, or assets.

GNT-UX-04 prepared and published `v0.3.4`; GNT-UX-05 prepared `v0.3.5` from
the reviewed UX merge. GNT-UX-06 prepares `v0.3.6` from its approved UX merge,
with the Signal favicon and approved purple/neon-green dashboard palette.
GNT-FINAL-01 prepares `v0.3.7` as a maintenance and baseline-alignment release
including the six verified import cleanups from PR #60. Historical tags and
releases remain unchanged. The issue closeout records generated artifact
digests and post-deployment evidence that cannot be known before the final
release commit is fixed.

## Retired repository checksum lists

`RELEASE_MANIFEST.sha256` and `PUBLICATION_MANIFEST.sha256` were static
per-file lists introduced in the historical v0.3.2 publication tree. Neither
CI nor the current release/deployment procedure consumes them. They were
removed during GNT-STAB-01 because later source changes made them misleading.
Their original bytes remain in Git history and historical tags. Do not
regenerate them as release evidence. Official immutable source archives and
release-attached `SHA256SUMS` remain the distribution verification mechanism.
