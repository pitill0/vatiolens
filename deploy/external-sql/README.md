# External infrastructure (ingestor only)

Reuse an existing authenticated MQTT broker and a dedicated compatible TimescaleDB database. This profile neither creates nor deletes networks, databases, MQTT users, PostgREST or Grafana. The operator owns the lifecycle of those services. The canonical [SQL migrations](../timescaledb/README.md), [API setup](../postgrest/README.md) and [Grafana grants](../grafana-sql/README.md) remain applicable. Do not apply dedicated-database bootstrap blindly to a shared database. Use a dedicated database and restricted writer, a unique MQTT client ID, and topic-scoped read ACLs; stop any old ingestor for the same source before switching. Separate existing MQTT and SQL networks are required. No ports are published.

From the repository root, build a trusted local image using the canonical Dockerfile:

```sh
docker build -f deploy/timescaledb/Dockerfile -t vatiolens-ingestor:local .
cd deploy/external-sql
(umask 077; cp .env.example .env)
```

Edit `.env` (mode 0600), supplying the actual network names, MQTT credentials, and writer connection URL (percent-encode URL credentials as needed). Shell environment overrides Compose env-file values; unset conflicting variables. Do not share rendered Compose output or inspect data containing credentials. The example uses MQTT TCP on a private network; use protected transport and validate TLS for remote or untrusted networks.
For the opt-in client TLS overlay and strict PostgreSQL URL, see [transport security](../../docs/transport-tls.md).

```sh
docker compose --env-file .env -p vatiolens-external config --quiet
docker compose --env-file .env -p vatiolens-external up -d
docker compose --env-file .env -p vatiolens-external logs --tail 20 ingestor
```

Expect `MQTT_SUBSCRIBED qos=1`. Verify known messages in SQL and the independently managed API. `docker compose --env-file .env -p vatiolens-external down` removes the ingestor only; external networks and their services remain. Do not use the test project names in production.

The dedicated two-broker migration is a separately reviewed exception to single-ingestor sequencing: two ingestors on independent brokers were qualified in isolation, not two competing subscribers on the same broker. See [transport migration](../../docs/transport-migration.md).
