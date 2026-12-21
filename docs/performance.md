# Bounded performance qualification (038D.3)

Accepted 2026-12-11 for the tested profiles, not as a maximum capacity or
minimum hardware certification. Candidate source tree:
`40fcc43304b38429f306df563fa50238898806ba`. The laboratory uses synthetic
Grid and Inverter observations, real shared Go publisher and spool engines,
real Mosquitto MQTT TLS, Go ingestor and PostgreSQL `verify-full` connections.
PostgREST HTTP is loopback-only, authenticated, with encrypted SQL sessions.
No production endpoints or SSH are used by the laboratory.

## Reference field baseline

Three brief, read-only samples per component; runtime identities stayed stable.
Values are observed, not peak sizing requirements. CPU is expressed relative
to one logical CPU; RSS and Docker memory accounting are different metrics.

| Edge collector (ARM64, 4 CPUs) | CPU observed | Max RSS (MiB) | Max threads / FDs |
|---|---:|---:|---:|
| Grid native, Segment | 1.30% | 11.68 | 10 / 9 |
| Inverter OCI, File | 0.00% | 8.09 | 9 / 9 |

A zero sampled CPU value does not imply zero consumption. Both spool paths
share one filesystem: 13.94 GiB available of 50.28 GiB total; do not sum them.

| Reference server (AMD64, 12 CPUs) | Max sampled CPU | Max Docker memory (MiB) |
|---|---:|---:|
| Mosquitto | 0.07% | 4.895 |
| TimescaleDB | 3.06% | 220.5 |
| Go ingestor | 0.24% | 10.58 |
| PostgREST | 0.14% | 15.96 |
| Grafana | 1.00% | 207.7 |

Reference SQL database: 1,047,795,379 bytes; Grid total relation size
1,010,278,400 bytes; Inverter 23,273,472 bytes. The two backup paths reported
72,076,308,480 free bytes on their filesystem(s); this is not backup coverage
or reserved capacity. Host swap occupancy was 99.60% despite 5.51 GiB available
RAM; active swapping was not measured. No remediation was performed.

## Isolated laboratory profiles

AMD64, 8 logical CPUs, 32,846,736 KiB RAM, Linux 6.14.8, Go 1.27.5,
rootless Podman 6.2.1. Original profile: 600 s sustained and 1,000 backlog
records per source; r1 supplement: 60 s and 100 records per source.

| Profile | Original rows | Original SQL-verified msg/s | r1 rows | r1 SQL-verified msg/s |
|---|---:|---:|---:|---:|
| 2 publishers, nominal 10/s | 200 | 9.917 | 200 | 9.904 |
| 4 publishers, nominal 20/s | 12,000 | 19.970 | 1,200 | 19.912 |
| Backlog drain, nominal 40/s | 2,000 | 39.553 | 200 | 36.567 |
| 8 publishers, nominal 80/s | 2,400 | 77.941 | 2,400 | 78.740 |

SQL-verified rates include phase reconciliation time, not per-record SQL
commit latency. The original 8-publisher phase lasted about 30 s; it does
not establish sustained 80/s for days or maximum throughput. All sending and
draining workers finished with zero pending and retries; both runs reconciled
exact payloads/hashes, 8,300 + 8,300 and 2,000 + 2,000 rows, zero rejected.
Original worst individual publisher p95/p99/maximum send latencies were
2.238/6.022/115.303 ms at 80/s. Percentiles are per-worker, not pooled.

## Durable backlog

Original 1,000-record-per-source broker-offline test:

| Metric | Grid Segment | Inverter File |
|---|---:|---:|
| Persist elapsed (s) | 0.825 | 1.241 |
| Persist p50/p95/p99 (ms) | 0.737/1.379/1.791 | 1.352/1.790/2.058 |
| Persist maximum (ms) | 6.886 | 6.775 |
| Allocated bytes | 679,936 | 4,100,096 |
| Recovered via real PUBACK | 1,000 | 1,000 |

Both FIFO sequences and final SQL rows reconciled; total recovery 50.565 s
including SQL verification at the configured pacing. Segment used 83.4% less
allocated space in this scenario, but different payload families prevent a
controlled backend-only comparison. Local lab storage does not qualify SD
flash endurance, power-loss behavior or physical acquisition timing.

## SQL and authenticated read API

Original dataset before the read tests: 14,200 rows. Ten measurements per SQL
query, p95 in ms: Grid latest 5.279, Inverter latest 4.813, Grid daily 12.914,
Inverter daily 20.669; selected Grid Grafana SQL targets 1.212/19.893/20.081.
These are SQL query measurements, not Grafana rendering times.

| HTTP clients | Requests | Original req/s | Original p95 (ms) |
|---|---:|---:|---:|
| 1 | 40 | 46.68 | 28.75 |
| 4 | 40 | 141.29 | 40.97 |
| 8 | 40 | 181.09 | 51.76 |

Read mix: latest Grid/Inverter, limited Grid history and Grid buckets. r1
adds a separate paced eight-client profile: 1,741 successful requests in
20.104 s (86.60/s), with a 50 ms delay per client between requests. The
smaller r1 dataset is not directly comparable for API speed claims. Small
samples do not characterize tail distributions, multi-year queries or mixed
read/write load. The HTTP probe checks successful nonempty list responses;
exact SQL accounting is a separate check, not an exhaustive API semantics test.

## Process resource supplement

Original `podman stats` samples were rejected (impossible CPU percentages,
zero memory/PIDs for active services, suspect shared I/O counters). The
independent Go ingestor `/proc` samples and non-resource original results
remain valid. r1 uses `podman top hpid` and `/proc` counters matched by PID
and start time. CPU is mean matched-process usage over measured intervals;
RSS is the maximum sampled sum of process RSS (shared pages may be counted
more than once). Not cgroup memory, total host cost or CPU peak.

| r1 service | 80/s CPU (% one CPU) | 80/s RSS (MiB) | Active HTTP CPU (% one CPU) |
|---|---:|---:|---:|
| Mosquitto | 1.67 | 9.45 | 0.00 |
| TimescaleDB | 17.92 | 253.05 | 34.02 |
| Go ingestor | 7.01 | 15.77 | 0.00 |
| PostgREST | 0.11 | 58.98 | 12.72 |

80/s: 9 samples per service; container intervals about 28 s, no failed
samples or observed identity churn. Active HTTP: 6 samples, 5 intervals per
container, no failed samples or observed identity churn. Original ingestor
peak RSS was 16.43 MiB during 600 s (119 samples). The 0.142 s r1 offline
persistence phase had insufficient resource intervals, explicitly REVIEW;
not required for the resource supplement acceptance. I/O and cgroup memory
under load remain unqualified. CPU sums omit publishers and host overhead.

## Storage and backup sizing

| Metric | Original | r1 |
|---|---:|---:|
| Final SQL database bytes | 37,459,635 | 17,020,595 |
| Total Grid+Inverter relation bytes per row | 1,596.95 | 1,660.93 |
| WAL LSN advance (bytes) | 36,220,976 | 9,797,904 |
| Custom logical dump bytes | 2,471,584 | 653,433 |
| Dump time (s) | 0.671 | 0.616 |

For an illustrative uncompressed linear sizing model, multiply daily rows
by retention days and measured relation bytes/row. Include additional
allowance separately for database overhead, WAL retention, backup copies,
maintenance and filesystem free-space policy. Synthetic payloads, chunk/index
allocation, compression, downsampling and real traffic mix affect this model.
Neither dump was restored by this battery; a separate [field NAS recovery](field-acceptance.md) subsequently passed within limits.

## Reproduction and evidence custody

Retain operator-held original scripts and reports outside Git; do not publish
private field logs. Both scripts check the exact historical source tree and
require a clean `main` branch on a non-production host for `--run`. Use an
isolated historical clone at that tree (not a reset of the working repository).
Rerun the original functional profile and r1 resource supplement separately:

```sh
python3 vatiolens-038d3-performance.py --run --repo /path/to/isolated-clone --seconds 600 --backlog 1000
python3 vatiolens-038d3-performance-r1.py --run --repo /path/to/isolated-clone --seconds 60 --backlog 100
```

Pinned image references (same in both runs):

- `docker.io/library/eclipse-mosquitto@sha256:a908c65cc8e67ec9d292ef27c2c0360dbaaee7eb1b935cdd194e67697f15dea1`
- `docker.io/timescale/timescaledb@sha256:c5e08f5c8adfd90b330c5812f7dd8fdf939e2169a182faa18e42895e9c041815`
- `docker.io/postgrest/postgrest@sha256:c9dc201e555f5d8e37e7f39cdd4df0229774996e213bfd7de8d10ac609030f2c`

SHA-256 of evidence files as received:

| File | SHA-256 |
|---|---|
| `vatiolens-038d3-performance.py` | `2d7b20023a19e8a28a7ae66b723dd17fcb78f629d36f8648107713d2bdd00754` |
| `vatiolens-038d3-performance-r1.py` | `f2ba92c8181e2d1ea341a7e0400702359802357e75968a89fa4e0ef269d829af` |
| `vatiolens-audit-038d3-performance.00rd0__l.txt` | `47bfec6ae4ebdac3c99ed8760894efb2739be1076177dfdc598924eaaa5a8206` |
| `vatiolens-audit-038d3-performance-r1.g6w20rwb.txt` | `bb8b82752f86be6ef139c5d8e4fb95914ca62a1fadcb11c412da2406d45f9c57` |
| `vatiolens-audit-038d3-field-central-reference-r1.mbuzZV.txt` | `e5580484cd75a6bbe80bed0a036fec8c70134a4fc2c3b5ef5435b3786a2aa9ef` |
| `vatiolens-audit-038d3-field-edge-reference.C5vs7D.txt` | `0f2d59b1a0fc89418783c5e517a0f28827bde21656b80c5b1c17388e2d67f1aa` |

Both laboratories returned `PERFORMANCE_BATTERY=PASS`,
`PERFORMANCE_EXACT_ACCOUNTING=PASS`, `CANDIDATE_UNCHANGED=PASS`,
`LAB_CLEANUP=PASS` and rc=0; r1 adds
`CONTAINER_PROCESS_RESOURCE_GATE=PASS missing=[]`.
Field captures returned `FIELD_BASELINE=PASS_WITH_LIMITS` and stable runtime
identity. No production mutations were reported.

## Remaining qualification

Extended field soak and historical latency review, physical acquisition under
load, long-run mixed-workload benchmarks, Grafana rendering, maximum
capacity, cgroup memory and I/O sizing, retention policy validation on the
reference environment and flash endurance are not closed by this bounded gate.
NAS logical recovery was separately accepted within limits; full host disaster
recovery and certified RPO/RTO remain open. Production TLS migration and post-migration soak
remain independently controlled by the [migration plan](transport-migration.md).
The [roadmap](../ROADMAP.md) places the web UI before final documentation;
this ledger is evidence capture, not the final manual. A separate bounded
60.71-second mixed ingestion/Web HTTP profile is recorded in
[038F.3 web qualification](web-qualification.md); it does not certify
maximum mixed-load capacity or sustained operation.

The subsequent field soak and corrected Inverter rollout are recorded separately in [current status](current-status.md). Do not use the bounded synthetic benchmark to explain the observed physical latency tails or certify sustained field acquisition.

Historical evidence labels use public role aliases; the SHA-256 values refer to the unchanged private evidence. The original filenames remain in the private research archive.
