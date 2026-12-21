# 038F.3 — Web qualification evidence

Recorded 11–12 December 2026, candidate tree
`0643a1482ca0fe6bf99bad6089d0239dbf71004a`. This is a bounded engineering
acceptance, not a product/security certification. No raw household telemetry,
credentials or private screenshots are included. The [web operating contract](web-ui.md)
and [energy semantics](web-energy.md) remain authoritative.

## Isolated real integration (r4, 11 December)

Rootless Podman on AMD64; pinned real Mosquitto, TimescaleDB and PostgREST,
real ingestor, synthetic Grid/Inverter publishers, actual Web OCI binary.
MQTT/SQL encrypted in the lab, authenticated PostgREST with read-only checks.
Web runtime UID 65532 and main-process capability masks all zero, NoNewPrivs=1,
loopback publishing and read-only configuration. The functional no-cgroups
profile was explicit because the host lacked cgroup delegation; it did not
certify resource limits. Earlier lab attempts exposed cgroup, overlay and test
harness issues; final r4 cleanup passed, candidate unchanged, rc=0.

| Gate | Recorded result |
|---|---|
| Live import/charge, export/discharge | PASS |
| Real history and daily counters | PASS |
| Partial quality, stale Grid, restore | PASS |
| Upstream outage and recovery | PASS |
| HTTP auth/security and real PostgREST security | PASS |
| Exact SQL accounting | 848 Grid + 616 Inverter = 1,464, zero rejected |
| AMD64 OCI execution | PASS |
| Browser in this lab | NOT PERFORMED (Chromium missing; later separate browser gates passed) |

Mixed profile: 4 publishers at offered 20 msg/s, 1,200 records verified,
8 HTTP clients, 2,133 requests (427 active live responses) over 60.710 s,
35.134 req/s, HTTP p50 1.346 ms, p95 11.495 ms, max 93.561 ms, cache enabled.
No claim of uncached performance or maximum capacity.

| Service | Mean CPU (% of one core) | Peak observed RSS (KiB) |
|---|---:|---:|
| Web | 1.0215 | 14,432 |
| Ingestor | 1.1863 | 16,344 |
| MQTT | 0.3124 | 9,504 |
| SQL | 2.7638 | 163,508 |
| API | 0.1152 | 32,884 |

18 samples per service; 17 matched intervals for the container processes,
no failed samples or identity churn during mixed load. Web is main process
only; other container RSS is summed observed processes (shared pages may be
counted more than once). Short seed phases yielded only one sample and are
not CPU evidence. No cgroup memory, maximum throughput or long-duration
qualification implied. `WEB_INTEGRATION_LAB=PASS_WITH_LIMITS`.

## Supervised reference deployment (r1, 12 December)

AMD64 qualified binary SHA-256:
`4769817dc549bea93367a0094d3b49ff9c9029e87681e31fef967db8560db233`.
ARM64 cross-build existed at this checkpoint; subsequent native functional acceptance is recorded below. The initial
internal-only bridge attempt failed the loopback binding gate and rolled
back successfully. r1 added a dedicated normal access bridge alongside the
existing internal SQL network; requested and effective bindings matched
127.0.0.1:18081, only the web service joined the access bridge. Docker 29.1.3,
cgroups v2/systemd; kernel `memory.max=134217728`, `cpu.max=50000 100000`,
`pids.max=64`. Limits configured, not stressed to saturation. Runtime UID/GID
65532, zero capability masks, NoNewPrivs=1, read-only root configuration.
Authenticated HTTP/assets, live projection, 1h history and daily checks passed.
Five existing service identities remained unchanged; only the new Web service
was deployed. `REFERENCE_WEB_DEPLOYMENT=PASS_WITH_REVIEW`, rc=0.

## Read-only reference field API (12 December)

Exact running binary, runtime security, cgroup limits, loopback and service
identities rechecked. Six live samples: six fresh pairs, six combined
candidate projections, six distinct Grid observations and two distinct
Inverter observations. Maximum age Grid 7.212 s, Inverter 33.262 s;
maximum skew 27.193 s, maximum HTTP latency 57.90 ms. Observed direction
coverage was battery discharge and grid idle only. Projection compared with
raw readings in the web response, not independent SQL/metrology. Candidate
residual 163.611–182.457 W, not certified losses.

| Profile | Grid present / eligible / expected | Inverter present / eligible / expected | HTTP ms |
|---|---|---|---:|
| 1h | 60 / 60 / 60 | 59 / 59 / 60 | 33.48 |
| 24h | 288 / 286 / 288 | 288 / 288 / 288 | 126.83 |
| 7d | 667 / 661 / 672 | 489 / 489 / 672 | 1756.70 |

Gaps and quality exclusions are distinct. Historical gaps include earlier
installation periods; their causes have not been independently reconciled.
Daily response contained seven calendar-day rows with six candidate counters
per day (22.56 ms); these are last observed counters, not finalized totals.
`FIELD_API_ACCEPTANCE=PASS_WITH_LIMITS`, rc=0, no production mutations.

The operator viewed a live Overview in a desktop browser and reported a
satisfactory initial visual impression (flow, SOC and daily counters visible).
History/Diagnostics rendering, refresh behavior, translation, theme and
preference persistence, narrow viewport and automated browser smoke were not
part of this initial API gate. The separate [038D field checkpoint](field-acceptance.md)
records the subsequent browser, native ARM64 Web and bounded security gates.
Do not conflate backend acceptance and browser qualification.

## Remaining gates and positioning

Physical signs and balance, shared HS256 signing authority, private HTTP,
access bridge egress isolation, actual OCI secret rotation, independent-media recovery and unattended restart
and public/proxy security remain open. ARM64 cgroup enforcement and actual
PostgREST integration remain separate. Extended dual spool soak, production
transport migration and historical latency review are independent operational
gates. Bounded NAS logical recovery is recorded in the field checkpoint;
full host disaster recovery is not certified. No full
capacity or industrial deployment certification is implied.

For the 038E Reference Manual: describe VatioLens as a local-first,
self-hosted energy telemetry platform intended for open-source release
(license selection remains pending). Complement Home Assistant/Solarman,
not replace general-purpose automation. Explain the independent acquisition,
durable spool, provenance/quality, local data ownership and API as value
for autonomous or intermittently connected monitoring. Off-grid, remote
infrastructure, industrial self-consumption and photovoltaic farms are
potential scenarios, not validated profiles. Multi-device/site aggregation
and industrial-scale acceptance are future scope, not additions to the
first-release roadmap. 038E.0 begins documentation reconciliation while operational acceptance continues; final reference/user/admin/developer manuals must incorporate accepted evidence and explicit limits.

The later [secret lifecycle laboratory](dedicated-transport-checkpoint.md)
passed password/JWT rotation, mismatch, rollback and recovery with the exact
native AMD64 Web binary and real PostgREST/TimescaleDB. Old unexpired tokens
were revalidated on key rollback. Shared HS256 authority, private HTTP,
egress, actual OCI rotation, independent-media recovery and public exposure
remain unresolved; no production credential was changed.

## Evidence identifiers

SHA-256 of private operator artifacts as received (not bundled with source):

| Artifact | SHA-256 |
|---|---|
| `vatiolens-038f3-web-integration-r4.py` | `6fcd4eb85717b9510930689da6b93e4dff2b96918f29e411885c1d614a29e8dc` |
| `vatiolens-038f3b-reference-deploy-r1.py` | `1f2ae487eb32ff22af4d5d34c1e4aa1352a28975553aae0c2c61d89016422f8d` |
| `vatiolens-038f3c-field-acceptance.py` | `f60cede73948d2c258c8df06107afb0cc6f8aeecd7ad2ae9737198e52140f03f` |
| `vatiolens-audit-038f3-web-integration-r4.yn16e1nw.txt` | `792375a74bb787da8d24ae47f3ab887deb8697dd381720c53116f4f9ac07726c` |
| `vatiolens-audit-038f3b-reference-deploy.dh9bpoii.txt` | `4b7eb7fc8ab80b95268c9ea2e35b74f11bbe3df810d528332a773c8d151658c6` |
| `vatiolens-audit-038f3b-reference-deploy-r1.6j43t2hu.txt` | `2f994de5b5740ee1e66705fe206b62b3c2b0bdd6fd10850364c092e0c5667405` |
| `vatiolens-audit-038f3c-field-acceptance.rnjgw9oa.txt` | `4fdd25683079a090af87c98b8b566bcce8c47c07ff55067ea1657543cdf3941f` |

The subsequent encrypted off-host recovery of both actual Web secret files passed byte-for-byte without modifying the running service. See [current status](current-status.md); live restoration and shared-authority disposition remain open.
