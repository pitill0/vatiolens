# Current implementation and acceptance status

Evidence cutoff: 13 December 2026, 12:00 CET (last completed transport credential
escrow report). Source baseline before this documentation change:
`d660c02892531d9256b82071607f1201e91127f8`. This page separates what is
implemented, what is deployed, what has been tested and what remains open.
It is not a release authorization. The [validation ledger](validation.md)
retains historical gates; [roadmap](../ROADMAP.md) governs remaining work.

## Reference deployment and supported profiles

| Area | Current reference state | Qualification boundary |
|---|---|---|
| Grid | Native ARM64 CRUX, physically RX-only, segmented durable queue | Functional acquisition; physical loading, metrology and flash endurance open |
| Inverter | Rootless ARM64 OCI, file queue, bounded initial-pattern recovery deployed 13 Dec | Initial field acceptance; new soak open; candidate-only Solarman correlation |
| MQTT | Existing shared plaintext broker | Dedicated TLS-only broker selected, offline prepared, not deployed |
| SQL | Dedicated TimescaleDB, Go ingestor, SQL-primary | TLS migration pending; Apache default; no automatic raw expiry |
| Presentation | Grafana SQL energy view, private PostgREST, loopback Web via SSH | Web physical semantics and residual security remain open |
| Operations | Restricted monitor and backup timers installed; logical NAS restore tested | No full host DR, certified RPO/RTO, general reboot or retention acceptance |
| Portability | Isolated AMD64 Compose/rootless OCI; native ARM64 offline edge and Web functional tests | Not a complete clean-host or native ARM64 server acceptance |
| Legacy | InfluxDB and Telegraf retained for history/rollback, not needed by SQL-primary | Legacy restore is separate; no shared-service retirement authorized |

## 13 December field evidence

Interim common SQL window: 11 Dec 17:27 to 13 Dec 09:40 UTC (40 h 13 min).
Grid: 144,780/144,780 nominal samples, all valid, maximum observed gap 1 s,
receive-delay p95 3.640 s. Inverter: 4,556/4,826 nominal samples (94.41%),
experimental quality, 110 gaps over 65 s, maximum gap 300.014 s,
receive-delay p95 3.594 s. Zero rejected rows in the audited window.
Nominal shortfall is not proof of lost acquired messages.

| Publisher observability (separate edge window boundaries) | Grid | Inverter |
|---|---:|---:|
| Successful persistence attempts | 145,079 | 4,555 |
| Histogram upper bucket p50 / p95 / p99 (ms) | 10 / 25 / 25 | 25 / 25 / 50 |
| Slow attempts >=200 ms / >1 s | 442 / 30 | 20 / 11 |
| Maximum (ms) | 2,688.716 | 1,968.415 |
| Maximum observed pending / final pending | 1 / 0 | 1 / 0 |

The four terminal Inverter summaries (661, 401, 1,861, 421) plus 1,211
from the current generation at cutoff reconcile to 4,555 successful
persistence attempts and acknowledgements. All terminal summaries showed
zero pending, drops, retries and uncertainty. Periodic log counters alone
under-counted three events because the terminal windows were incomplete.
The earlier broad text classifier counted ordinary state lines as faults;
exact record classification found no nonzero fault counters. Edge and SQL
windows differ; counts do not prove exact end-to-end payload equality.
Several slow events coincided within seconds across collectors; shared I/O
or scheduling is a hypothesis, not a measured cause. Historical latency
review remains OPEN. No power-loss durability or endurance certification.

All four old Inverter exits had the same strict initial observation mismatch
and exit code 1, followed by automatic restart. Three mismatches were 42-register
responses around 100–105 ms after reconnect; one was a 30-register response
about 20.739 s after connection. No raw frame trace or wire TX count exists
for these sessions. Do not infer frame ownership or accept a new fingerprint.
The [bounded initial-pattern correction](inverter-resilience.md) passed full
Go/vet and ARM64 build and was subsequently deployed alone.

## Controlled Inverter rollout

13 Dec 10:40:10 UTC: switch began; 10:40:13 UTC: candidate started. Initial
attempt stopped at environment parity before switching. Corrected rollout
replicated HOME and ulimits, verified log policy, distinct paths, mounts,
network membership and live environment. Old generation terminal summary:
1,322 received/persisted/PUBACK, zero pending, drops, retries and uncertainty.
Together with previous terminal summaries this is 4,666 confirmed offers,
not an exact SQL ledger. Previous image/container and rollback state retained.
Grid was untouched; SQL switch window contains 313 consecutive Grid records
and zero rejects. Inverter acquisition gap 180.261 s; first candidate SQL
observation at 10:43:07 UTC, four observations with maximum gap 30.000438 s.
Initial edge sample: three persistence/PUBACK, maximum 16.320 ms, zero pending,
drops, retries, uncertainty and initial-pattern recoveries. Different capture
instants explain why the counts are not directly comparable. No physical
recovery witness for the new path yet. `EDGE_ROLLOUT=PASS_WITH_LIMITS` and
`SERVER_POST=PASS_WITH_LIMITS`; this is not extended soak acceptance.

Grid's original observation window continues. A new 48-hour Inverter soak
began at candidate start. The next Grid-final/Inverter-interim review is
planned for 14 December; no future outcome is assumed. The G0 authorization
remains NO-GO. Do not change transport or spool namespaces during observation.

## Transport and recovery preparation

The [dedicated transport checkpoint](dedicated-transport-checkpoint.md)
records the real isolated 32-record dual-broker handover (zero rejects),
including orderly restart persistence, replay, deduplication and rollback.
The old shared broker and SQL plaintext clients remain unchanged. The new
broker leaf, Grid/Inverter/ingestor credentials and SQL TLS candidate are
not deployed. The 038D.1b.2q build inventory is historical: the corrected
Inverter binary supersedes its earlier candidate; reconcile the complete
artifact manifest before G1. Documentation changes do not imply a runtime
rebuild or restart.

| Recovery gate | Verified result | Not covered |
|---|---|---|
| 038D.1b.2r r1 | Encrypted off-host PKI readback, 30/30 exact files; both recovered CAs signed test leaves; six runtime leaf chains; eight distinct keys | Simultaneous host loss, offline/NAS media, live restoration |
| Web escrow | Two existing Basic/JWT files recovered byte-for-byte; source and services unchanged | Live restoration and OCI rotation |
| 038D.1b.2t SQL | Three existing admin/writer/API authenticator logins read-only; encrypted off-host readback and 3/3 credentials | Monitor/Grafana, live restoration or password rotation |
| 038D.1b.2t MQTT | Three unique candidate passwords; encrypted copies on two hosts, 3/3 exact recovery | Provisioning and broker authentication |
| Certificate monitor | Eight identities valid, thresholds and negative fixtures passed | Installed periodic checks, actual runtime certificate expiry monitoring |
| 038D.1b.2s | Offline broker config policy and safe-validation fragment verified | Runtime parse, capacity, crash durability |

The offline candidate policy uses 15 s autosave, 100,000 queued messages and
128 MiB queued bytes per client. At nominal 31/30 msg/s, calculated queue
bounds are 26.882 h (512 or 1,024 accounted bytes/message), 23.490 h (1,536),
17.617 h (2,048), 8.809 h (4,096). This is not a measured 24-hour guarantee,
RAM budget, or crash RPO. Check actual accounting, memory, queue drops,
scoped monitoring and restart persistence before production. Validate
configuration only using persistence-disabled isolated storage. Preserve
separate old/new sessions and scopes; never equate PUBACK with SQL commit.

All recovery archives, passphrases, exact site configuration and raw reports
remain private. Copy encrypted material to independent media and test recovery
before claiming protection from simultaneous host loss. The certificate/username
binding policy and actual SANs, ACLs, HBA order, firewall and permissions
still require runtime checks. See [migration](transport-migration.md).

## Remaining gates and editorial boundary

- Complete Grid and corrected Inverter soak; review persistence latency tails,
  physical witness and acquisition gaps, reboot and WAN independence.
- Obtain explicit residual Web security disposition. The private/SSH-only
  release profile is proposed; shared signing authority, internal HTTP and
  egress are not resolved. Direct public exposure is not authorized.
- Authorize G0 only after its prerequisites; stage and verify G1–G6 separately,
  followed by a post-migration soak. No shared broker retirement.
- Complete full host DR, independent media recovery, remaining credential
  scope, capacity/retention and portability qualification or document limits.
- 038E.0 source reconciliation is consolidated. The shared generator, four
  qualification drafts and immutable OCI CI have passed. Both CI jobs
  used the locked 458-package toolchain; the four PDFs, manifest and
  checksums matched local builds byte for byte for commit `7546e2c`.
  All four content drafts are complete (038E.2 through 038E.5). Cross-manual
  review is in progress; final editorial acceptance must incorporate later
  operational evidence.
  039 retains release, license and private-history review.

## Evidence custody

Original reports are operator-held; these SHA-256 values identify the files
received, not their accuracy or public availability. No raw records, private
paths, ciphertext or secret fingerprints are required to read this ledger.

| Evidence | SHA-256 |
|---|---|
| `vatiolens-audit-038d1b2r-pki-recovery-r1.9uka92do.txt` | `453cbe4a23741458bc1036a68f26f717f387c4c94ba4519a86455d7578b5bb3f` |
| `vatiolens-audit-038d-web-secret-escrow.blcluevy.txt` | `148e5dab26b430ae5f07f4c17e84425e3fc3d6962c0b2502db1ccaa8d128f669` |
| `vatiolens-audit-038d-g0-soak-r1-edge.xf5x2awa.txt` | `fba34838f9640df910fd0a1facbb23726eba654e1bd56a9d5ee1f3b4e8591a2f` |
| `vatiolens-audit-038d-g0-soak-r1-central-reference.9z1lq73c.txt` | `901b113e105c4f174f45d43f09d3678c19edf36daedc0df5d53517e94671532a` |
| `vatiolens-audit-038d-g0-inverter-exit-review.3dhy86ow.txt` | `d01826d3aa910eede7d986256bb334d7f7a0efee2798ed93ec917926614fd713` |
| `vatiolens-audit-038d-g0-inverter-pattern-witness.khc64ro8.txt` | `5516f03803b91f857acec62f1f06596032a5ae4f16215f0fbee3a2228df35aea` |
| `vatiolens-audit-038d-g0-initial-pattern-recovery.wvh65a.txt` | `66d78b180cc62b06886788cd75f8e0ed427835960ea0b54001abd05cbb2976d1` |
| `vatiolens-audit-038d-g0-inverter-rollout-edge.jyrpdlxf.txt` | `0dd2812078c2a185fff0e0f93184150a01e9cb7cbb9b13c10ede6f88db937a6d` |
| `vatiolens-audit-038d-g0-inverter-parity-review.pfh7fn__.txt` | `cbf51d2a7fe333a93682913ec8a46c1cd8080d844cd058c54114ba3532e29469` |
| `vatiolens-audit-038d-g0-inverter-rollout-r1-pre.fpzhp8fj.txt` | `80d47f2855c134f9f786dc5f03a539a492677085c45aea42a2e3ce5d44668585` |
| `vatiolens-audit-038d-g0-inverter-rollout-r1-edge.pgy6xpnc.txt` | `301c3c79aadacfd8833c2d97a2e0eee7d438208a4ef01632ff74447ba3ec9579` |
| `vatiolens-audit-038d-g0-inverter-rollout-r1-post.frshsz8j.txt` | `7089fa2787806946710cdb5ea211bb23af59a653125a83f4d62d7d38fb84a576` |
| `vatiolens-audit-038d1b2s-persistence-policy.db5sryma.txt` | `7a578cadd549c72830fa2557b9fdb2d0330fcfba2b0a8ec4a941aad03c1bca51` |
| `vatiolens-audit-038d1b2t-sql-credential-escrow.t23upfqr.txt` | `2dc6ef5cc16c48086961e8e43076046da03ef4b3c404d1657295ad7e2fb5db68` |
| `vatiolens-audit-038d1b2t-mqtt-credential-escrow.fnoptfzg.txt` | `468c5238601fdb0bf1d25810d71e0c36cdcfe9d60d353c953c9d3b58743edf70` |

Historical evidence labels use public role aliases; the SHA-256 values refer to the unchanged private evidence. The original filenames remain in the private research archive.
