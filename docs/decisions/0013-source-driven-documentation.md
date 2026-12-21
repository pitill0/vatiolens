# ADR 0013: Source-driven technical documentation

Status: accepted design; generator implementation and CI acceptance planned for 038E.

Use the exact source revision for the manual and all included Dockerfiles, Compose files, SQL and selected Go listings. Keep explanatory prose separate from extracted code. Validate inclusion paths against an explicit safe source allowlist, fail on missing or ambiguous fragments, and never include deployed secrets, `.env`, private telemetry or operational backups. The CI should generate the manual and verify source references and listings against the same Git revision. Preserve experimental evidence and separate it from installation, operations and developer guidance. Native CRUX rc.d and future native systemd integrations are host-specific adapters; OCI uses its own entrypoint or directly executes the Go binary with signal handling. CRUX is not an OCI runtime dependency.

038E.0 reconciles existing documentation before building the Reference Manual, User Guide, Administrator Guide and Developer Guide. They share source-derived contracts and evidence but have distinct audiences and purposes. Final CI artifact verification is pending; see [roadmap](../../ROADMAP.md).
