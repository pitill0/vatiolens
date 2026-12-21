# Architecture

![Independent data paths](../assets/architecture/data-paths.svg)

## Acquisition

The Eastron grid path observes existing Modbus RTU request/response pairs using a physically receive-only tap. The native Go process decodes the observed profile, aggregates windows and publishes MQTT. It is not a second bus master. The Deye inverter path uses a separate cooperative local network protocol with bounded timing decisions; it is not receive-only at the network layer. See internal research records (not distributed) and [hardware](hardware.md). Do not run competing native and OCI inverter processes.

## Transport and storage

Both sources publish separate versioned MQTT topics. The Go subscriber commits to dedicated PostgreSQL 17 / TimescaleDB OSS and acknowledges after SQL commit. Grid uses a segment spool and Inverter a file spool in the reference deployment; both are bounded, optional in portable profiles and scoped to their MQTT destination. Grafana reads SQL directly; PostgREST exposes a separate read-only API consumed by the embedded VatioLens Web backend. Browser traffic does not access SQL or the API signing key directly. The historical Telegraf / InfluxDB path was an independent consumer used for migration, not synchronous replication. Imported rows have explicit provenance and are not original MQTT payloads. See [ADR 0011](decisions/0011-dedicated-timescaledb.md), [ADR 0014](decisions/0014-sql-primary-reference.md) and the [reference cutover](../deploy/grafana-sql/cutover.md).

## Network and trust boundaries

The standalone Mosquitto/Telegraf/InfluxDB/Grafana profile has a separate experimental security acceptance. The reference installation uses an existing broker and separate SQL stack. The SQL network is internal; the ingestor also attaches to the broker network, and reference Grafana attaches to SQL without publishing a database port. PostgREST joins the SQL network, exposes `api_v1` using scoped JWT roles and publishes no host port. No public API proxy is configured. The shared PostgreSQL instance is not a dependency. See [ADR 0012](decisions/0012-read-only-postgrest.md) and [security](security.md).

## Semantics and lifecycle

Acquisition, transport, storage and presentation have separate lifecycles. Missing grid values may be NULL; storage does not infer a sign conversion or certify energy balance. Web may present an explicitly enabled candidate directional profile, keeping original source labels and missing values intact. Daily inverter counters are interpreted using Europe/Madrid; the final sample is not necessarily the final daily total. See [telemetry](telemetry.md) and [API](api.md). Docker Compose has been validated on AMD64; portable design is not proof of all architectures or container engines.

The [current status](current-status.md) separates the installed shared MQTT path from the dedicated TLS broker candidate. Web is loopback-only on a distinct access bridge plus the private SQL network; it shares JWT signing authority with PostgREST. Private HTTP and egress remain open. The dedicated MQTT broker is not yet installed.
