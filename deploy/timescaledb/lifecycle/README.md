# SQL lifecycle: opt-in 038C.1 candidate

The reference schema already uses one-day raw hypertable chunks. Keep that
interval until observed index size, RAM and chunk measurements justify a change.
The [retention ADR](../../../docs/decisions/0009-tiered-retention.md) remains the
long-term design, not an enabled expiration policy.

## Edition boundary (explicit opt-in)

The canonical standalone and reference deployment use the Apache-only image.
Hypertables and read-only sizing work there, but continuous aggregates,
columnstore and scheduled policies require Community Edition under the
Timescale License (TSL), a source-available license with service restrictions.
See the [edition comparison](https://www.tigerdata.com/docs/get-started/choose-your-path/timescaledb-editions)
and [license terms](https://www.tigerdata.com/legal/licenses).
The advanced lifecycle scripts reject Apache-only mode before DDL.
No change to the default image, production or project's own license is implied.
An Apache-only rollup/archival implementation remains a separate future option;
this candidate does not provide equivalent lifecycle automation on Apache-only.

The isolated gate requires explicit `VATIOLENS_ALLOW_TSL=1`, pulls the matching
Community release tag, verifies its resolved digest and actual database image,
and checks `SHOW timescaledb.license` before the benchmark. The tag is only used
for resolution; the test override uses the resolved digest and records it in
the report. It never replaces the canonical Compose file or a production image.

## Sizing and columnstore

`tools/lifecycle_sql.py` provides bounded read-only sizing queries for both raw
hypertables. The gate reports row count, allocated hypertable bytes (table,
indexes and TOAST), chunk count and observed span; the projection assumes one
source at one-second grid / thirty-second inverter cadence. It excludes WAL,
backups, aggregate storage and growth headroom. It is not a storage guarantee.
Measure actual production over 24 h, 7 d and 30 d before capacity planning.

`columnstore.sql` configures segmenting by source and ordering by time and
message ID (all primary-key columns are covered). No chunk interval change,
chunk merge or raw expiration. On a disposable instance, manually convert closed
chunks and compare every raw row fingerprint, including original payload,
message ID, nanoseconds and provenance. The synthetic benchmark uses copies of
one valid fixture per source; its compression ratio is not representative of
real variable telemetry. Load a full UTC day in 24 bounded one-hour transactions
per source, materializing each prepared composite before expansion and checking
the inserted count per batch. A failed batch aborts acceptance; no partial
benchmark is accepted. Late and duplicate MQTT messages are exercised against
converted chunks.

## Aggregates

`aggregates.sql` installs five materialized-only continuous aggregates under
`analytics`, with explicit opt-in, an empty initial state, and read access only
for the existing telemetry reader (not the API or Grafana roles). It is a
one-time transactional installation; rerunning is intentionally rejected.
No existing query or ingestion contract is changed.

| View | Resolution | Semantics |
|---|---|---|
| `grid_1m` | 1 min UTC | Directional estimates, extrema, sample weight, coverage, counts |
| `grid_15m` | 15 min UTC | Same as above |
| `grid_daily` | Madrid calendar day | Same as above; 23/25-hour days |
| `inverter_1m` | 1 min UTC | Observed power and SOC mean/min/max, counts |
| `inverter_15m` | 15 min UTC | Same as above |

Each aggregate groups by source, schema, quality, sign convention and record
origin; inverter also keeps correlation and acquisition mode. Grid weighted
mean is `sum(power_sample_sum) / nullif(sum(power_sample_weight),0)` across
compatible groups. Null powers contribute no weight. Decimal sums use numeric
casts of stored double values. Estimates are assigned to the observation-time
bucket; coverage is the sum *reported* by windows, not overlap-corrected elapsed
time. Missing buckets are absent, not zero. No import/export sign inference,
energy interpolation, summation of inverter daily counters, or complete energy
balance is implied. Late data outside the refresh horizon needs explicit
reconciliation. Direct-from-raw aggregates cannot be refreshed over expired raw
intervals without losing historical detail: the retention gate must solve that
before any expiration is enabled.

## Acceptance and future activation

On a disposable copy using PostgreSQL 17 / TimescaleDB 2.32 Community, the gate installs
and refreshes the views, checks raw/aggregate equality, checks weighted means,
NULLs, absent bins and DST, converts closed chunks, repeats parity, and exercises
late and duplicate MQTT delivery. It checks all existing Grafana and API gates.
`policies.sql` registers five refresh jobs (7-day lookback) and two columnstore
jobs (14-day age), with first scheduled execution one hour after registration.
The gate checks registration only, not scheduled execution. No retention jobs.

Do **not** apply these scripts to production as part of 038C.1. Before future
activation: take a verified logical backup, rehearse restore with the new
objects, measure space/headroom, schedule a maintenance window, backfill in
bounded aligned intervals with `CALL refresh_continuous_aggregate(...)`, verify
parity, then review each job and schedule. Preserve raw data until tiered
retention, late arrival handling, export/restore and aggregate completeness are
accepted. Rollback of the columnstore requires converting affected chunks back
with `convert_to_rowstore`, not just disabling the policy. Remove policies
before removing candidate views; never use CASCADE on shared schema objects.

See the [TimescaleDB columnstore reference](https://www.tigerdata.com/docs/reference/timescaledb/hypercore)
and [continuous aggregates reference](https://www.tigerdata.com/docs/reference/timescaledb/continuous-aggregates).

See [logical backup and recovery](recovery.md) for the 038C.2a bundle, restore and real-data benchmark.

See [Apache rollups, archives and scheduler acceptance](retention.md) for 038C.2b.

See [operational monitoring and backup scheduling](monitoring.md) for 038C.3.

See [dedicated monitor SQL identity](monitor-security.md) for the Apache check-only security profile.

See [supervised systemd activation](operations.md) for root-owned runtime installation and optional Kuma integration.

The reference OPS check/backup timers are active; lifecycle aggregation/expiry remains opt-in and not generally authorized. See [current status](../../../docs/current-status.md) for field evidence and recovery limits.
