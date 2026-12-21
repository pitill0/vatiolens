# ADR 0014: TimescaleDB as the primary storage path

Status: accepted decision; 038A.1 validated on 8 December 2026; 038A.2 reference cutover accepted. ADR 0013 is reserved for the source-driven documentation decision.

## Context and decision

The parallel path was a migration strategy, not an architectural requirement. The SQL ingestor, authenticated PostgREST and direct Grafana PostgreSQL datasource have passed reference acceptance. Historical import reconciled 440,929 records, inserting 266,100 missing records, with a second run inserting zero. Native MQTT payloads remain distinct from InfluxDB field snapshots.

Use MQTT, the Go ingestor and dedicated TimescaleDB as the reference data path; use PostgREST for programmatic reads and Grafana directly over SQL for optional visualization. Neither InfluxDB nor Telegraf is required by this path. Keep the legacy bucket, configuration and dashboards for recovery; do not delete shared infrastructure. The reference cutover may stop Telegraf only after establishing that its entire active configuration is exclusively VatioLens; otherwise it must refuse and require a separately reviewed selective reload. A stopped service is placed behind an opt-in Compose profile. Never stop the shared broker, InfluxDB or Grafana to prove independence.

## Consequences

The 038A.2 gate checks final catch-up, SQL-only freshness, new native rows, API and Grafana while legacy ingestion is stopped. See [cutover](../../deploy/grafana-sql/cutover.md). Legacy Influx dashboards are historical after the switch; a separate SQL Grid diagnostics dashboard was generated and qualified in isolated 038B.3b. The standalone InfluxDB stack remains a historical profile; 038B supplied a self-contained SQL distribution. No general portability, retention, scheduled backup or continuous availability claim follows from a reference-host cutover.
