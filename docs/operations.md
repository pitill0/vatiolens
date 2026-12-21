# Operations and recovery

## Routine checks

Use the appropriate service directory, Compose project and protected `.env` for `docker compose ps`; prefix Docker with `sudo` if required. Inspect container state and bounded logs without exporting secrets. Check recent source timestamps, coverage and quality in Grafana, then SQL/API independently. Running containers do not prove freshness. Reference acceptance thresholds: grid 30 seconds; inverter 120 seconds. These are operational thresholds, not accuracy guarantees.

| Symptom | First action |
|---|---|
| Both sources stale | Check broker/network and subscriber health; distinguish storage failure from acquisition failure |
| Grid stale only | Check native collector, serial device and existing bus communication; do not inject traffic |
| Inverter stale only | Inspect rootless OCI state and logs as its runtime user; preserve exit reason before explicit start |
| SQL stale (legacy Influx fresh if enabled) | Check dedicated database health, ingestor logs and MQTT client identity |
| API unauthorized | Verify token role, audience, signature, expiration and clock; never share signing key |
| API slow or empty | Check source, time range, pagination, SQL health and bounded RPC limits |

The inverter OCI service uses `on-failure:5` and was updated without restarting acquisition in 037A.4. Four actual exit-code-1 restarts were observed on 11–12 December; the processes drained their file spools and Podman restarted them. The 13 December bounded initial-pattern recovery update is deployed, with its longer soak and physical recovery witness still open. After retries are exhausted investigate logs; do not repeatedly restart blindly. The native grid service is lifecycle management rather than a crash supervisor. Do not run competing collectors.

## Backup and restore

Run the dedicated SQL `backup.sh` as documented in [TimescaleDB](../deploy/timescaledb/README.md); protect dumps and `.env` separately, including API credentials and signing key. Live PGDATA file copies alone are not consistent database backups. Periodic scheduling and monitoring are installed in the reference profile; configure them explicitly on new deployments. A bounded NAS logical restore and encrypted off-host secret recovery passed; full host disaster recovery and independent media recovery remain open. InfluxDB requires its own compatible backup plan.

Restore into a new isolated PostgreSQL instance with matching TimescaleDB support. Create the extension, invoke `timescaledb_pre_restore()`, restore the logical dump with compatible tools and privileges, then invoke `timescaledb_post_restore()`. Reconcile roles/credentials and migration state before bringing up any API. Verify row counts, field values and read-only access. Never restore over a running production database as an acceptance test. The 037B.2 gate restored 3,557 rows; the circular foreign-key warning did not prevent that restore. This is not a complete disaster-recovery or RPO/RTO certification.

## Change and rollback

Take before/after freshness and container identity snapshots; compare common-window records. Stop only the newly added Compose project when rolling back a failed addition. Keep data and credentials. Do not use `down -v` on persistent installations. Additive migrations require a separately reviewed rollback plan; stopping PostgREST does not undo migration 002. Preserve logs privately. Scheduled logical backups and restricted monitoring have been verified in the reference installation; automatic production retention/expiry, alert-delivery coverage, full host recovery and reboot acceptance remain separate.

The [reference SQL cutover](../deploy/grafana-sql/cutover.md) retains the legacy bucket and dashboard for recovery; they are not live once the legacy service stops. Do not restart the legacy service merely to check normal SQL health.

## Spool and credential lifecycle

Read [edge spool](edge-spool.md) and [current status](current-status.md) before maintenance. Require a new terminal summary after stopping the intended writer, zero pending and uncertainty, reconcile SQL separately from MQTT ACK, retain the previous image/configuration and measure acquisition gaps. Do not open or edit an active spool. Preserve separate namespaces for changed transport or format. Encrypted off-host PKI, Web and primary SQL/MQTT candidate recovery are verified within limits; keep passphrases independent, test independent-media recovery, and never publish secret material. Certificate expiry tooling is qualified but periodic integration is pending. Never validate Mosquitto configuration against real persistence storage.
