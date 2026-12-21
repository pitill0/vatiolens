# ADR 0015: Apache default and optional Community lifecycle

- Status: Accepted implementation direction; production rollup/expiry activation pending; reference monitor/backup active
- Date: 2026-12-09

## Context

Apache-only TimescaleDB lacks the native continuous aggregates and columnstore
used by the optional Community evaluation. The real-history restore benchmark
measured mixed rowstore/columnstore ratios of 3.107:1 (grid) and 2.387:1 (inverter),
not the higher synthetic ratios. See [recovery](../../deploy/timescaledb/lifecycle/recovery.md).

## Decision

Keep Apache as the default SQL edition. Offer Community (TSL) only with explicit
consent, documented licensing and an isolated acceptance path. Use common raw
contracts and canonical aggregation definitions. Apache uses bounded ordinary SQL
rollups and portable full-row archives; Community may use native refresh and
columnstore policies. Keep raw retention non-destructive by default; the tiered
periods in ADR 0009 remain planning parameters, not automatic expiry. No fixed
retention period is mandatory while storage allows full-resolution history.

## Consequences

Both editions share the collectors, ingestion, API and dashboards. Historical
query routing, production scheduling, independent backup restoration and safe
expiry with late-data fencing require separate acceptance. Native compressed
backups do not establish a supported downgrade to Apache. See [retention and
scheduling](../../deploy/timescaledb/lifecycle/retention.md).
