# SQL energy dashboard

The SQL dashboard is the primary reference energy view after the 038A.2 cutover gate. The original dashboard is retained for archive and rollback.

- `energy.json`: generated dashboard, UID `vatiolens-energy-sql-v1`.
- Datasource UID: `vatiolens-timescale-v1`, Grafana PostgreSQL plugin, code mode.
- Regenerate using `python3 tools/build_sql_dashboard.py`; validate using the same command with `--check` and `python3 tools/test_grafana_sql.py`.
- Historical reference gate (site runner not distributed; reusable comparison functions remain in `tools/grafana_sql_parity.py`): using existing read-only SQL role and scoped Influx reader. It checks all 35 targets at a frozen cutoff and a ten-minute common history interval with one-minute bins. No telemetry values or credentials are included in the report. SQL history must cover the selected interval.

The 31 data panels retain original layout, units, labels and quality mappings. Live and daily stats use the latest non-null observation; the daily boundary is Europe/Madrid. History uses end-labelled bins, a minimum one-second interval and a bounded point count; empty bins are NULL. Means are arithmetic means of stored windows, as in the original Flux panel, not time-weighted power averages. SQL microsecond timestamps are compared with the original nanoseconds to within one microsecond. Raw signs remain unverified. The old grid diagnostics link remains omitted because it points to the legacy UID. The new diagnostics dashboard has its own SQL UID.

## Reference acceptance and remaining gates

038A.1 validated all 35 queries in direct SQL/Flux comparison and in the Grafana runtime, followed by visual acceptance and historical import. See [runtime](runtime.md), [historical import](../timescaledb/history.md), and [cutover](cutover.md). Standalone SQL deployment and recreation were accepted in 038B.1-R2. SQL Grid diagnostics passed isolated runtime checks (51 combined targets in 038B.3b); reference deployment is separate. Keep SQL private; do not publish port 5432.

## Grid diagnostics

`grid.json` is generated from the original grid dashboard by `python3 tools/build_grid_sql_dashboard.py`. Its UID is `vatiolens-grid-sql-v1`; all 13 panels and 16 targets use the existing restricted SQL datasource. Aggregation covers the selected time range; the time series show individual stored windows, so select a short range for high-frequency data. Empty SQL counts are zero, while missing measurement values remain NULL. The last sample age uses original nanoseconds. Raw sign remains unverified.

The standalone observability profile provisions both dashboards; the isolated demo derives a synthetic-only variant of each. For an existing reference Grafana with the SQL datasource and grants already installed, stage `grid.json` in its existing dashboard provisioning directory as a readable, uniquely named file, check for UID collisions, reload dashboard provisioning and verify all targets. Do not overwrite or delete the legacy UID. This migration candidate does not change the live reference Grafana.


## Optional grid energy analysis

See the [grid energy analysis guide](../timescaledb/energy-cache/README.md) for the opt-in persistent energy cache and dashboard.
