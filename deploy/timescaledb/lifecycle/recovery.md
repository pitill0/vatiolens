# Logical backup and recovery (038C.2a)

This path works with Apache-only and optional Community Edition 2.32.2 on
PostgreSQL 17. It is not a physical backup or point-in-time recovery mechanism.
The canonical [lifecycle SQL](README.md) remains opt-in; production is Apache-only.

## Backup bundle

Run as the deployment owner from a trusted checkout (Python 3.11+):

```sh
python3 deploy/timescaledb/lifecycle/backup.py --sudo \
  --container svc-timescaledb \
  --output "$HOME/docker/svc-timescaledb/backups/lifecycle"
```

Without `--sudo`, the current account must be authorized to use Docker. The
`--sudo` option uses noninteractive `sudo -n`; it never configures sudoers.
Prepare the target directory as private mode 0700, owned by the operator. Each
completed bundle contains `database.dump` (custom format) and `manifest.json`
(SHA-256, byte length, database/extension version, image identity, exact UTC-day
counts and ordered SHA-256 fingerprints of complete rows including JSON payload,
message ID, nanoseconds and provenance). A shared exported REPEATABLE READ
snapshot is used for both the fingerprints and pg_dump; ingestion may continue.
The snapshot is read-only, with bounded SQL/lock and process timeouts. Avoid
running during peak load: a long snapshot can delay vacuum and retain WAL/data
versions. Check disk headroom and measure impact before scheduling regularly.
The directory becomes visible under its final name only after dump/TOC/checksum
verification and fsync. Concurrent writers to the same output are rejected by a
file lock. No backup is automatically pruned. Failed staging bundles are removed;
private diagnostic logs stay local and must not be uploaded without review.

The manifest is not a signature and protects against accidental corruption, not
an attacker able to replace both files. Treat the entire bundle as sensitive.
Copy completed bundles to separate encrypted storage, verify SHA-256 there, and
periodically test restore. Run `python3 backup.py --verify-bundle /path/to/bundle`
from this directory to validate a copied bundle without Docker. A local backup
alone cannot protect against host loss.
Back up role definitions/settings/memberships, protected credential files,
Compose and provisioning configuration separately. A database dump preserves
object ACLs and owners but does not contain cluster roles or their passwords.

## Scheduling (manual opt-in)

For a systemd or cron host, run the exact command above under the deployment
account using an absolute checkout/output path and a known working Docker
authorization method. A daily 03:30 cron example (adjust paths and Docker access):

```cron
30 3 * * * /usr/bin/python3 /absolute/path/to/projects/vatiolens/deploy/timescaledb/lifecycle/backup.py --sudo --container svc-timescaledb --output /absolute/path/to/docker/svc-timescaledb/backups/lifecycle >> /absolute/path/to/docker/svc-timescaledb/backups/lifecycle/schedule.log 2>&1
```

Create the log with mode 0600 before installing the entry. Do not grant blanket
passwordless sudo solely for this job. A timer or cron failure must be surfaced
by the operator's monitoring; no scheduler is installed by the acceptance gate.
Set an RPO/RTO from actual backup/restore timings and available storage, not
from the nominal schedule. Keep the existing backup mechanism until separately
approved for replacement.

## Restore acceptance

The internal reference-lab gate (not distributed) creates a fresh
live backup, then restores it in a separate networkless container with the exact
Apache image. It also tests restoring the Apache dump into the pinned optional
Community image at the same PostgreSQL/TimescaleDB version. It creates the known
roles as NOLOGIN placeholders in the offline clones so object ownership and ACLs
can be restored without copying login credentials. It verifies API view reads
as the API reader, not HTTP authentication or full cluster-role recovery.
It never restores onto production. Follow the upstream [logical restore
procedure](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup):
initialize a fresh database and the required roles, create the TimescaleDB
extension, call `timescaledb_pre_restore()`, run `pg_restore --exit-on-error`
(single process), then call `timescaledb_post_restore()`. Verify all fingerprints
and rebuild/check real role memberships, credentials, database privileges and
service configuration before connecting a recovered server to a network.

The Community clone materializes the five canonical aggregates, converts only
closed UTC-day chunks, and measures real full-hypertable bytes before/after.
The ratio includes recent uncompressed chunks, indexes and TOAST, but excludes
WAL and backups. Compare every raw and aggregate fingerprint, then create and
restore a second logical backup of the compressed database. There is no
scheduler registration or expiry in this gate. The compressed test bundle is
private, retained in the remote workspace for evidence, not a production backup.

## Retention and edition boundary

The existing [tiered retention ADR](../../../docs/decisions/0009-tiered-retention.md)
remains a design, not an activated policy. Prefer retaining full resolution
while capacity permits. For Apache-only, the intended design is bounded
idempotent SQL rollups derived from the canonical aggregate queries, external
scheduling and a verified archive before any deletion. Do not apply Community
SQL to Apache. The next acceptance must demonstrate scheduler execution,
aggregate preservation when old raw chunks are removed in a disposable database,
late-data behavior at the retention boundary and an Apache-only rollup/archive
implementation. No raw or backup expiry in production without explicit approval.

A subsequent bounded NAS logical restore recovered 718,149 exact reference rows in an isolated database, and separate encrypted secret escrows passed. See [field acceptance](../../../docs/field-acceptance.md) and [current status](../../../docs/current-status.md). No full host DR or live restoration is claimed.
