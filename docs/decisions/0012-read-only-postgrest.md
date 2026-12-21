# ADR 0012: Read-only PostgREST API

Status: accepted design; 037B.2-R1 runtime acceptance passed on 6 December 2026; see [validation](../validation.md).

Expose versioned views and bounded aggregation functions in api_v1, separate
from the telemetry schema. Use a dedicated NOINHERIT authenticator and a
NOLOGIN reader, short-lived signed JWTs, no anonymous role and no host port.
The API owner has only column-level read permissions on telemetry. Deploy on
the private TimescaleDB network without changing ingestion or InfluxDB.
Counters retain source semantics and Europe/Madrid day boundaries. The API
is not a public authentication gateway; TLS and external identity integration
remain future work. See deploy/postgrest/README.md for the contract.

A later private Web backend consumes this API and has shared HS256 signing authority; see [Web UI](../web-ui.md) and [current status](../current-status.md). No direct public exposure is authorized.
