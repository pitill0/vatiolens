# 038D — Field acceptance checkpoint

Recorded 12 December 2026 after the 038F.3 consolidation, against source tree
`6ab60574a9918290b98f3c4ef8b83a0f09dd4752`. This is an interim evidence
consolidation, not final documentation or authorization to change production.
The browser smoke change is test-only; runtime binaries/assets are unchanged.

## NAS logical recovery

Duplicati restoration to a private staging directory, with operator
attestation of remote-only restore (not independently instrumented), NFS
and source read-only checks, manifest dump size/SHA-256 and exact local
TimescaleDB image passed. The isolated clone had no network, published ports
or bind mounts. `pg_restore` took 52.021 s; the isolated DB drill took
80.971 s excluding Duplicati and cleanup. Restored dump: 130,507,380 bytes;
706,068 Grid and 12,081 Inverter rows, across 9 and 6 represented days,
respectively. Fingerprints and reader SQL views passed; HTTP/JWT was not
part of this recovery drill. Snapshot age at verification: 54,127 s, not a
certified RPO. Clone cleanup and seven reference service identities passed;
no production database writes. Operator subsequently confirmed private
restore file cleanup. `NAS_LOGICAL_RESTORE=PASS_WITH_LIMITS`, rc=0.
Full host disaster recovery and certified RPO/RTO remain open; bounded encrypted secret recovery subsequently passed as recorded in [current status](current-status.md).

## Browser and ARM64 Web

Synthetic browser r2 passed using Chrome 136.0.7103.59 and Playwright with the
qualified AMD64 binary. Earlier string evaluation in the smoke harness was
blocked by strict CSP; the corrected harness uses native locator assertions
and Chromium layout metrics without enabling unsafe-eval. Its SHA-256 is
`cc21c7271f8d4bab5678be545d484929cc7aee648fd87edbb17efa09838b5ffb`.
Synthetic Overview, 1h/24h/168h history with gaps, Diagnostics, language/theme
persistence, narrow viewport and source failure passed. `BROWSER_SYNTHETIC_QUALIFICATION=PASS`.
Reference OCI browser independently passed CSP, three asset checks, Overview,
auto refresh (at least two distinct Grid observations), three history ranges,
Diagnostics, preference persistence and all three narrow views. Zero JS
errors and unexpected requests; authenticated bounded GETs only; no source
failure injection in production. `BROWSER_REAL_OCI_QUALIFICATION=PASS_WITH_LIMITS`.

Native AArch64 Web on CRUX-ARM used the original r4 ARM64 binary
`142e6ba7440a3a1189a5be15e0879e9dc3bfa72f73aa627262c023ed5301ab9f`.
Rootless Podman with isolated VFS storage and corrected subordinate UID/GID
ranges; UID/GID 65532, kernel security, read-only root, no network/ports,
synthetic authenticated API, assets, live projection, history, daily counters
and query boundaries passed. Functional no-cgroups profile; neither ARM64
cgroup enforcement nor actual PostgREST on ARM64 was tested. Container and
private work cleanup passed. One isolated store was later removed; another
empty-candidate store remains maintenance pending after a failed graphroot
check. No broad prune/reset is authorized. Subordinate ID configuration was
changed on the separate lab host after conflict checks; production collectors
and reference server were not changed. `ARM64_WEB_OCI_RUNTIME=PASS_WITH_LIMITS`.

## Reference Web security and OPS transport

Effective loopback-only binding, dedicated access bridge membership, UID/GID,
capability masks, NoNewPrivs, read-only configuration, kernel limits, running
binary, file secret metadata, route authentication, parameter boundary and
security headers passed. Bounded SQL catalogue checks: 3 roles, 4 views,
4 reader functions. Secret files outside current Duplicati bind roots; not a
historical backup audit. Shared JWT authority matches but is not token-only;
private HTTP and access bridge egress are unresolved. At this gate secret rotation/recovery, unattended restart and public exposure remained open; later native rotation and encrypted off-host recovery passed within limits, not live OCI rotation. `WEB_REFERENCE_SECURITY_REVIEW=PASS_WITH_OPEN_RISKS`.

Eight installed OPS source files and effective check/backup units/timers
matched, both statuses fresh at observation. Monitor uses TCP loopback
`sslmode=disable`; backup defaults to container-local Unix socket, effective
PG environment not inspected. `OPS_TRANSPORT_PREFLIGHT=PASS_WITH_LIMITS`.
No production TLS or legacy retirement authorized. The initial operator-held draft
reference runbook specified additive endpoint staging, SQL writer TLS before
MQTT ingestor, sequential Grid/Inverter drain and new spool scopes, rollback
and post-migration soak. The anonymous legacy listener can still reach shared
broker topics unless separately restricted: TLS alone does not establish
exclusive source authenticity or topic confidentiality. No production config
changes, certificates or deployment were authorized by this evidence.

## Subsequent 038D checkpoint

The [dedicated transport and secret lifecycle checkpoint](dedicated-transport-checkpoint.md)
records the later isolated Web rotation/recovery gate, dedicated MQTT decision,
exact dual-broker SQL/spool handover, offline PKI and three candidate builds.
It supersedes the shared-listener option in the initial operator worksheet;
no deployment is authorized. The physical energy witness attempts did not
reach SQL because their time-window guard rejected the supplied intervals;
physical direction and balance remain pending.

## Remaining gates

Extended dual soak and historical latency review, approved TLS staging/cutover
and post-migration acceptance, legacy dependencies and Web residual risks,
physical energy validation, full disaster recovery and other open items in
[validation](validation.md). This historical checkpoint did not advance 038E final manuals
or 039 release readiness and does not change the acquisition path.

## Evidence identifiers

SHA-256 of private operator evidence as received (not bundled with source):

| Artifact | SHA-256 |
|---|---|
| `vatiolens-audit-038d-nas-recovery.l3qhhreg.txt` | `3bd9dd2cc3331cd1d7961135e660f773cea4d803d55acca2242140675d306838` |
| `vatiolens-audit-038d-web-browser-r2.hilhog3p.txt` | `410db97981b3cb3cebf6066d3b2b62e7935daef87be1abfadb3db7c8eb3eff9b` |
| `vatiolens-audit-038d-web-browser-field.dg5ynq47.txt` | `980e6bb0093dcaaae38665d5345388b4a0eda2dcd96a75740be9cd39ba5df25b` |
| `vatiolens-audit-038d-web-security-review.baw4emra.txt` | `a96e3f096ae76671e9e51c73b37654cfbfdec07c259ca97832c229ed0bf1b612` |
| `vatiolens-audit-038d-web-arm64-r1-remapped.w2DLjN.txt` | `86ca09b474465ba3e6add6df13c1be9a9eb36f849ad278d3c61fb7ecaa143970` |
| `vatiolens-audit-038d-arm64-cleanup-r2.9zvwN0.txt` | `18a2369373137803fc77b50c0a115e2f1f7ab86fa022e2929e462a09a20cd628` |
| `vatiolens-audit-038d1b2i-ops-transport.qxpxit_0.txt` | `f0ef5fc5cc998b7a8eb341bd0773cbf3a2bf9a7ebc0bcf9f3e65d81af43018a0` |
| `vatiolens-038d1b2j-reference-tls-runbook.md` | `57d925adfac01296aad2dc7716abef5f9814c7fd7bef097db94319f0a3c32f11` |

## Subsequent 13 December evidence

[Current status](current-status.md) records later encrypted recovery gates, offline persistence policy, interim soak and the isolated Inverter update. These do not replace the original NAS, browser or OPS evidence; G0 remains NO-GO.
