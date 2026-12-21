# Installation and deployment profiles

This is experimental software. Start with disposable instances, not existing household infrastructure. Read [hardware](hardware.md) and [security](security.md) first. Provision a correct clock, network, unique source and MQTT client IDs, and a qualified, independently verified physical RX-only meter tap. Never send test traffic on an operational control bus.

## Select a profile

| Profile | Entry point | Boundary |
|---|---|---|
| Native grid edge | [CRUX package](../deploy/crux/README.md) | Serial access, non-root runtime |
| Inverter edge | [Rootless OCI](../deploy/crux-inverter-oci/README.md), [generic OCI](../deploy/docker-inverter/README.md) | Cooperative acquisition, no competing process |
| SQL standalone server | [SQL Compose bootstrap](../deploy/standalone-sql/README.md) | Minimal or optional Grafana; dedicated project, loopback only |
| Legacy Influx/Grafana standalone (experimental) | [Standalone bootstrap](../deploy/standalone/README.md) | Private experimental stack, authenticated MQTT |
| Independent SQL path | [TimescaleDB bootstrap](../deploy/timescaledb/README.md) | Existing MQTT network; no SQL host port |
| External MQTT and SQL | [External ingestor](../deploy/external-sql/README.md) | Existing isolated networks, operator-managed infrastructure |
| Private Web | [Web UI](web-ui.md) | Supervised loopback/SSH; internal API required |
| Internal API | [PostgREST bootstrap](../deploy/postgrest/README.md) | Existing private SQL network; JWT |

The generic edge collectors support the authenticated standalone broker using their dedicated MQTT credentials. Do not weaken ACLs to make this work. Smoke tests use dedicated credentials and topics. For synthetic-only exploration use a separate [SQL demo workspace](../deploy/standalone-sql/demo.md).

## SQL and API sequence

On a Docker Compose host (with Bash and Python 3), build the SQL ingestor from the repository root using the documented Dockerfile; its build stage runs tests and vet. Copy the deployment files to a **new** persistent directory; configure the broker network, broker URL and unique subscriber identity, then bootstrap as documented. Set `VATIOLENS_SUDO=1` on sudo-managed hosts. Select verified image identities; the acceptance used PostgreSQL 17.12 / TimescaleDB OSS 2.32.2 and PostgREST 14.17. Do not point the migration at an unrelated PostgreSQL instance.

After verifying SQL ingestion, copy the PostgREST deployment directory to a separate persistent directory. Set `POSTGREST_IMAGE` to a verified image digest, `SQL_NETWORK` to the actual SQL network, and `API_DB_HOST` to the dedicated database container name if different from the default. Run `python3 bootstrap.py` from that directory. It applies migration 002 and retains credentials on subsequent invocations. Do not expose port 3000 publicly. Validate with the documented API tests on a disposable restored database; production checks must be read-only.

## Reference installation conventions

The reference host uses `svc-timescaledb`, `svc-vatiolens-ingestor` and `svc-postgrest`, with dedicated Compose projects and protected persistent directories. The SQL reference path uses existing MQTT and Grafana. Legacy InfluxDB data and configuration are retained; the reference-only cutover stops Telegraf only if the active configuration is exclusively VatioLens. See [cutover](../deploy/grafana-sql/cutover.md). These names are defaults or reference conventions, not mandatory portable host settings. Avoid copying local IPs, secrets, device paths or private evidence into distributed configuration.

## Acceptance

Check SQL freshness before and after deployment; compare InfluxDB only while the legacy path is active; verify common-window parity, SQL privileges, JWT rejection, and no published SQL/API ports. Test outages and write rejection only in disposable environments. See [validation](validation.md) and [operations](operations.md). A full fresh-host integrated distribution and ARM64 server acceptance remain open.

For independent edge deployment and native Linux/OCI configuration, see [generic edge collectors](../deploy/edge/README.md).

## Current readiness

The reference uses native Grid Segment and OCI Inverter File spools; provision private namespaces and verify actual storage before enabling them on another host. See [edge spool](edge-spool.md), [transport TLS](transport-tls.md) and [current status](current-status.md). The dedicated TLS broker and strict SQL migration are prepared but not deployed; follow the separate [migration gates](transport-migration.md), not a direct replacement of the shared broker. The legacy collector-only Compose profile is historical; prefer the generic edge profiles for current optional TLS and spool settings.
