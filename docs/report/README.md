# Technical report

Build from repository root with `make -C docs/report`. Requires GNU Make, Pandoc, XeLaTeX and standard LaTeX packages (including recommended fonts and extra LaTeX packages). Output: `docs/report/build/VatioLens-Technical-Report.pdf`.

The English draft records the design, implementation, experimental evidence and outstanding acceptance gates. Update it alongside research logs and architectural decisions. Do not commit generated PDFs, raw household telemetry, credentials or private deployment evidence. Gitea CI published the interim PDF successfully on 13 December 2026 (job 510); the locked workflow subsequently passed in jobs 524 and 525; four-manual CI/local parity passed.

## Container build

From the repository root, run:

```sh
make -C docs/report container
# Or use Docker:
make -C docs/report container CONTAINER_ENGINE=docker
```

The local builder image is cached between runs. Its first build requires
network access to obtain the Debian base and documentation packages. The
PDF compilation itself runs without network access, with read-only sources
and a writable `build/` directory, under the invoking user's UID and GID.
The host Git revision is passed to the build; uncommitted report changes
may not be represented by that revision. Use a clean checkout for release
artifacts. Override `REVISION` if required. The native `make` target and the
existing Gitea workflow remain supported. The Debian tag and package versions
are not yet pinned for bit-for-bit reproducibility.

This is the maintained interim report at the 13 December evidence cutoff, not the final Reference Manual. The 038E.0 reconciliation precedes the four-document generator and CI work; see [current status](../current-status.md) and [roadmap](../../ROADMAP.md). The static metadata date denotes the evidence cutoff, not a CI build timestamp.

The historical experiment 017 dashboard figure has been removed from the publication-oriented working tree in 038E.6f3c2d; the private Git history retains the original. The report retains the bounded experimental interpretation. No claim is made that the historical dashboard depicts the current Grafana configuration.
