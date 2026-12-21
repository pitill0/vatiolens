# ADR 0011: Dedicated TimescaleDB and independent MQTT ingestion

Status: accepted design; 037B.1 runtime acceptance passed on 6 December 2026; see [validation](../validation.md).

## Context

The existing InfluxDB/Grafana pipeline is operational. The reference server also hosts a
shared PostgreSQL 14 service. Installing TimescaleDB into that instance would
couple extension upgrades, resource use and recovery to unrelated applications.
VatioLens must remain independently installable.

## Decision

Deploy a dedicated PostgreSQL 17 / TimescaleDB OSS instance (`svc-timescaledb`)
and independent Go MQTT consumer (`svc-vatiolens-ingestor`). Use an external
MQTT network and an internal SQL-only network with no published SQL port. The
consumer subscribes to the existing v1 telemetry topics, never publishes or
changes physical acquisition, and never modifies Telegraf or InfluxDB.

Store the 16 grid and 24 inverter fields with their original meanings. The
hypertables partition by `observed_at` (one-day chunks); keep the exact source
UTC timestamp string, `observed_ns` and original JSON content. Nullable grid
power fields remain NULL. No sign normalization, correlation promotion or
energy recalculation is introduced. Identity is `(observed_at, source_id,
message_id)`; byte-identical redelivery is deduplicated and conflicting content
is rejected without overwriting existing measurements. An incoming message is
acknowledged only after its SQL transaction commits, including quarantined
messages. A separate bounded reason/hash quarantine avoids poison-message loops.

The writer can insert and read only identity/hash columns for conflict detection;
the future read role is NOLOGIN and can read the two telemetry tables, not
quarantine. PostgREST is deferred to 037B.2. Admin credentials are never given to
the ingestor. The broker's own ACLs must enforce subscription-only access in an
authenticated portable installation; the reference server's existing anonymous broker remains
unchanged and is not certified secure by this work.

## Consequences

A separate instance consumes resources and duplicates telemetry. Storage grows
until a retention strategy is validated; ADR 0009's tiered retention is not
implemented here and no automatic deletion is enabled. Use transaction-consistent
logical dumps, not live copies of PGDATA, for recovery. A persistent MQTT session
and QoS 1 allow redelivery only within the broker's queue, persistence and outage
limits; this does not guarantee end-to-end lossless capture or historical backfill.
The migration is forward-only and must be applied before the consumer starts.
Acceptance requires isolated failure/recovery tests plus real-source overlap and
production freshness gates. TimescaleDB and InfluxDB remain parallel.

Historical parallel deployment was superseded by the accepted [SQL-primary cutover](0014-sql-primary-reference.md); PostgREST and optional lifecycle are now implemented. See [current status](../current-status.md).
