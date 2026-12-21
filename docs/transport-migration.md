# Reference transport migration (038D.1b.2e)

Status: offline scope regression and isolated real migration rehearsal accepted.
Reference dependency captures are complete with operator reconciliation pending.
No reference transport endpoint or database TLS policy has been changed by this migration work. The separate Inverter correction was deployed on 13 December without changing transport or spool scope. Do not execute
this procedure until the extended dual-spool soak has been reviewed and the
operator approves a separate maintenance window.

## Current candidate (038D.1b.2l–q)

The [dedicated transport checkpoint](dedicated-transport-checkpoint.md)
records the decision to use an independent TLS-only broker after a real
shared-listener session displacement witness and successful dual-broker SQL
and spool handover. This supersedes the shared-listener option in earlier
planning. The existing shared broker remains unchanged. The site-specific
operator runbook amendment 038D.1b.2p supersedes the earlier G1–G6 sequence;
038D.1b.2q artifacts and 038D.1b.2s policy are offline fragments, not deployment commands. Update the Inverter binary manifest to the corrected source before G1. PKI and credential escrow passed within limits; see [current status](current-status.md).

Revised maintenance gates (all pending in the reference environment):

1. G0: finish soak/latency review, refresh topology and service/queue identities,
   verify recovery, CA recovery, storage, clock, firewall and explicit approval.
2. G1: stage a dedicated broker and SQL TLS without changing shared MQTT or
   disabling SQL access for existing clients. Validate config only against
   disposable persistence-disabled storage; verify runtime identities,
   actual DNS/IP SANs, scoped authentication and negative checks.
3. G2: migrate legacy ingestor SQL to verify-full, retain its existing MQTT
   session and verify SQL commits before imposing a narrowly scoped writer
   HBA policy. Preserve other roles, monitor and backup.
4. G3: start a second ingestor on the dedicated broker, with independent
   process/container identity, same intended MQTT client ID on a different
   broker, existing writer grants and verified SQL. Never compete for the
   same session on one broker. Establish exact accounting before switching.
5. G4/G5: migrate Grid then Inverter (subject to field acceptance), drain and
   reconcile old scope and broker queue, preserve old namespace, verify new
   scope and the other source, and measure physical acquisition gaps.
6. G6: final legacy session drain and SQL reconciliation, retire only the
   legacy VatioLens ingestor after approval, retain rollback evidence and start
   the post-migration soak. No global legacy MQTT/SQL retirement is authorized.

Neither empty publisher spools nor successful MQTT PUBACK alone demonstrate
SQL completeness; require exact source/message reconciliation. Pending TLS
records block rollback until recovered in their own scope.

## Accepted evidence

On 2026-12-11, candidate tree `eefb326598f6b00a12efbbf0159c1b25a31f009e`
passed the Go/Python/documentation and Linux AMD64/ARM64 gates. The isolated
rootless Podman laboratory passed real MQTT/SQL TLS integration (038D.1b.2c-r1)
and supervised certificate rotation (038D.1b.2d-r2). The latter exercised CA
overlap, server identity replacement, CA retirement, rollback and forward
recovery. Both endpoints remained loopback-only and stable; the shared MQTT
publisher reconnected in the same process, and the ingestor was restarted
under supervision. SQL accounting: six grid rows, six inverter rows, zero
rejected, with duplicate replay checks. Old trust was rejected in the final
state. These results do not certify live acquisition, spool transfer, zero
interruption or flash endurance. The original reports and external lab scripts
are operator-held evidence; do not commit private lab workspaces or keys.

## Reference inventory and migration rehearsal (2026-12-11)

Read-only reference inventories (038D.1b.2f-a/b/c) confirmed the native grid
segment spool and rootless OCI inverter file spool identities, unchanged
service identities, shared plaintext MQTT listener and SQL consumers. The
observed MQTT listener was 1883; no listener was observed on 8883 or 9001.
Recent broker logs also contain other client identifiers, so the inventory
is not an exhaustive registry of dormant clients. Retain the legacy listener
for unrelated consumers; do not retire it as part of this migration. Ingestor and PostgREST use plaintext SQL;
Grafana provisioning indicates `sslmode=disable` (not a live API check).
The operational timers reported success, with healthy check and backup
status. Installed monitor and backup transport was subsequently reviewed in the
[038D field checkpoint](field-acceptance.md), which also records the bounded
NAS logical restore of a verified Duplicati backup. The effective backup PG
environment and unresolved legacy dependencies remain separate. No changes
to Duplicati are required for this rehearsal.

The 038D.1b.2g isolated rootless Podman rehearsal passed on the consolidated
tree `59f9ca2ebbc987f38c7b0e57805fbc823276dd28`. Both TCP and TLS listeners
were confined to loopback; SQL sessions were encrypted. The actual segment
and file backends and shared publisher were exercised with real broker
outages, PUBACKs, separate transport scopes and exact SQL reconciliation.

| Acceptance | Grid segment | Inverter file |
| --- | --- | --- |
| TCP outage retention and recovery | PASS | PASS |
| TCP uncertain ACK replay and SQL deduplication | PASS | PASS |
| Sequential TLS cutover and other-source delivery | PASS | PASS |
| TLS outage retention and recovery | PASS | PASS |
| TLS uncertain ACK replay and SQL deduplication | PASS | PASS |
| Rollback to original scope and forward recovery | PASS | PASS |
| Final pending records (TCP / TLS) | 0 / 0 | 0 / 0 |
| Exact final SQL records | 10 | 10 |

Both pending-queue transition guards passed. Final SQL accounting was 20
records, zero rejected; candidate integrity and cleanup passed. The guards
are exercised by the rehearsal orchestration, not a new automatic production
migration feature. The uncertain ACK interruption is injected after real
PUBACK; the experiment is not a power-loss test. Synthetic payloads and a
shared publisher helper do not qualify physical acquisition, live runtime
handover, field outage bounds, flash endurance or production migration.

Operator-held evidence (retain outside Git with the original reports):

- `vatiolens-038d1b2g-spool-migration.py`, SHA-256 `7289f843223f79550952d8e547b318290a38b01db8104b28a138878545063be1`.
- `vatiolens-audit-038d1b2g-spool-migration.oounj2j6.txt`, SHA-256 `f33caf2436a00ac7f5a0c7f0573dddc1d0279659365c8e8aeff519dd22d07cdd`.
- Final gates: `BOTH_SPOOL_FORMATS_REAL_PUBACK=PASS`,
  `MIGRATION_FINAL_ACCOUNTING=PASS`,
  `REAL_SPOOL_TRANSPORT_MIGRATION_REHEARSAL=PASS`, `PRODUCTION_MUTATIONS=NONE`.

## Preconditions for a separate reference gate

- Finish and review the existing extended soak, including slow persistence
  events, drops, uncertain outcomes, backlog, and SQL freshness. Keep current collector identities and spool formats unchanged during their respective soak windows. The 13 December controlled correction established a separate Inverter baseline; do not merge process generations.
- Inventory all shared broker clients (including Home Assistant and other
  unrelated consumers if present), listeners, ACLs, credentials and network
  paths. Inventory every PostgreSQL client, including Grafana, PostgREST,
  monitor, backup and maintenance tools. Do not assume a shared listener can
  be removed or global SQL plaintext disabled safely.
- Record current images/binaries, service definitions, mounts, UID mappings,
  spool format/limits, topic/client IDs, database grants, and rollback steps.
  Record only non-secret metadata. Verify a recent recoverable database backup
  and available edge storage. No CA signing key belongs on a runtime host.
- Design parallel authenticated TLS MQTT access with restricted ACLs and
  verified server identity. Preserve unrelated clients; use the selected
  dedicated broker only after inventory and explicit approval.
  If changing broker instance, account for persistent subscriber sessions and
  in-flight QoS 1 messages; no assumption of session transfer is valid.
- Plan SQL TLS with hostname/IP SAN, `verify-full` for the ingestor and a
  scoped encrypted-only rule. Retain access for existing clients until their
  own migration is verified. Do not broaden grants or publish SQL externally.
- Confirm certificate paths, key permissions, readable UID mappings and
  SANs from actual runtimes. Check real endpoint connectivity and negative
  probes before switching a collector. Keep keys out of logs and Git.

## Spool boundary and controlled cutover

Grid currently uses the segmented backend and inverter uses the file backend.
Both bind the spool to the literal JSON tuple of broker URL, telemetry topic,
client ID. Changing `tcp://` to `ssl://` changes that scope even if the host
and port are identical. A namespace mismatch must fail closed. Never rewrite
an identity file, rename a pending queue into the new scope, or copy raw spool
records into a live queue. Preserve the old directory and its exact runtime
configuration for rollback.

The isolated 038D.1b.2g rehearsal proved the drain/new-scope/rollback sequence
with disposable spools, real TLS services, pending and uncertain ACK cases,
SQL deduplication and outages before and after the switch. Repeat it if the
relevant implementation or migration assumptions change. Offline namespace
regression tests alone do not prove this sequence.

For the later maintenance window, stage verified certificates and endpoints
without switching the current writers. Establish a working ingestor path and
verify SQL commit/accounting before any edge cutover; design the subscription
transition to avoid duplicate competing sessions or messages lost between
subscriptions. Switch one source at a time (grid first only if its soak and
rehearsal support that order). Stop acquisition gracefully, allow staging and
old-broker delivery to finish, require a clean final summary and no pending,
uncertain or dropped messages. If old pending remains, abort the switch and
recover using the original scope. Confirm the old committed data in SQL with
source/message IDs or equivalent exact reconciliation: PUBACK is not a SQL
commit. An empty spool alone is insufficient.

Preserve the old spool and rollback state; provision a fresh dedicated `0700`
local directory owned by the actual writer, retaining the accepted format and
limits. Start only one writer for the source using the strict TLS configuration
and new namespace. Confirm process identity, SQL freshness and reconciliation,
no drops/backlog, and continued telemetry from the other source. Measure and
report the acquisition gap; an intentional stop can lose physical observations.
Do not claim zero gaps. Repeat for the second source only after first-source
acceptance. Keep legacy endpoints and rollback material until both sources and
all affected consumers are accepted. Retire only the legacy VatioLens
ingestor after final reconciliation and explicit approval; keep the shared
listener for its other clients. Old anonymous topics are not retroactively
protected, and the legacy ingestor can still accept untrusted MQTT traffic
during the transition. Do not equate transport TLS with historical source
authenticity.

## Abort and rollback

Abort on scope mismatch, non-empty old spool, failed TLS/ACL/SQL checks, bad
accounting, storage faults, stale telemetry, or unexpected service changes.
If the new writer has started, stop it gracefully and reconcile its committed
and pending data using its own TLS scope before restoring the old writer. If
it cannot drain, preserve the new queue and investigate/recover it separately;
do not discard it or start competing writers. Restore the exact previous
configuration and old spool only after checking that no other process owns it.
Restore the original HBA policy before any explicitly authorized plaintext
writer rollback; if the legacy ingestor was retired, reestablish its
subscription before restarting old publishers. Verify both SQL sources,
identity, freshness and exact reconciliation again.
Certificate rotation rollback is not permission to fall back silently to TCP.

## Gates remaining

1. Extended field soak and latency review.
2. Reconcile residual reference dependencies, effective backup PG environment,
   certificate permissions and actual deployment readiness. Installed periodic
   SQL client code/unit checks and bounded NAS logical recovery are recorded
   in the field checkpoint. Inventory and the isolated real transport
   migration rehearsal are accepted within their stated boundaries.
3. Approved staged reference migration with explicit stop/abort criteria.
4. Post-migration soak and separate review of legacy VatioLens consumer retirement; no shared listener retirement authorized.

See [transport TLS](transport-tls.md), [durable spool](edge-spool.md),
[security](security.md) and [validation](validation.md).

The offline queue policy (15 s autosave, 100,000 messages / 128 MiB per client) requires real runtime validation, queue/memory sizing and dropped-message monitoring. No guaranteed 24-hour retention or crash RPO. Certificate monitoring is not scheduled yet; the SQL/MQTT escrow does not authorize credential installation. G0 is still NO-GO.
