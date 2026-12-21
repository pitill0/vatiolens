# Parallel SQL dashboard on the reference Grafana

**Historical reference-site record.** The original automated deployment launcher is not part of the public distribution. The public `tools/grafana_sql_runtime.py` is a library of configuration checks and provisioning-data helpers, not an installer. Use the [standalone SQL profile](../standalone-sql/README.md) for a supported source-based deployment; the procedure and rollback below record the previously qualified reference site.

The historical reference deployment tool provisioned the existing generated `energy.json` as a separate dashboard (`vatiolens-energy-sql-v1`), using a dedicated login and datasource (`vatiolens-timescale-v1`). It does not replace the original dashboard or stop InfluxDB, Telegraf, the SQL ingestor, or PostgREST.

## Reference deployment procedure

Run the 038A.1 runtime acceptance launcher from the internal development host, against the consolidated R3 dashboard commit, with a Grafana server administrator account. The launcher transports a candidate repository archive to the reference server, executes the tool with an interactive terminal for sudo and Grafana authentication, and returns reports. Credentials are not written to reports or passed as command arguments.

The tool expects the reference private `vatiolens-timescale_sql` Docker network, a running `svc-grafana`, its existing provisioning bind mounts, and the shared Compose project in `~/docker`. It adds an automatically loaded Compose override only if no override already exists and the effective Compose configuration changes solely by attaching the private network to Grafana. It also attaches the running Grafana container to that network without recreating it; the added network has lower default-gateway priority. An explicit Compose invocation with `-f` must include the generated override. No database port is published. This is reference-host integration, not the standalone deployment profile.

`role.sql` creates a dedicated login with column-level SELECT grants on the two telemetry hypertables, no writer privileges, no raw MQTT payload access, a 15-second statement timeout and read-only transactions by default. The randomly generated SCRAM password is stored in the Grafana provisioning file with mode 0640 and ownership 472:0. The SQL connection uses the private Docker network without TLS; protect provisioning files and backups, and do not treat Docker network isolation as transport encryption. Grafana users with access to the datasource may issue arbitrary read queries permitted by this role, not just the predefined panels.

The datasource is non-default and provisioned as non-editable. Grafana administrator reload endpoints apply the new configuration without a container restart. The tool checks the live datasource identity, actual SQL login/database/read-only state, provisioned dashboard targets, 35 runtime queries and four metadata codes, original dashboard identity, shared container identity, SQL/API container identity, and source freshness. Runtime acceptance is distinct from the earlier frozen SQL/Flux value comparison; it verifies successful execution and numeric data, not a second exact value comparison. Visual acceptance and a real recreation test remain separate gates.

## Rollback

On a caught deployment failure, the tool attempts to remove only its newly created dashboard and datasource, disable and remove its dedicated SQL role, disconnect its added network membership, and remove its own unchanged override. The original dashboard and services are not deleted or restarted. Inspect the report for individual `ROLLBACK` results; a failed cleanup or abrupt process/host termination may leave partial state. Do not retry blindly if any candidate path, UID or role remains. The preflight deliberately refuses pre-existing candidate resources.

For an intentional rollback after successful acceptance, use Grafana server admin credentials to remove the SQL dashboard file, reload dashboard provisioning and verify the SQL UID is absent (delete only that UID if necessary). Replace the SQL datasource provisioning file temporarily with a `deleteDatasources` entry for `VatioLens TimescaleDB` in its original organization and reload datasource provisioning; then remove that file. Disable `vatiolens_grafana`, terminate only its sessions, `DROP OWNED BY vatiolens_grafana` in `vatiolens`, then drop that role. Disconnect only `svc-grafana` from `vatiolens-timescale_sql` and remove the generated override if it still contains only the VatioLens network addition. Verify the original dashboards and source freshness. Do not remove the private SQL network, shared services, or telemetry data.

Historical import, SQL grid diagnostics, the standalone SQL deployment, and retiring the InfluxDB path were outside the original runtime candidate.

The 038A.1 historical import has since passed; 038A.2 promotes this SQL dashboard without changing its UID or queries. See [reference cutover](cutover.md) for the current transition. The rollback above describes the original installation step, not the later cutover rollback.

This is the historical parallel-dashboard procedure. The reference SQL-primary cutover has passed; see [cutover](cutover.md) and [current status](../../docs/current-status.md). Do not reactivate Telegraf merely for routine checks.
