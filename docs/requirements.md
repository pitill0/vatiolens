# Requirements

| ID | Requirement | Acceptance evidence |
|---|---|---|
| R-01 | Local operation after provisioning | WAN disconnected while acquisition, storage and dashboards continue |
| R-02 | No transmission on the operational meter bus | Physically disconnected TX path and bench verification |
| R-03 | Validated observations | CRC, request/response correlation and replay tests |
| R-04 | Explicit provenance and freshness | Missing/stale data and overlapping sources tested |
| R-05 | Portable server deployment | Docker and Podman deployment tests |
| R-06 | Secure local transport | Authenticated broker, scoped credentials, documented network boundaries |
| R-07 | Reproducible documentation | CI builds PDF from versioned sources |
| R-08 | Non-disruptive acquisition | Baseline and post-install comparison, documented rollback |

The system is observational, not a safety controller. Initial setup, dependency downloads and optional external data may require Internet access. Runtime independence must be demonstrated rather than assumed.

## Current evidence mapping

R-01 controlled WAN test remains open; R-02/03 functional RX-only and offline decoding demonstrated, physical loading/bench qualification open; R-04 explicit source quality and candidate presentation implemented, physical direction open; R-05 bounded AMD64 and ARM64 tests, full clean-host server gate open; R-06 standalone authentication and isolated TLS accepted, reference TLS not deployed; R-07 five PDFs generated in locked CI; four-manual CI/local binary parity demonstrated; R-08 bounded coexistence, rollback and field continuity evidence, no general non-interference certification. See [current status](current-status.md).
