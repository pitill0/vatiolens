# Apache rollups, archives and Community scheduling

The default storage edition is Apache 2.0. Community is an explicit, optional
TSL optimization, not a requirement for collectors, storage, Grafana or the API.
Neither edition expires raw data by default. Keep the existing raw queries until
historical query routing is designed and accepted. This iteration does not
activate lifecycle jobs, install cron, or change the reference host.

## Apache rollups

`oss_rollups.py` creates five ordinary tables in `analytics_oss` from the exact
canonical definitions in `aggregates.sql`. Initialization is explicit and fails
if that schema already exists. The script refreshes one **completed Madrid
calendar day** per transaction with a repeatable-read snapshot and a transaction
advisory lock. Subdaily buckets are UTC; calendar boundaries are calculated with
`zoneinfo` (including 23/25-hour days). Every refresh replaces that day's rows,
never adds totals on top of existing totals. NULLs and grouping dimensions retain
canonical semantics. A sealed day fails closed, including if late data arrives.
No API endpoint or Grafana historical routing is changed.

```sh
python3 deploy/timescaledb/lifecycle/oss_rollups.py --sudo \
  --container svc-timescaledb --log-dir /PRIVATE/lifecycle --init
python3 deploy/timescaledb/lifecycle/oss_rollups.py --sudo \
  --container svc-timescaledb --log-dir /PRIVATE/lifecycle --recent-days 7
```

Backfill older days explicitly with `--day YYYY-MM-DD`, reviewing parity and
runtime. A scheduler may invoke the rolling refresh as shown below. The operator
must alert on failures, including a sealed day; do not silently skip failed days.
Rollups are bounded but recomputation reads raw rows; concurrent ingestor inserts
are picked up by subsequent refreshes. Rollups are not continuous aggregates.

## Portable archives

`archive.py` exports one closed Madrid day for one source table using ordered
full-row PostgreSQL CSV (including nanosecond timestamp, payload, hash, received
at, and provenance). It publishes a private gzip bundle atomically with schema,
columns, row count, compressed and uncompressed SHA-256. It has no deletion or
production restore command. Export both tables as needed; exports are independent
MVCC statements, not an atomic two-table snapshot. Keep the logical backup as the
primary recovery mechanism. Archive files contain sensitive telemetry.

```sh
python3 deploy/timescaledb/lifecycle/archive.py --sudo --container svc-timescaledb \
  --output /PRIVATE/archives --table grid_telemetry --day YYYY-MM-DD
python3 deploy/timescaledb/lifecycle/archive.py --verify /PRIVATE/archives/BUNDLE
```

The disposable gate tests selective restoration via a plain temporary rowstore
staging table, exact schema and bounds checks, conflict rejection and idempotent
reinsertion of missing rows only. Before Community expiry it verifies each
archive against a physical temporary rowstore snapshot of explicit source
columns without issuing telemetry writes. Comparisons are null-safe and cover
all columns; verification requires a complete day, not just matching keys.
This avoids joining a compressed hypertable directly to staged archive rows.
After expiry it rejects incomplete-day verification, restores and replays each
archive, checking full fingerprints; replay skips INSERT when no keys are missing.
SQLSTATE, source-code location and fixed phase/category diagnostics are reported without raw SQL errors
or telemetry values; detailed stderr remains private.
It checks a late MQTT arrival after synthetic expiry, rejects refresh on a sealed
day, rehydrates original rows, then explicitly unseals and refreshes the day.
Sealing/expiry is not an operator command yet: a future production workflow needs
an atomic verified archive-to-expiry contract, fencing or reconciliation of late
writes, adequate independent backup, and explicit operator approval. Ordinary
INSERT does not reject a late observation in a sealed day. Never unseal until all
archived raw records are restored and verified.

## Community scheduler and retention boundary

The isolated gate schedules all five refresh and both columnstore policies using
`alter_job(next_start=>...)`, polls actual background job success counters, and
checks materialization and compression effects. It drops only old synthetic
chunks outside the seven-day refresh horizon, runs refresh jobs again and checks
that historical aggregates remain unchanged. It then rehydrates the archive and
compares all data fingerprints. See [retention with continuous aggregates](https://www.tigerdata.com/docs/learn/data-lifecycle/data-retention/data-retention-with-continuous-aggregates).
Do not refresh a continuous aggregate across expired raw history. Local-day
buckets can cross UTC chunk boundaries; the synthetic gate deliberately uses
midday samples, not arbitrary real history. Production expiry requires a separate
alignment and completeness gate. No automatic retention job is created.

## Backup schedule and retention proposal

The existing [backup tool](recovery.md) now fingerprints OSS rollups and sealed
calendar days in addition to raw and native continuous aggregates. Use daily
logical backups and keep at least seven daily, four weekly and twelve monthly
verified bundles as a **proposal**, not an automatic deletion policy. Copy to an
independent destination and perform restore drills; do not expire the last
verified restore point. Size the repository separately from hypertables.

Example cron entries, only after explicit deployment approval and creation of
private log paths. Use absolute paths and an authorized Docker account; do not
grant blanket passwordless sudo for scheduling. Keep backups before any expiry.

```cron
30 3 * * * /usr/bin/python3 /ABS/repo/deploy/timescaledb/lifecycle/backup.py --sudo --container svc-timescaledb --output /PRIVATE/backups >> /PRIVATE/backup.log 2>&1
10 * * * * /usr/bin/python3 /ABS/repo/deploy/timescaledb/lifecycle/oss_rollups.py --sudo --container svc-timescaledb --log-dir /PRIVATE/lifecycle --recent-days 7 >> /PRIVATE/rollup.log 2>&1
```

No production scheduling, expiry, archive pruning, full cluster-role recovery,
Community-to-Apache downgrade, or independent-copy restoration is certified by
this block. Existing dashboards and API still query raw history.

Reference monitoring and backup scheduling have since been verified, along with bounded NAS recovery. This does not authorize raw expiry, rollup scheduling or automatic archive pruning. See [current status](../../../docs/current-status.md).
