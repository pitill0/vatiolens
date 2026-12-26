# Independent TimescaleDB telemetry pipeline (037B.1 accepted reference deployment)

This component requires Docker Compose v2 with `up --wait`, Python 3 and Bash.
It neither replaces the existing standalone stack nor requires a shared
PostgreSQL installation. The SQL port is never published. The SQL network is
internal; only the ingestor joins the existing broker network. The default
container names are `svc-timescaledb` and `svc-vatiolens-ingestor`. For a second
instance use distinct Compose project, container names, MQTT client ID and data
directory. Never reuse a collector or Telegraf client ID.

From the repository root, build and test the Go consumer (the build stage runs
all Go tests and vet with locked modules):

```sh
docker build -f deploy/timescaledb/Dockerfile -t vatiolens/ingestor:037b1 .
```

Copy `deploy/timescaledb` to a new persistent service directory, then run:

```sh
export VATIOLENS_BROKER_NETWORK=your-existing-mqtt-network
export VATIOLENS_BROKER_URL=tcp://your-broker:1883
export VATIOLENS_CLIENT_ID=vatiolens-timescale-01
# Supply VATIOLENS_BROKER_USER and VATIOLENS_BROKER_PASSWORD for an authenticated broker.
bash bootstrap.sh
```

Use `VATIOLENS_SUDO=1` for sudo-managed Docker. The bootstrap creates a private
`.env` exactly once; retain it with the database, never commit it. The writer's
password is generated independently of the database administrator password.
The application only receives the writer URL. Secrets in container environment
remain visible to Docker administrators. Bootstrap supports the simple safe
character set documented by its validation; for other credentials provision a
properly quoted Compose `.env` with 0600 permissions. A broker-side ACL should
allow only `vatiolens/v1/+/grid/telemetry` and
`vatiolens/v1/+/inverter/telemetry` reads. The application never publishes.
Use `ssl://` with a trusted broker certificate for authenticated TLS MQTT;
plaintext MQTT remains a deployment limitation. SQL uses plaintext on the
private network, not an exposed host port. No changes are made to an existing
broker. The bootstrap uses a versioned image tag by default; `VATIOLENS_TIMESCALE_IMAGE`
may select a verified immutable digest. Image IDs/digests should be recorded in
acceptance and verified for each architecture.

The database stores all original v1 fields, exact source timestamp and ns,
received time and JSONB. Grid power may be NULL; no inferred sign conversion or
correlation promotion is performed. Timescale's partitioning timestamp is
truncated to microseconds; the original ns is retained. The stable identity uses
partitioning timestamp, source and the publisher's SHA-256 message ID. Retries
must contain the same bytes; changed bytes under an existing identity are
quarantined. Only invalid-content hashes and bounded reason codes are retained.
The writer has insert permission and narrowly scoped identity/hash reads; the
future reader is NOLOGIN until the API block. The migration is applied before
starting ingestion. No destructive retention or historical backfill is enabled.

QoS 1 uses a persistent MQTT session with application ACK after committed SQL.
Three bounded SQL attempts precede failure without ACK. Docker restarts the
subscriber on failures and reconnects with the same client ID. This is not a
lossless guarantee: broker persistence, queue limits, publisher delivery,
initial subscription time and outages affect what can be recovered. Check
freshness and parity rather than relying solely on container running state.

## Operations

`docker compose --env-file .env ps` shows service state. Never print a fully
expanded `docker compose config` or the database URL in shared logs.
`docker compose --env-file .env down` stops this stack while retaining `data/`.
Do not remove `data/` or `.env` independently. No production service should be
stopped to test this stack. Only run `test_runtime.py` against disposable
`vatiolens-test-*` containers and a private test broker; the script deliberately
causes outages in those test containers.

Run `VATIOLENS_SUDO=1 bash backup.sh` for a logical pg_dump under `backups/`.
Use these dumps and protected `.env` in a backup plan; a live file-level copy of
PGDATA is **not** a consistent PostgreSQL backup. Restore requires matching
TimescaleDB extension support and its documented restore procedure, which must
be separately rehearsed for each deployment. An isolated restore of the real reference dump passed in 037B.2-R1. No Duplicati configuration or backup schedule is
changed by this component. Watch disk use: 90-day/tiered retention is a separate
future acceptance item (ADR 0009); this candidate retains data until an explicit
retention decision. The optional API passed 037B.2-R1; see [PostgREST](../postgrest/README.md).

Historical import and provenance: see [InfluxDB history migration](history.md).

Opt-in lifecycle (reference monitor/backup active; no automatic production expiration): [SQL lifecycle](lifecycle/README.md).


## Optional grid energy analysis

See the [grid energy analysis guide](energy-cache/README.md) for the opt-in persistent energy cache and dashboard.
