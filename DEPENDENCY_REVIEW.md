# Dependency review

Runtime and development dependencies are declared in `pyproject.toml` and
`requirements.lock`. The supported distribution target is Raspberry Pi ARM64
(aarch64) running Debian 13 with Python 3.13.

`requirements.lock` pins the dependency set and includes SHA256 hashes for
downloaded artifacts. Installation disables inherited pip configuration,
selects PyPI explicitly, and requires hashes. The lock is verified by native
ARM64 CI and the Raspberry Pi installation rehearsal.

The listed dependencies are external packages and are not copied into this
repository. Their individual license notices must be retained by the package
installation/distribution process. No third-party source fragment was found
copied into the application tree during the source review.

## GNT-STAB-01 tooling reassessment (2026-12-18)

The v0.3.7 combined installation lock included runtime packages, build tools
and pytest. Runtime dependencies are separately declared in `project.dependencies`;
pytest remains a development extra. The combined hash lock and established
`--no-build-isolation --no-deps` installation procedure are retained for this
stabilization release so upgrades and rollback use the same verified procedure.
Splitting deployment/build environments is deferred to a separate packaging
change. Do not upgrade the live environment in place: rehearse a replacement
virtual environment first and retain the previous environment for rollback.

| Package at baseline | Advisory / prerequisite | Fixed version | Selected pin |
|---|---|---|---|
| setuptools 66.1.1 | [CVE-2024-6345](https://github.com/advisories/GHSA-cx63-2mw6-8hw5): attacker-controlled download URL through package_index | 70.0.0 | 84.2.1 |
| setuptools 66.1.1 | [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf): malicious package URL/filename through legacy PackageIndex.download | 78.1.1 | 84.2.1 |
| setuptools 66.1.1 | [CVE-2026-59890](https://github.com/advisories/GHSA-h35f-9h28-mq5c): Unicode filename normalization collision in sdist exclusions on macOS | 83.0.0 | 84.2.1 |
| setuptools 66.1.1 | [GHSA-xmj3-9gf7-h52w](https://github.com/advisories/GHSA-xmj3-9gf7-h52w): crafted namespace metadata in legacy wheel installation on Windows | 84.1.0 | 84.2.1 |
| wheel 0.45.1 | [CVE-2026-24049](https://github.com/pypa/wheel/security/advisories/GHSA-8rrh-rw8j-w5fx): operator unpacks a crafted wheel; archive traversal affects chmod | 0.46.2 | 0.48.0 |
| pytest 8.4.2 | [CVE-2025-71176](https://github.com/advisories/GHSA-6w46-j5rx-g56g): local attacker manipulates shared temporary test directories on UNIX | 9.0.3 | 9.0.3 |

These are tooling attack surfaces, not dashboard RPC operations. The macOS
and Windows prerequisites do not apply to Debian ARM64. The legacy package
URL paths are not used by the documented pinned, hashed wheel installation.
Pytest is not invoked by production services, but its local UNIX prerequisite
is relevant when tests run on the host. All selected tools support Python 3.13;
no unrelated runtime dependency was upgraded. Hashes were obtained from the
specific PyPI release metadata and validated during isolated ARM64 installation.
The build-system pins match the combined lock. Release evidence records the
actual `pip check`, security scanner version and results, browser and CI gates.

The full virtual-environment scan also found pip 25.1.1 installed by Python's
venv bootstrap, outside the prior lock. The replacement lock now pins pip
26.3.1 with its PyPI SHA-256. Reported affected code paths include malicious
archive extraction, crafted entry-point paths, self-update module loading and
[malicious-index double-encoded URLs](https://github.com/advisories/GHSA-qwm4-qh6w-59xr).
The PyPA records PYSEC-2026-1795, -1796, -2875, -2876, -196 and -3721
identify fixes through 26.2.0; the selected 26.3.1 is checked by the full
environment scan as well as the dependency-lock scan. Source tar extraction
mitigations also depend on Python's PEP 706 support; Python 3.13 supplies it.
The bootstrap installer is used only to install the trusted hash-pinned
replacement from the explicit PyPI index before application installation.
