# Validation ledger

Evidence below summarizes the operator's acceptance reports dated 6, 8, 11, 12 and 13 December 2026; private logs and household data are not included. Counts describe the final sample of each gate, not a population-wide guarantee.

| Gate | Recorded result | Scope |
|---|---|---|
| 035D.5 | 57 grid and 57 inverter points; 912 and 1,368 fields | Isolated concurrent replay |
| 036D-R1 | 35/35 dashboard API checks; 4/4 metadata | Reference Grafana runtime |
| 037A.2-R3 | Auth, ACLs, dual ingestion, repeat bootstrap | Isolated AMD64 standalone |
| 037A.4 | Inverter restored; on-failure:5 persisted | Reference edge, no intentional failure test |
| 037B.1 | Go test/vet, SQL/MQTT recovery, 61 grid + 2 inverter points, zero mismatches | Isolated tests and reference deployment |
| 037B.2 first attempt | Restore passed; PATCH negative test failed | Isolated only; no release |
| 037B.2-R1 | 3,446 grid + 111 inverter rows restored; 405 on four write methods for both sources; integrity unchanged | Isolated restored DB; repeated bootstrap |
| 037B.2-R1 live | 175 grid + 6 inverter points, zero mismatches; 5.0 / 2.6 ms point reads | Reference production; no live write probes |
| 038A.1 SQL | 35/35 direct SQL/Flux queries; 31 panels | Frozen ten-minute interval |
| 038A.1 runtime | 35/35 Grafana targets, visual acceptance | Reference SQL dashboard and restricted datasource |
| 038A.1 History R2 | 440,929 matched, 266,100 inserted, zero additional inserts on repeat | Isolated and production, fixed historical manifest |
| 038A.2 | 6,900 final incremental points matched; 35/35 Grafana targets, PostgREST and native ingestion after Telegraf stop | Reference SQL-only cutover |
| 038B.1-R2 | Minimal and observability profiles, bootstrap idempotence, recreation and 35/35 Grafana targets | Isolated AMD64 Docker |
| 038B.2 | Go build/test/vet gate, two OCI images, both publisher identities and Grid OCI publication to SQL | Isolated AMD64 Docker; no hardware |
| 038B.3a | 72 Python tests, rootless AMD64 OCI, three ARM64 cross-builds, 24 synthetic points and 35 Grafana targets | Isolated demo and offline edge; native ARM64 pending |

See the [cutover gate](../deploy/grafana-sql/cutover.md) and [demo/portability guide](../deploy/standalone-sql/demo.md). 038B.3b passed offline native/OCI ARM64 for all three binaries, external ingestor and both SQL dashboards (51 targets in each of two isolated environments).

Final live source ages were 1.60 s (grid) and 14.51 s (inverter), within 30 s / 120 s thresholds. The comparison covers 2,944 field values in its final common interval. Both acceptance scripts returned zero and the operator confirmed consolidation. The measurements do not establish continuous availability, exactly-once delivery, metrology accuracy or sustained throughput. The backup restore warning concerning circular foreign keys did not prevent the tested restore. No restore was performed over production.

038C.3 adds the [read-only health and scheduler acceptance](../deploy/timescaledb/lifecycle/monitoring.md). The gate tests actual backup ticks, restart behavior, stale/missing telemetry, disk thresholds, corruption, and optional Community job monitoring without changing production. Host scheduler activation was later verified in the reference installation; external alert delivery and long-run checks remain separate.

## Open gates

The later [current status](current-status.md) is authoritative for the 13 December state. The subsequent historical sections retain the exact scope of their original gates.

- Controlled WAN-disconnection test and full clean-host portability/ARM64 server acceptance.
- Physical loading, independent sign direction and energy-balance validation; bounded common-window correlation is already recorded.
- Reboot and longer-run stability; four old Inverter exits and actual automatic restarts identified, immediate strict-pattern cause known, physical origin and corrected-candidate soak remain open.
- Production MQTT authentication/TLS, shared-service security and API external identity integration.
- Full host disaster recovery and certified RPO/RTO, production retention/downsampling, capacity limit and long-run mixed-load qualification; bounded NAS logical restore accepted separately. InfluxDB restoration is separate. Bounded load and field resource baselines are accepted in [038D.3](performance.md).
- Web shared signing authority, private HTTP, access bridge egress, OCI secret rotation, full secret recovery scope/independent media recovery (bounded off-host PKI, Web and primary transport credentials verified), database password rotation, unattended restart and public/proxy hardening; native ARM64 cgroup enforcement and real PostgREST integration remain open. See [Web qualification](web-qualification.md) and [field checkpoint](field-acceptance.md).
- License selection, private-history review, distribution and CI artifact verification.

038D.1a extends the acceptance surface with [restricted Apache monitor SQL access](../deploy/timescaledb/lifecycle/monitor-security.md), actual login/negative ACL probes, backup/restore of grants and read-only reference posture checks. No production role or host scheduling is installed by the gate. TLS and unattended privilege separation remain distinct open gates.

038D.1b.1 adds [supervised operational systemd activation](../deploy/timescaledb/lifecycle/operations.md). The acceptance runs actual disposable services and timers, creates a backup, checks restricted SQL health and verifies duplicate prevention. Reference activation was subsequently verified in the field checkpoint; TLS remains separate.

The [dedicated transport and secret lifecycle checkpoint](dedicated-transport-checkpoint.md)
records exact 32-row SQL handover with zero rejects, persistent old/new broker
queues recovered after orderly restart, spool guards and rollback, offline PKI
and builds, and bounded native Web secret lifecycle against real services.
The production cutover, actual runtime credential permissions/handshakes,
physical witness, extended soak and historical latency review remain open.

038D.1b.2 introduces the [transport TLS client candidate](transport-tls.md). The policy tests exercise real Go TLS handshakes with disposable certificates; real Mosquitto/PostgreSQL integration and supervised certificate rotation passed in isolated laboratories on 2026-12-11. The [reference migration plan](transport-migration.md) records accepted offline scope regression and real dual-spool migration rehearsal, including outages, PUBACK replay, rollback and exact SQL accounting. Field deployment and physical continuity remain separate gates.

038D.2a adds [inverter observation recovery](inverter-resilience.md). Offline
protocol and supervisor tests cover repeated observation absence, new sockets,
mandatory cooldown, cancellation and terminal protocol conditions. These do not
prove recovery on the reference hardware; later controlled rollout and candidate
soak evidence are recorded in [current status](current-status.md). The MQTT/SQL outage gate is also separate.

### MQTT/SQL outage baseline (038D.2b.1)

The internal resilience gate (not distributed) runs on a fresh isolated SQL Compose
project. It stops only the disposable database, verifies the real ingestor
exits without acknowledging a failed SQL write, then restores the database
and requires automatic resubscription and exact recovery of both sources.
It separately stops and starts the disposable broker while the ingestor is
connected, and tests queued QoS 1 messages for an offline persistent subscriber
across a graceful broker restart. Original payload hashes, timestamps and
field values must survive, and explicit duplicate and conflict replays must
not change the original SQL records. Invalid payloads must be quarantined.
The test uses existing production container identity and read-only grid
freshness guards; inverter freshness is recorded independently because of
its separate physical network failure domain.

This is a bounded server-side baseline, not a guarantee of lossless edge
acquisition. At this historical gate edge queues were volatile and bounded; messages not yet accepted
by the broker can be lost on overflow or edge process termination. The probe
uses synthetic MQTT publishers, not physical collectors, and does not claim
broker crash durability, queue saturation coverage or prolonged outage
resilience. Production services are never stopped or fault-injected.

The timing-recovery cancellation regression is synchronized to the third
`skip-cycle` trace event rather than the simulated peer's last write. It
requires one published acquisition, exactly two requests, three skips,
no rollover and connection closure without additional transmission. The
038D.2b.1 acceptance repeats this cancellation subtest without the Go
test cache before building the disposable stack.

### Durable edge FIFO primitive (038D.2b.2a)

The Linux-only [spool implementation](../internal/publisher/spool/spool_linux.go)
provides a storage boundary independent of MQTT and acquisition. See
[edge spool contract](edge-spool.md) for guarantees and limits. Tests use actual
private local directories, concurrent producers, retry callbacks and subprocess
exit/SIGKILL, not a physical logger or an actual broker. The acceptance repeats
Go tests with the race detector on AMD64 and executes the ARM64 test binary on
native hardware. Collector integration, real MQTT replay and I/O timing
acceptance remain separate. Existing live publishers are unchanged.

### Edge spool publication (038D.2b.2b)

The shared opt-in publication worker is covered by tests for memory staging,
FIFO across restart, bounded overflow, independent networking, corruption and
configuration. The internal disposable MQTT/SQL gate (not distributed)
checks committed payloads before killing both isolated publisher processes,
replays them with real QoS 1 acknowledgements and reconciles exact SQL rows.
No production service is stopped. ARM64 filesystem timing samples are diagnostic,
not a substitute for timing or endurance acceptance on the real OPi Zero3.

### Segmented edge storage candidate (038D.2b.2e)

The [storage contract](edge-spool.md) records the bounded field comparison
and the independent [segment engine](../internal/publisher/segment/segment_linux.go).
Its tests exercise exact FIFO recovery, per-frame checksums, bounded retained
capacity, scope and permissions, single ownership, concurrent offers/drain,
retry, cancellation, segment reclamation, replay of an acknowledged prefix,
SIGKILL of a real child process, preserved partial append evidence, repeated
recovery and fail-closed handling of malformed/truncated closed segments.
The SIGKILL tail fixture deliberately writes an incomplete frame; it is not
physical power-loss injection. Acceptance requires full Go regression/vet,
repeated race tests and native ARM64 tests. A collector adapter, real MQTT/SQL
fault injection, repeated physical storage comparison and supervised rollout
are separate gates. The current live collectors are not modified by this block.

### 038D.2b.2f — Segmented publisher integration

The shared publisher supports opt-in segmented persistence. The internal disposable spool gate (not distributed) retains the file-format acceptance and
adds broker-offline persistence of 40 frames, SIGKILL, five real PUBACKs,
a second SIGKILL before the sixth send, and exact replay with duplicate
processing verified in SQL. Expected final counts: 52 grid, 12 inverter.
No physical collector is used; field storage qualification remains separate.

### 038D.2b.2h — Persistence latency observability

Validate disjoint duration buckets, outcome accounting, exact slow threshold,
bounded event sampling, UTC timestamps, interval reset and concurrent
snapshot accounting. Retain the original spool/durable tests, full Go
regression/vet, race checks and native ARM64 acceptance. Field rollout and
longer soak are separate; historical latency excursions remain REVIEW.


### 038D.3 — Bounded performance qualification

The [performance evidence](performance.md) records read-only resource baselines
on the reference hosts and two independent isolated AMD64 laboratory runs on
11 December 2026: 16,600 and 4,000 exact SQL rows, respectively, zero rejected,
real MQTT PUBACK/FIFO backlog recovery, SQL and authenticated API benchmarks,
and logical dump generation. The original 600-second profile remains the
sustained-load evidence; the shorter r1 process-resource supplement replaces
invalid Podman statistics, not the original throughput results. Resource and
workload limits remain explicit. No physical acquisition stress, long-history
or mixed API/ingestion qualification, flash endurance, restore of these dumps,
maximum capacity or production TLS activation is certified by this gate.

### 038F.1 — Candidate energy semantics

The [reference energy evidence](web-energy.md) records 287 eligible five-minute
windows, strong common-window correlation and counter witnesses including
one contradictory battery vote. This supports candidate presentation only;
physical direction, metrology and energy balance remain open. The pure
projection package separates freshness, source quality and candidate
interpretation. No web runtime or production deployment is accepted here.

### 038F.2 — Web UI candidate

[Web UI](web-ui.md) implements a bounded read-only backend and embedded frontend.
Mocked API source tests and isolated browser smoke tests are distinct from
038F.3 real PostgREST/OCI integration, mixed load, TLS/proxy and deployment.
Physical signs, balance and field soak remain pending.

### 038F.3 — Bounded web qualification

[Web qualification](web-qualification.md) records r4 isolated real service
integration (1,464 exact SQL rows, zero rejected, bounded mixed load), the
supervised reference deployment on 12 December (effective kernel limits and
loopback bind), and read-only reference API acceptance (six live samples,
three history profiles, seven daily rows). The initial browser Overview
was observed by the operator; the subsequent [038D field checkpoint](field-acceptance.md)
records successful synthetic and reference browser and native ARM64 Web gates
within their respective limits. Existing reference service identities remained stable. The
source consolidation corrects Compose without redeploying the service.

## 13 December reconciliation

See [current status](current-status.md) for the common-window SQL counts, histogram bounds, four terminal summaries, controlled recovery rollout, encrypted off-host recovery and broker queue policy. Grid and the updated Inverter have independent ongoing soak windows. No final field acceptance, physical sign certification or production TLS authorization follows. The current ledger supersedes historical pending statements without changing what each original experiment tested.
