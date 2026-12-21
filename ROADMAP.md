# Roadmap

| Block | Status / next acceptance |
|---|---|
| M0–M6 | Reference acquisition and storage demonstrated; individual hardware/WAN/portability gates remain open |
| 036 | Integrated legacy dashboard and Telegraf accepted |
| 037A | Standalone security acceptance; inverter recovery and bounded restart policy |
| 037B.1 | Dedicated TimescaleDB and independent ingestion accepted |
| 037B.2 | Authenticated read-only PostgREST, restored backup and extended parity accepted |
| 038 | First documentation consolidation; CI verification remains required |
| 038A.1 | SQL dashboard runtime and history import accepted: 440,929 reconciled, 266,100 inserted |
| 038A.2 | Reference SQL-only cutover accepted |
| 038B.1 | Dedicated SQL Compose minimal/observability profiles accepted on AMD64; bootstrap and recreation verified |
| 038B.2 | Generic OCI/native edge services and authenticated publishers accepted on AMD64; physical and native service acceptance remain open |
| 038B.3a | Isolated SQL demo, rootless AMD64 OCI and ARM64 cross-build accepted |
| 038B.3b | Native ARM64 offline execution, external ingestor profile and 51 SQL dashboard targets accepted |
| 038C.1 | Read-only sizing and optional Community columnstore/continuous aggregates accepted on synthetic data; Apache remains default |
| 038C.2a | Consistent logical backup, real-data compression and three isolated restores accepted |
| 038C.2b | Apache rollups/archive, optional Community scheduler and synthetic retention boundary; production scheduling and expiry disabled |
| 038C.3 | Read-only health, backup scheduler, optional Kuma push and lifecycle diagnostics; host activation opt-in |
| 038D.1a | Dedicated Apache monitor SQL identity, credential file guards and isolated ACL/restore acceptance; host activation opt-in |
| 038D.1b.1 | Root-owned operational systemd check/backup units, isolated timer acceptance; production activation explicitly opt-in |
| 038D.1b.2 | Opt-in MQTT/SQL client TLS, isolated real service integration and supervised certificate rotation accepted; reference inventory and dual-spool rehearsal accepted; [dedicated TLS broker handover and offline candidates](docs/dedicated-transport-checkpoint.md) accepted within limits; [field soak and deployment](docs/transport-migration.md) remain open |
| 038D.2a | Inverter observation absence recovery, capped reconnect backoff and offline protocol regression; physical rollout/soak separate |
| 038D.2b.1 | Isolated MQTT/SQL outage and persistent session replay baseline; real gate required |
| 038D.2b.2a | Durable bounded FIFO primitive; process-crash recovery, exact replay and local filesystem acceptance |
| 038D.2b.2b | Integrate opt-in persistent edge queue and isolated real MQTT replay; physical timing/storage and deployment remain a separate field gate |
| 038D.2b.2c/d | Bounded SD storage qualification, inverter spool pilot and synthetic segment comparison; flash endurance and power-loss certification remain open |
| 038D.2b.2e | Independent segmented FIFO candidate, crash recovery and retained-capacity semantics; no collector integration |
| 038D.2b.2f | Opt-in segmented backend integration and isolated partial-ACK MQTT/SQL replay; physical grid storage/deployment remains a separate gate |
| 038D.2b.2g/h | Physical qualification and initial dual-spool pilots accepted; latency excursions remain REVIEW; bounded latency instrumentation and supervised rollout |
| 038D.3 | [Bounded performance qualification](docs/performance.md) accepted: field baselines, 600 s ingestion, eight publishers, durable backlog replay, SQL/API and resource supplement; maximum capacity and long-run/physical qualification remain open |
| 038D field acceptance | [Field evidence checkpoint](docs/field-acceptance.md): NAS logical recovery, browser, native ARM64 Web, bounded security review and installed OPS transport accepted within limits; bounded Web secret lifecycle and dedicated transport preparation subsequently accepted; extended dual soak, historical latency review, physical validation, residual security, supervised TLS migration and post-migration acceptance remain open |
| 038F | Own web UI and dynamic energy-flow visualization; verified signs/correlation and energy balance remain prerequisites for physical flow claims |
| 038F.1 | [Reference energy evidence and presentation contract](docs/web-energy.md); candidate directions only; physical certification pending |
| 038F.2 | [Web UI candidate](docs/web-ui.md): read-only backend, live flow, history, diagnostics and OCI configuration; source gate separate from deployment |
| 038F.3 | [Bounded web integration, supervised reference deployment and field API acceptance](docs/web-qualification.md); Compose access bridge corrected; browser and native ARM64 functional gates subsequently accepted within limits; physical and residual security gates remain open |
| 038E | Source-driven documentation, started in parallel with 038D: overarching reference manual (purpose, complementary/alternative monitoring scenarios, architecture, evidence and limitations; no expansion to multi-site or industrial certification), user, administrator and developer guides; CI-generated deliverables before release |
| 039 | Final audit, licensing, history, security and public distribution review |

038F implementation and bounded reference API acceptance proceeded in parallel with 038D. As of 13 December, [current status](docs/current-status.md) records the controlled Inverter update, independent soak windows, encrypted recovery and offline broker policy. 038D remains open; 038E.0 is a documentation reconciliation, not operational acceptance. The four formal documents and CI follow this baseline. Final documentation and release require the outstanding acceptance evidence or explicit documented limitations. Historical block identifiers are retained.

| Documentation block | Deliverable / status |
|---|---|
| 038E.0 | Existing documentation audit and consolidation accepted at source gate; PDF/CI qualification separate |
| 038E.1 | Shared generator, digest-pinned OCI and both Gitea jobs accepted; locked CI/local artifacts byte-identical for commit 7546e2c |
| 038E.2 | Reference Manual: editorial increments covering foundations, cooperative acquisition, architecture, candidate energy semantics, durable transport, SQL evolution, lifecycle, read models, security, operational resilience, experimental evaluation, portability and conclusions; content draft complete, editorial and field-evidence acceptance pending |
| 038E.3 | User Guide: foundations, energy interpretation, synthetic visual examples, dashboard guidance and content closure (038E.3d); content draft complete, editorial and field-evidence acceptance pending |
| 038E.4 | Administrator Guide: deployment, installation, security, operations, recovery and troubleshooting (038E.4a-e); content draft complete, editorial and independent deployment acceptance pending |
| 038E.5 | Developer Guide: source architecture, acquisition, data contracts, testing, CI, reproducibility and contribution workflows (038E.5a-e); content draft complete, editorial acceptance pending |
| 038E.6 | Cross-document consistency and traceability: inventory complete; initial status and daily-contract clarifications in 038E.6b; priority evidence custody and bibliography limits recorded in 038E.6c; positioning and audience clarifications in 038E.6d; visual inventory complete; shared code styling and pagination (038E.6e.2); four technical diagrams (038E.6e.3); seven synthetic UI captures and editorial crops (038E.6e.4); configuration inventory collected (038E.6e.5); reviewed source listing registry and initial broker listing (038E.6e.6a); standalone SQL server and persistence appendix (038E.6e.6b); Edge acquisition and deployment appendix (038E.6e.6c); API and presentation appendix (038E.6e.6d); external infrastructure and security appendix (038E.6e.6e); operations and recovery appendix (038E.6e.6f); topology scenarios and selection checklist (038E.6e.7); four original technical diagrams refined (038E.6e.8b); main data-path diagram, remaining editorial and accessibility review pending; final semantic and publication review pending |
| 038E.7 | Editorial/visual audit and release artifacts |

Completed blocks are implementation milestones, not blanket certification. The authoritative outstanding acceptance list is [Validation](docs/validation.md). See [ADR 0009](docs/decisions/0009-tiered-retention.md), [ADR 0013](docs/decisions/0013-source-driven-documentation.md), and [ADR 0014](docs/decisions/0014-sql-primary-reference.md). The old Influx stack remains a migration/archive profile, not a dependency of the reference SQL path.
