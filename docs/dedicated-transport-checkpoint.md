# 038D — Dedicated transport and secret lifecycle checkpoint

Recorded 12 December 2026 on consolidated source tree
`4c368f8dad53745a327a01033e13155105152729`. This evidence checkpoint selects
the dedicated MQTT design as the reference migration candidate, not an
installed or authorized deployment. The existing broker and acquisition
remain unchanged. See [migration gates](transport-migration.md) and
[security](security.md).

## Broker decision and real handover

The 038D.1b.2l Mosquitto 2.1 listener-plugin lab passed mTLS, password and
TLS ACL checks and bounded anonymous compatibility, but demonstrated legacy
read/write access to telemetry. In 038D.1b.2m, deny rules blocked tested
protected topic reads, writes, wildcards and retained delivery. Nevertheless,
a duplicate legacy client ID was accepted, session-present was observed and
the TLS connection was displaced. Full legacy compatibility was not tested.
Do not treat listener ACLs as session isolation.

Select a dedicated TLS-only broker, with distinct persistence, network and
session space, no bridge to the shared broker and scoped client credentials.
Do not alter the existing broker or its unrelated clients. The 038D.1b.2n
real two-broker experiment demonstrated same client ID simultaneously without
displacement, cross-broker topic/session isolation, six exact old queued
payloads drained and two new queued payloads recovered. The old session did
not transfer. Subscriber PUBACK was not SQL acceptance.

The first 038D.1b.2o run failed at SQL reconciliation after a graceful legacy
broker restart. The r1 correction validates an isolated configuration with
persistence disabled and an independent path, with before/after persistence
file integrity checks. Four subsequent restart validation witnesses passed.
This supports but does not independently prove the upstream `--test-config`
issue #3712 mechanism. Never run configuration validation against a real
persistence directory. Do not compare a live, concurrently changing database
or infer crash durability from orderly restarts.

| Handover r1 acceptance | Result |
|---|---|
| Two real ingestors on independent brokers, encrypted SQL | PASS |
| Old and new offline queues reconciled after graceful restart | 6 + 6 |
| Segment and file spools retain data across outages | PASS |
| Pending old scope blocks cutover; pending new scope blocks rollback | PASS |
| Sequential source migration and other-source delivery | PASS |
| Uncertain PUBACK replay, deduplication, rollback and forward recovery | PASS |
| Exact final SQL records | 16 Grid + 16 Inverter |
| Rejected records / final pending across four scopes | 0 / 0 |
| Candidate integrity, lab and private work cleanup | PASS |

`DEDICATED_BROKER_HANDOVER=PASS_WITH_LIMITS`, rc=0. Synthetic payloads,
real MQTT and SQL, graceful stop/start of the same container, ephemeral
loopback SAN certificates, no physical acquisition or production DNS tested.
The original failed lab workspace remains private. These guards are lab
orchestration, not automatic production handover features. No power-loss,
queue saturation or flash endurance certification is implied.

## Offline reference candidates

038D.1b.2k created independent encrypted MQTT and SQL CAs, five leaf
certificates, seven distinct keys and a 13-file public manifest. All chain,
key, identity and negative checks passed; no CA signing key in runtime
material. 038D.1b.2p issued a new dedicated broker leaf under the existing
MQTT CA with dedicated DNS and reference IP SANs; original PKI unchanged.
Static broker and ACL candidates passed, without passwords. 038D.1b.2q
verified both public manifests and runtime leaf keys without opening CA
signing keys, preserved source wrappers and compiled three Linux candidates
with Go 1.27.5. The configurations are deliberately non-deployable fragments.

| Build | SHA-256 |
|---|---|
| Ingestor AMD64 | `5ba920e620eaaa9888844b291ee7846fd4851480dccee96ae9571ee9f38f23b3` |
| Grid ARM64 | `581a27bf8d255da2c2b494a2d5de91d0b5adef613e08433d45fe453db4560764` |
| Inverter ARM64 | `4b606df671dc6132bad430182f9729f3b50ad5f2bb224cc557f8e2c176497509` |

All three offline gates passed within limits; binaries are fresh candidates,
not byte-identical to earlier field binaries. Private artifacts are retained
by the operator outside Git. No private keys copied, passwords provisioned,
actual runtime handshakes or production changes. The broker leaf and other
runtime leaves expire in December 2027, CAs in December 2031; establish
expiry monitoring and secure off-host recovery before authorization. Later encrypted recovery and expiry checker gates passed; scheduling is pending.
The TLS-only candidate must still bind client credentials to the intended
source policy; distinct passwords and certificates alone do not prove CN to
username binding. Dedicated persistence backup, runtime validation of the later offline autosave/queue policy, runtime permissions, firewall, actual SQL HBA rule order and endpoint probes remain open. Legacy retirement is not authorized.

## Web secret lifecycle

038D Web secret rotation r1 used the exact qualified AMD64 binary as a native
process with real isolated PostgREST and TimescaleDB. Baseline, password
rotation with required restart, JWT role/audience/expiry and write boundary,
API-first and Web-first mismatch, forward rotation, rollback, fresh-key
recovery, corrupt backup rejection, missing secret fail-closed and secret
pair restore passed. SQL fingerprints and repository unchanged; cleanup
passed. `WEB_SECRET_ROTATION_RECOVERY=PASS_WITH_LIMITS`, rc=0.

Rollback to an old signing key revalidated a still-unexpired old token.
When compromise is suspected, recover forward to a fresh independent key;
rollback is availability recovery, not revocation. The shared-authority
witness passed: possession of HS256 key is signing authority, not a token-only
client. The tested role and write restrictions are bounded, not a general
compromise containment guarantee. Private ephemeral secret copies in this laboratory were not an encrypted off-host backup; the later real off-host escrow is a separate gate. Actual OCI rotation, API database password
rotation, private HTTP, egress isolation, unattended restart and public
exposure remain open; the private profile is not public-exposure approval.

## Evidence identifiers

Original reports and the site-specific runbook amendment remain operator-held;
only their names and SHA-256 digests are recorded here. Do not commit keys,
credentials, private workspaces or raw household telemetry.

| Artifact | SHA-256 |
|---|---|
| `vatiolens-audit-038d-web-secret-rotation-r1.4fqdyxsi.txt` | `5d6493607a2f8e0b7528afd3f54f6c033e25bd0277d191b160f842f6e70cf4c8` |
| `vatiolens-audit-038d1b2k-offline-pki.ymcj4nj1.txt` | `e722cbe286858cd6faa8b5c9e28f44dfdf899b9673eef289261d78aed4aa8ffc` |
| `vatiolens-audit-038d1b2l-dual-listener.8qud1kt7.txt` | `b8540ad5bb5ecbfa7d43e33ddf85c218f85c7ca61fc33d64149925c584400a66` |
| `vatiolens-audit-038d1b2m-legacy-boundary.q2erkts8.txt` | `44c41e271099705798578d6311d029ac43476f1343bb8831152ec3cd2828bfab` |
| `vatiolens-audit-038d1b2n-dedicated-broker.vrt3ycai.txt` | `7cdfec007b904bcb3fbae4ecade0c2174a73fd10e0014788363ceb991f549fbe` |
| `vatiolens-audit-038d1b2o-dedicated-handover.g27vb1i4.txt` | `72f48d5c781acde7a2b36a7ab93b46ac5f70bcce71d374292bed384fe5b23733` |
| `vatiolens-audit-038d1b2o-dedicated-handover-r1.3e2u3no3.txt` | `a23ed658c622aaa838a39bda46316be2a563b8a539930e1fda8cc904959935cc` |
| `vatiolens-audit-038d1b2p-dedicated-candidate.u7fh8x_a.txt` | `33ca98b5739d82af83f73766d6294c3f86670925396d7117f873fff634931d03` |
| `vatiolens-audit-038d1b2q-production-preparation.x1b45_cf.txt` | `5c08727d995493edab7cf3a20b71e94ac7ef5e24d092e49ce9c4a96f664dd625` |
| `vatiolens-038d1b2p-dedicated-tls-runbook.md` | `1ba37e6639f36d3dda8310c56db4fe4bac5cb226f99db5a5a45743bb5b49be8b` |

## Subsequent recovery and policy evidence (13 December)

The encrypted PKI and Web escrow, SQL/MQTT credential recovery and offline persistence policy are recorded in [current status](current-status.md). The original build table is historical: Inverter was rebuilt and separately deployed after the initial-pattern correction. Refresh the deployment manifest before migration. No certificate runtime activation, TLS cutover, queue saturation or physical crash durability is certified.
