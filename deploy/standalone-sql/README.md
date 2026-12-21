# Standalone SQL server

This directory supplies a dedicated Docker Compose deployment with no existing
reference-site services and no InfluxDB or Telegraf dependency. It reuses the canonical
SQL migrations 001–003, ingestor Dockerfile and SQL energy dashboard. A Git
checkout is required; do not copy this directory alone. The acceptance gate
uses synthetic data in a disposable project, never a physical control bus.

## Profiles

| Profile | Services | Host access (default loopback only) |
|---|---|---|
| `minimal` | Mosquitto, TimescaleDB, Go ingestor, PostgREST | MQTT 11883, API 13001 |
| `observability` | Minimal plus Grafana | additionally Grafana 13000 |

Prerequisites: Linux with Docker Engine and Compose v2 supporting `up --wait`,
Python 3.10+ and a checkout writable by the operator. Allow space for image
builds and volumes. The database, ingestor and API use a private internal SQL
network; no database port is published. Only the ingestor joins both MQTT and
SQL networks. API and Grafana have a separate frontend network for local access.

## Install

From the repository root:

```sh
cd deploy/standalone-sql
python3 bootstrap.py --profile minimal
# Add Grafana (optional) to the same deployment:
python3 bootstrap.py --profile observability
```

On hosts where Docker requires sudo, use `VATIOLENS_SUDO=1` before the command.
The default project is `vatiolens-sql`. To select another, pass
`--project vatiolens-example` on the first bootstrap and on subsequent calls;
use a separate checkout/workspace per deployment. `MQTT_PORT`, `API_PORT` and
`GRAFANA_PORT` can be set on the first invocation (0 asks Docker to allocate an
available port). Ports are persisted in `.env`; do not change secrets by hand.
The bootstrap generates distinct random credentials, builds the ingestor,
initializes the database and starts the requested profile. Re-running it
retains credentials and named volumes; it does not stop Grafana if already
installed. The `.project` marker prevents accidental project switches.

Credentials in `.env` are mode 0600; MQTT hashes are in `.mqtt-auth/`.
Treat both as secrets, including backups and Docker inspection output.
The bootstrap keeps failure details in `.bootstrap-private.log` rather than
printing potentially sensitive configuration. Never include these in reports. The audit identifies the failing operation and a
fixed diagnostic category. Dynamic host ports are resolved from the running
container's inspected TCP bindings; the gate rejects missing, ambiguous or
non-loopback bindings. Public versioned bind mounts are made readable by the
container UID even if the checkout was created under a restrictive umask.
The secret `.env` and MQTT password hashes are not relaxed. Before starting
the broker the bootstrap tests all three mounts using the pinned image as
UID 1883; a successful authenticated MQTT handshake is required before SQL
and ingestor initialization. On a disposable gate failure, container status,
restart count and fixed diagnostic categories are recorded before cleanup;
raw logs remain in the protected private log.
The MQTT ACL provides distinct grid and inverter publisher identities for
`grid-meter-01` and `inverter-01`, and a subscribe-only ingestor. The dashboard
currently uses these source IDs. Multi-installation source selection and remote broker access are subsequent work. See the [generic edge guide](../edge/README.md) for authenticated publishers.
No TLS is configured: keep the loopback listeners local or use a trusted tunnel.
Do not publish these ports on an untrusted network.

## Read telemetry

Grafana: `http://127.0.0.1:13000`, user `admin`, password `GRAFANA_PASSWORD`
from the protected local `.env`. Open the VatioLens SQL energy overview.
The API is JWT-protected; no anonymous role is enabled. Mint a 10-minute local
reader token (the output is a credential; do not attach it to reports):

```sh
TOKEN=$(python3 bootstrap.py --token)
curl -fsS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:13001/grid_latest
unset TOKEN
```

A fresh installation has no measurements until a compatible publisher sends
valid telemetry. See the [API reference](../../docs/api.md) and
[telemetry contract](../../docs/telemetry.md). The physical sign convention is
not verified. See [generic edge deployment](../edge/README.md) for collector configuration and lifecycle.

## Operations and acceptance

Use the explicit project name and profile for Compose commands. `stop` retains
volumes; `down` without `--volumes` also retains named volumes. Never use
`down --volumes` on a real installation. Keep `.env`, `.project`, `.mqtt-auth/`
and the named data volumes together; scheduled backup and restore policy are
038C work. Container images are pinned to the reference acceptance digests;
architecture compatibility must be validated separately on ARM64.

`smoke.py --project vatiolens-test-unique` is **only** for a fresh disposable
checkout/project. It uses automatic loopback ports, authenticates MQTT,
verifies typed fields and exact original nanoseconds, duplicate handling,
REST authentication/authorization and Grafana's 35 queries, repeats bootstrap,
and recreates all test containers to check persistent data. It leaves the test
project running for inspection when invoked directly. The internal reference-lab wrapper (not distributed) cleans only its unique disposable project
and compares production container identity and SQL freshness before/after.
Neither gate is a claim of clean-host or ARM64 certification. Existing external
infrastructure profiles, edge hardware and sustained load remain separate gates.

For a dedicated synthetic-only server and dashboard, see [SQL demo](demo.md). Never publish demo data to a physical-source project.

The observability profile also provisions the [SQL grid diagnostics dashboard](../grafana-sql/README.md). To reuse independently managed broker and SQL services rather than creating them, see the [external ingestor profile](../external-sql/README.md).

The reference field stack also runs a separate [private Web service](../../docs/web-ui.md); this bootstrap does not deploy Web or the dedicated reference TLS broker. See [current status](../../docs/current-status.md) for bounded acceptance and open gates.
