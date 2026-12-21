# Supervised host activation (038D.1b.1)

The [restricted SQL monitor](monitor-security.md) and [backup scheduler](monitoring.md)
can run as separate systemd oneshot units on the dedicated Ubuntu reference
host. The acceptance uses actual transient units and timer triggers against
an isolated Apache database. It does not activate production, TLS, expiry,
backup pruning, or rollups. Community restricted monitoring remains separate.

## Privilege boundary and storage

Both host units run as root because Docker administrative operations are
root-equivalent. The **check** uses `vatiolens_monitor` for every SQL query;
the **backup** uses the existing administrative snapshot path. This is not a
host least-privilege boundary. No new Docker group memberships, passwordless
sudo rules or editable user checkout are used at runtime. The Python and SQL
files are installed as root-owned files in `/var/lib/vatiolens-ops/code`, inside
an owner-only state tree. The services use a fixed PATH, isolated Python,
read-only system mounts, private temporary storage, protected home directories
and bounded execution time. Docker socket authority remains administrative.

New bundles are under `/var/lib/vatiolens-ops/backups` (root:root, 0700), **not**
under the older `~/docker/svc-timescaledb/backups/lifecycle` path. Existing
backups are not moved or deleted. This avoids privileged services writing into
user-controlled directories. The current Duplicati scope is not assumed to
cover the new directory. Add a reviewed read-only off-host backup/export path
and verify restoration before relying on it for disaster recovery. Protect
state secrets separately; the SQL dumps do not contain the role passwords.

Both services require at least 8 GiB free (database/backup filesystems for
health checks, backup filesystem for creating a new bundle). This is only a
minimum floor, not a guarantee of backup completion. A backup can consume
more than this space; size and duration must be reviewed as history grows.
Backups accumulate until a separately approved retention procedure is used.
Private SQL diagnostic files and journal size should be monitored and rotated
by the operator. No automatic pruning is enabled.

## First-time activation (reference host only)

Use a trusted, verified copy of the accepted repository source. The installer
must be run explicitly by an administrator. Do not execute it from an
unreviewed or writable-by-other-users directory. It will refuse an existing
role, state directory, or unit file, and checks the schema, Apache edition,
source freshness and non-published database port before installing the role.
The units are installed but **not enabled** by the installer.

```sh
sudo /usr/bin/python3 -I -B deploy/timescaledb/lifecycle/operations.py install
sudo systemd-analyze verify /etc/systemd/system/vatiolens-ops-{backup,check}.{service,timer}
sudo systemctl start vatiolens-ops-backup.service
sudo systemctl start vatiolens-ops-check.service
sudo cat /var/lib/vatiolens-ops/last-check.json
sudo systemctl enable --now vatiolens-ops-backup.timer vatiolens-ops-check.timer
sudo systemctl list-timers 'vatiolens-ops-*' --all
```

The check timer runs one minute after activation and then one minute after the
previous check completes. The backup timer first runs after five minutes,
then hourly after the previous backup tick completes. These are monotonic
timers, not wall-clock schedules. Each backup tick validates the most recent
bundle SHA-256 and creates a new snapshot when 24 hours have elapsed. A
corrupt bundle fails closed; the operator must investigate, not silently
remove it. The check uses metadata-only backup checks and requires a successful
backup tick in the last two hours. Hashing is therefore hourly, not every
minute. On boot the enabled timers run again, but boot acceptance remains open.
The report and backup status are atomically replaced, never published partially.

Inspect `sudo systemctl status vatiolens-ops-{check,backup}.service` and the
corresponding `sudo journalctl -u ...`. A stale status, failed invocation,
missing backup or stale telemetry fails health. A warning on continuity is
informational. A successful health check is not a full API or restore drill.

## Optional real Kuma push

Create a Push monitor in Uptime Kuma, with a heartbeat interval of at least
180 seconds and the existing Infra notification channel. The check sends UP
or DOWN with no raw telemetry. Missing heartbeats should also trigger an
alert. Configure the generated push URL locally through a hidden terminal
prompt, **never** paste it in chat, commands or reports. HTTPS with normal
certificate verification is the default. `--allow-http` is explicit opt-in
for an isolated trusted LAN only; a token sent over HTTP is not confidential.
Use the full base push URL without `?status=...` or other query parameters.

```sh
sudo /usr/bin/python3 -I -B /var/lib/vatiolens-ops/code/operations.py configure-kuma
sudo systemctl start vatiolens-ops-check.service
```

For an intentional real notification test, stop the check timer first and
ensure no check service is still running. In coordination with the operator,
use `operations.py test-kuma down`, check actual Kuma/Telegram delivery, then
`operations.py test-kuma up` and start the check timer again. These explicit
commands send a real DOWN/UP, not simulated telemetry. Always restore the
normal check afterwards. The token is in the root-owned 0600 `kuma.url` file;
no URL is logged. The URL installer refuses replacement. Rotation requires
stopping the check timer, revoking the old token in Kuma, moving the private
file aside and configuring a new one; do not copy it into evidence.

## Failure and rollback

Installation is deliberately first-time only, not a generic upgrade script.
If it fails after creating the state or role, inspect the root-private logs
and unit files. Do not rerun by deleting the state directory. Disable the
named timers before making any changes:

```sh
sudo systemctl disable --now vatiolens-ops-backup.timer vatiolens-ops-check.timer
sudo systemctl stop vatiolens-ops-check.service vatiolens-ops-backup.service
```

Keep all backups and secrets private. If required, a database administrator
can set `ALTER ROLE vatiolens_monitor NOLOGIN;` after stopping checks. The
operator must review grants and backup dependencies before dropping the role.
No database container is restarted by the activation. Do not change any shared
Mosquitto, PostgREST, Grafana or TimescaleDB transport configuration here.
TLS, certificate rotation, permanent activation, actual Kuma/Telegram delivery,
backup retention, off-host recovery and reboot acceptance remain distinct
checks. See [recovery](recovery.md) and [monitoring](monitoring.md).

The reference check and backup units were later verified installed and active; see [field acceptance](../../../docs/field-acceptance.md). This does not establish general reboot behavior, delivery of every alert or automatic data expiry. Do not rerun first-time installation against an existing state directory.
