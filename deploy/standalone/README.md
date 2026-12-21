# Legacy InfluxDB standalone server (experimental)

This profile preserves the historical experimental architecture. The reference SQL path is independent of it; the portable SQL server profile is planned in 038B.

Docker Compose v2 or newer with `up --wait`, Python 3 and Bash are required. The initial candidate uses the exact AMD64 image identities observed in experiment 031C; ARM64 compatibility is not yet demonstrated.

Run `bash bootstrap.sh` (or `VATIOLENS_SUDO=1 bash bootstrap.sh` on a sudo-managed Docker host). The script generates local secrets in `.env`, initializes InfluxDB with a 90-day bucket, creates bucket-scoped writer and reader tokens, and starts the server. Keep `.env` protected and back it up with the volumes. Never commit it. Do not remove it while retaining the initialized volumes. Interrupted bootstrap may leave an unused authorization; review/revoke it before production use.

MQTT and Grafana bind only to loopback (11883 and 13000 by default); InfluxDB is not published. MQTT requires authentication and role-specific topic ACLs. Bootstrap generates four separate MQTT passwords in `.env` and a broker password hash file in `.mqtt-auth/`; back up both securely. Grid and inverter publishers can write only their respective configured production telemetry topics, Telegraf can read both telemetry families, and the smoke role can publish only the isolated `standalone-probe` topics. Topic ACLs do not validate payload identity. The collector does not yet support authenticated MQTT; do not switch live collectors to this broker until that integration is implemented. MQTT is plaintext on loopback and the private Compose network; remote access requires TLS or a secure tunnel. Do not edit generated MQTT passwords independently of the hash file; rotation is not implemented. No existing production services are modified. The grid dashboard expects source `grid-meter-01`. Synthetic smoke tests use a separate fixed source and exact timestamps. Run `python3 mqtt_probe.py acl-test` only on a disposable standalone instance: it publishes valid MQTT packets with empty JSON payloads to test authorization, which may cause harmless parser warnings. `bash smoke.sh` verifies persisted grid fields. Experimental AMD64 acceptance passed (032A/032B): four services, scoped authorizations, 90-day retention, 13 provisioned panels, datasource query, probe persistence after recreation and idempotent bootstrap. This stack is not a validated production distribution yet.

Stop with `docker compose down` (retains named volumes). Do not use `down -v` unless intentionally deleting all standalone data. The fixed project name isolates the candidate from other projects but allows only one default instance per host. Use Compose `-p` consistently for multiple instances. Retention tiers beyond raw 90 days remain planned.

The inverter telemetry adapter maps `vatiolens/v1/+/inverter/telemetry` into `inverter_telemetry` with the source tag, 18 native measurements and six metadata fields. Grid and inverter MQTT inputs use distinct client IDs. The isolated adapter was validated with experimental replay; Combined runtime acceptance passed in 035D.5 using isolated topics and client IDs. No production inverter collector is enabled by this configuration. Correlation and quality labels must remain visible to downstream consumers.

Dual-input acceptance (035D.5): concurrent replay of 57 synthetic grid and 57 historical inverter snapshots reconciled all 912 grid and 1,368 inverter fields. Repeated publication preserved the same point set. Existing standalone containers remained unchanged. This validates the combined mapping in an isolated test, not a production deployment or unrestricted live correlation.

### Integrated energy dashboard (036)

The `VatioLens — Energy overview` dashboard complements the grid diagnostics dashboard.
It expects the real source IDs `grid-meter-01` and `inverter-01`; synthetic or custom
source IDs are not selected automatically. The standalone MQTT inputs remain wildcard
subscriptions for development, while the production inverter input is restricted to
`inverter-01`. The dashboard displays raw signed powers; physical directions remain
unverified. Daily counters use Europe/Madrid. The four live metadata indicators map
expected values to labels and flag other values explicitly. Dynamic flow graphics are
postponed. No extra Grafana plugins are required.

### Security acceptance (037A.2 candidate)

Run `bash smoke.sh` and `bash inverter-smoke.sh` to verify 16 grid and 24 inverter
fields, respectively. `VATIOLENS_DISPOSABLE=1 python3 mqtt_probe.py acl-test`
checks anonymous/incorrect-password rejection, role-specific publish permissions,
and positive/negative delivery. Only use the ACL test on an isolated test instance.
`VATIOLENS_PROJECT` selects a distinct Compose project for the shell helpers;
`MQTT_PORT` and `GRAFANA_PORT` can be set in the local `.env` for isolated ports.
The bootstrap and smoke commands use local credentials and do not print their values.
Do not share `.env` or `.mqtt-auth/`. `no-new-privileges` is requested on all four
services; Grafana drops all capabilities. These settings require runtime acceptance
with the pinned images. No shared broker or existing production collector is changed.


### Security acceptance (037A.3)

The isolated AMD64 acceptance 037A.2-R3 passed on 2026-12-06: authenticated MQTT,
role ACLs, both telemetry smoke tests, repeat bootstrap with unchanged `.env`,
repeat ingestion, all four configured `no-new-privileges` settings and Grafana
capability drop. The accepted candidate required normalization of public bind
file modes. This is standalone acceptance, not live production hardening.

To distribute a standalone package, use `python3 package.py /tmp/vatiolens-standalone.tar.gz`
from this directory (choose a new output path). The package is private on disk
and contains only explicitly listed public distribution files. Archive directories
use 0755, scripts 0755 and public configuration files 0644 even under umask 077.
Extract into a private workspace preserving the archive member modes (for example,
`tar -xzf /tmp/vatiolens-standalone.tar.gz --same-permissions -C /path/to/private-workspace`
as its owner on GNU tar). For a direct Git checkout, ensure public bind files are
0644 and provisioning/dashboard directories 0755 before bootstrap, particularly
if the checkout was created under a restrictive umask. Do not normalize secret
files: `.env` must remain 0600, `.mqtt-auth/` 0700 and the broker password file
0640 owned by 1883:1883. Never include these in distribution archives.

Remaining security work: authenticated live collectors and TLS/secure transport
for remote MQTT; migration of the shared anonymous broker only after a complete
client dependency inventory; removal of the shared Grafana administrative token
only after all dependencies (including UI-managed datasources) are verified;
review of unrelated shared-service environment secrets. The edge process was
observed running non-root without effective capabilities, but namespaces were
not verified, NoNewPrivs and Seccomp were disabled, and software inspection does
not prove physical TX isolation. No live collector or shared service was changed.

This is the historical InfluxDB profile, not the current SQL-primary installation. See [standalone SQL](../standalone-sql/README.md) and [current status](../../docs/current-status.md).
