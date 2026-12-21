# Dedicated Apache monitor identity (038D.1a)

The original [monitor](monitoring.md) uses local administrative `psql` through
Docker. The new check-only mode authenticates as `vatiolens_monitor` over
container-local TCP (`127.0.0.1:5432`) with a SCRAM password. It never uses an
administrative SQL session for the check. It requires the Apache edition,
canonical schema versions 1–3, and a dedicated deployment. Community job
visibility is not part of this restricted role; continue to use the existing
administrative monitor there until separately validated.

## Privilege boundary

The role is a non-superuser LOGIN with no inherited memberships, no database
or schema creation privileges, no replication, no RLS bypass, a connection
limit of four, read-only transaction defaults and bounded statement/lock/idle
transaction timeouts. Its data grants are limited to:

- `telemetry.schema_migrations(version)`;
- `telemetry.grid_telemetry(observed_at,source_id)` and the corresponding inverter columns;
- `analytics_oss.sealed_days(day)` and the five aggregate `bucket` columns, if
  OSS tables are installed. Later OSS initialization includes the same grants.

It is not a member of `pg_monitor`, `pg_read_all_data`, `vatiolens_reader`, or
any write role. It has no raw payload, rejection log or energy value grant.
It can still read timestamps and source IDs, so it is a trusted internal role,
not an anonymous public API. The acceptance uses actual password login, denies
wrong passwords, attempts read/write/DDL/escalation operations on a disposable
stack with the read-only default deliberately overridden, and verifies that
restoration preserves its ACL but does not enable login automatically.

**Important:** this is a SQL privilege boundary, not a host sandbox. The
operator still has Docker administrative access for filesystem and container
checks. Docker access is root-equivalent. Backup creation is a separate
administrative operation; never give an unattended job general passwordless
sudo or Docker group membership just to use this feature. `--sql-password-file`
is only allowed with `check`, not `schedule` or `backup-if-due`. The host-side
integration remains opt-in. The local TCP connection has TLS disabled only
inside the database container; MQTT and inter-container SQL TLS are separate
acceptance work, not provided by this role.

## Explicit installation

First validate the reference deployment, confirm that `vatiolens_monitor`
does not already exist, and generate a new private secret. The following
example is for an operator-authorized shell on the database host. Use a
trusted checkout or root-owned installed copy, not a mutable checkout from
an unattended privileged service.

```sh
umask 077
install -d -m 700 "$HOME/docker/svc-timescaledb/monitoring"
# Do not overwrite an existing secret, even if a previous install failed.
(set -C; python3 -c 'import secrets; print(secrets.token_hex(32))' > \
  "$HOME/docker/svc-timescaledb/monitoring/monitor.secret")
```

Only after successful secret creation, run the explicit installer:

```sh
python3 deploy/timescaledb/lifecycle/monitor_identity.py --install --sudo \
  --container svc-timescaledb \
  --password-file "$HOME/docker/svc-timescaledb/monitoring/monitor.secret" \
  --log-dir "$HOME/docker/svc-timescaledb/monitoring"
```

The installer performs role creation and grants in one transaction. It fails
on an existing role; no password rotation, silent replacement or privilege
widening. The secret file must be a regular, operator-owned 0600 file, with
no symlink path components. The credential is streamed via stdin, not a
Docker command argument or persistent container environment. `psql` receives
the ephemeral password in its process environment; privileged host or database
administrators remain trusted. Protect SQL server/audit logging and never share
private logs. The same file validation also protects Kuma push URL files.

```sh
python3 deploy/timescaledb/lifecycle/monitor.py check --sudo \
  --container svc-timescaledb \
  --sql-password-file "$HOME/docker/svc-timescaledb/monitoring/monitor.secret" \
  --backup-dir "$HOME/docker/svc-timescaledb/backups/lifecycle" \
  --log-dir "$HOME/docker/svc-timescaledb/monitoring" \
  --service svc-vatiolens-ingestor --service svc-postgrest --verify-integrity
```

The gate never installs this role on the reference database. Installation,
rotation, unattended scheduling and real Kuma/Telegram notifications require
separate operational acceptance. For rollback, first disable the new check
and retain the old monitor/backup procedure. A database administrator can
explicitly disable login with `ALTER ROLE vatiolens_monitor NOLOGIN;`; do not
remove grants or drop the role until all backup/restore dependencies have been
reviewed. Restored test roles are provisioned as NOLOGIN; re-enabling a real
restored login requires explicit credential rotation and ACL review.

See the [backup/recovery](recovery.md) guide and [lifecycle overview](README.md).

The later supervised reference OPS installation was verified in [field acceptance](../../../docs/field-acceptance.md); do not recreate an existing role. Its transport migration and credential recovery remain separate.
