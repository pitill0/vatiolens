# Operational monitoring and non-destructive backup scheduling (038C.3)

The Python 3.11+ standard-library tool [`monitor.py`](monitor.py) runs on the
Docker host. It uses the existing local database administration path (Docker
exec as the PostgreSQL owner); it does not expose a SQL or HTTP listener. SQL
checks use read-only transactions, bounded statement/lock timeouts and a
bounded recent window. It does not initialize rollups, change policies, delete
backups or expire data. A dedicated least-privilege monitoring identity and
remote API end-to-end monitoring remain separate hardening tasks.

## Health check

From the trusted checkout on the database host (adapt to your deployment):

```sh
python3 deploy/timescaledb/lifecycle/monitor.py check --sudo \
  --container svc-timescaledb \
  --backup-dir "$HOME/docker/svc-timescaledb/backups/lifecycle" \
  --log-dir "$HOME/docker/svc-timescaledb/monitoring" \
  --service svc-vatiolens-ingestor --service svc-postgrest \
  --verify-integrity
```

The default expected sources are `grid-meter-01` and `inverter-01`; override
with `--grid-source` and `--inverter-source`. The JSON report omits payloads,
credentials and the push URL. Exit 0 means no FAIL check, exit 1 means a failed
check or a delivery/configuration error. WARN is informational and does not
trigger a DOWN heartbeat. `NOT_CONFIGURED` does not mean a successful job.

| Check | Default / interpretation |
|---|---|
| Database | Expected schema 1–3, edition Apache or Community, SQL reachable |
| Telemetry freshness | Grid 30 s, inverter 120 s; reject clocks >5 s ahead |
| Recent continuity | Distinct timestamps over 10 min; gaps >10 s / 120 s or insufficient samples WARN; not a loss counter |
| Capacity | Database and hypertable bytes, actual PGDATA and backup filesystem free space; minimum 2 GiB configurable with `--minimum-free-gib` |
| Backup | Newest published bundle must exist and be at most 30 h old; configurable `--backup-hours` |
| Backup integrity | Size/metadata on ordinary checks; actual SHA-256 with `--verify-integrity` |
| OSS | Optional six-table inventory (five rollups and sealed days); latest nonempty bucket at most 3 days old; `--require-oss` makes absence fail |
| Community | Five native aggregates and seven enabled jobs with successful recent runs (max of 1 h and 3 job intervals); `--require-jobs` makes absence fail |
| Archives | Optional `--archive-dir`; count bundles; `--verify-integrity` checks every bundle and counts paired days; no expiry authorization |
| Services | Optional `--service` for each exact container; running and healthcheck healthy if configured, restart counts reported |

A running PostgREST container is not proof of API authentication or query
correctness. Use the existing [PostgREST acceptance](../../postgrest/README.md)
for end-to-end tests. Continuity measures internal gaps in the observed window,
not completeness at its edges, packet loss or physical acquisition accuracy.
Compare database/hypertable sizes in successive saved JSON reports to track
actual growth; do not infer free capacity from database size alone. An empty
archive inventory is a warning; the inventory does not prove that every sealed
day has a matching independent archive. A successful latest backup checksum is
not a restore drill; keep the [recovery procedure](recovery.md).

Use a frequent lightweight check without `--verify-integrity`; run the full
integrity scan separately at an appropriate off-peak cadence. The scheduler
also hashes the most recent backup before deciding to skip. All diagnostic
files and reports are private; configure rotation and disk usage monitoring
for logs. No telemetry values are sent to the alert destination.

## Backup scheduler

`backup-if-due` is a one-shot, restart-safe tick (suitable for cron or a timer).
`schedule` is a foreground periodic runner, default hourly polls, with the
same tick. Both use a separate nonblocking schedule lock and the existing
backup writer lock. A missing bundle or one older than 24 h triggers the
consistent snapshot backup; a valid recent bundle skips. A corrupt newest
bundle, invalid permissions, insufficient free space or backup failure exits
nonzero; it never silently deletes or replaces the damaged restore point.
The configured interval is an age threshold, not a strict RPO guarantee.
No automatic pruning is implemented. Test restore and maintain independent
copies before any [retention](retention.md).

```sh
python3 deploy/timescaledb/lifecycle/monitor.py backup-if-due --sudo \
  --container svc-timescaledb \
  --backup-dir "$HOME/docker/svc-timescaledb/backups/lifecycle" \
  --log-dir "$HOME/docker/svc-timescaledb/monitoring"
```

For a supervised foreground runner substitute `schedule --poll-seconds 3600`
for `backup-if-due`. The runner exits on failure; configure supervisor alerting
and bounded restart/backoff. Do not run both scheduling mechanisms on the same
path. Manual invocation with an interactive sudo session is not equivalent to
unattended authorization. Test under the exact service identity.

## Host scheduling (explicit opt-in)

For cron, use absolute paths and an already-authorized Docker service identity.
Do not add blanket passwordless sudo or grant Docker group membership just to
run this job. Pre-create private directories and logs. A root-managed systemd
service is another option: install the trusted lifecycle Python files into a
root-owned directory (not a user-writable checkout), run as root with a
separate root-owned 0700 backup directory, and use `backup-if-due` in an hourly
persistent timer. Include that path in the independent backup plan; do not
change ownership of the existing operator's bundles. Example for an existing
Docker-authorized service account (replace all absolute paths):

```cron
0 * * * * /usr/bin/python3 /ABS/lifecycle/monitor.py backup-if-due --container svc-timescaledb --backup-dir /PRIVATE/backups --log-dir /PRIVATE/monitoring >> /PRIVATE/backup-schedule.log 2>&1
*/5 * * * * /usr/bin/python3 /ABS/lifecycle/monitor.py check --container svc-timescaledb --backup-dir /PRIVATE/backups --log-dir /PRIVATE/monitoring --push-url-file /PRIVATE/kuma-health.url >> /PRIVATE/health.log 2>&1
```

This acceptance does not install cron, systemd units or a production monitor.
The isolated gate executes the actual foreground scheduler with two ticks and
restarts it; the same tick is used in the cron example. It tests failure
conditions without stopping production, plus Community job monitoring in a
networkless clone when explicitly opted in.

## Uptime Kuma / Telegram (optional)

Create a Push monitor with an interval longer than the check cadence (e.g.
10 minutes for a check every 5 minutes). Assign the existing infrastructure
Telegram notification in Kuma. Store only the push URL up to and including
the token (`https://HOST/api/push/TOKEN`, without query parameters) in a
private 0600 file; do not pass it on the command line, commit it or upload it.
Append `--push-url-file /PRIVATE/kuma-health.url` to the health command.
HTTPS is required by default; `--allow-http-push` is an explicit exception
for a trusted isolated LAN, where the token is exposed to network observers.
The tool sends only `up`/`down` and a generic message, rejects redirects and
uses a bounded timeout. Missed heartbeats cover host/scheduler failures.
Test with a separate monitor before enabling production notifications. The
unit test sends both states to a real local HTTP test receiver; no real Kuma
monitor or Telegram notification is created by the gate. See the [Kuma Push
API](https://github.com/louislam/uptime-kuma/wiki/Internal-API).

The optional [dedicated Apache SQL identity](monitor-security.md) restricts check-only SQL access. Backups and Docker access retain a separate administrative boundary.

The later restricted monitor identity and root-owned OPS timers are installed in the reference profile; the earlier gate itself did not install them. See [operations](operations.md) and [field acceptance](../../../docs/field-acceptance.md). Certificate lifecycle tooling is qualified separately but not yet scheduled.

## Additive health contract v1 (shadow evaluation)

`health` adds a versioned classification of the monitored contract; it does not
certify WebUI or end-to-end API availability. `healthy`, legacy check values,
exit codes and Kuma delivery remain governed by the existing FAIL rule.
`health.status` is HEALTHY, DEGRADED, UNHEALTHY or UNKNOWN. Confirmed critical
failures take precedence over unavailable observations, then degradation. One
stale source degrades the contract; two confirmed stale sources are unhealthy.
Continuity warnings and recoverability failures remain visible. Missing or
failed observations are unknown, not successful; optional NOT_CONFIGURED is
neutral only when permitted by configuration. Source availability and recovery
remain UNKNOWN until separately observed. Reasons use stable codes, not raw
exception messages. The services map identifies positional service checks.
No new Kuma destinations or alert policy are activated by this change. Existing
reference installations require a separate reviewed upgrade, not reinstall.
