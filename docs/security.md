# Security and limitations

VatioLens monitors; it is not a safety controller. Physical RX isolation, electrical loading and non-interference require independent hardware verification. The cooperative inverter path sends bounded network requests and is not equivalent to passive serial observation. No active meter-bus tests are permitted.

| Boundary | Implemented and tested | Remaining |
|---|---|---|
| Standalone MQTT | Passwords, scoped topic ACLs, negative probes | Live collector authentication, TLS, rotation |
| Reference MQTT | Independent subscriptions and source IDs | Dedicated TLS broker candidate; reference cutover and legacy dependencies open |
| InfluxDB | Scoped writer and reader tokens | Shared Grafana administrator-token review |
| SQL | Dedicated DB, internal network, narrow writer grants | TLS, production retention and capacity qualification (scheduled backups and monitoring verified within limits) |
| REST | JWT role/audience/expiry, no anonymous role, read-only SQL, explicit method denial | TLS and external identity before exposure, sustained load tests |
| Runtime | Standalone no-new-privileges; Grafana and SQL ingestor/API capability restrictions; bounded inverter restart policy | Edge isolation review, reboot and long-run recovery |
| Web | Reference loopback binding, separate Basic credentials, non-root OCI, zero capabilities, NoNewPrivs, read-only root config and kernel limits | Shared HS256 signing authority, private HTTP, access bridge egress, OCI rotation, independent-media recovery and public/proxy hardening |

The opt-in [transport TLS candidate](transport-tls.md) adds explicit CA and hostname verification to runtime clients; isolated real broker/database integration and supervised certificate rotation have passed; the isolated real dual-spool migration rehearsal passed; [reference migration](transport-migration.md), residual dependency review and field soak remain open.

The [dedicated transport checkpoint](dedicated-transport-checkpoint.md) records
shared-listener session displacement despite tested topic ACLs, the accepted
isolated dual-broker handover and bounded Web password/JWT rotation and recovery.
Keep the reference broker separate; no shared listener changes are authorized.
Rollback to an old JWT key can revalidate still-unexpired tokens; use a fresh
key for compromise recovery. Encrypted off-host PKI, Web and primary transport credential recovery subsequently passed within limits. OCI rotation, remaining credential scope, independent-media recovery, database password rotation, shared signing authority, HTTP and egress remain open.

Protect `.env`, broker auth files, dumps and private migration logs. Docker administrators can inspect environment secrets. Never publish raw household telemetry or private captures. API signing secrets are issuer-only; the current web backend is itself a trusted issuer with shared HS256 signing authority, not a least-privilege token-only client. Tokens are short-lived and must not enter logs or shell history. See [Web UI](web-ui.md) for the private reference profile and [qualification](web-qualification.md) for its limits. Keep API and SQL off public host ports. Restrict Docker network membership and host access; an internal network is not protection against a compromised host. The [field checkpoint](field-acceptance.md) records bounded effective Web security checks (PASS_WITH_OPEN_RISKS); shared signing authority, private HTTP and access bridge egress are not resolved. No security certification or general production hardening is claimed. See [validation](validation.md) and [operations](operations.md).

## Current disposition

See [current status](current-status.md). The private loopback/SSH profile is proposed for first release; residual risk acceptance is not yet recorded. No direct public exposure or broad plaintext retirement is authorized. The dedicated broker candidate needs actual runtime authentication, client certificate-to-user binding policy, ACL and persistence/capacity probes. Keep all recovery archives private; do not confuse verified encrypted readback with live restoration or full host DR.
