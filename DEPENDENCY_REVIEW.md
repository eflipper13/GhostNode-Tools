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
