# PostgREST API v1

Internal read-only API for the dedicated TimescaleDB instance. No published ports.
Run `bootstrap.py` with POSTGREST_IMAGE (pin a digest), SQL_NETWORK (existing
private database network), and VATIOLENS_SUDO=1 if required. The database host
must also be the Docker container name (default svc-timescaledb). Bootstrap
creates a private .env and applies migration 002. Never share that file or the
private migration log. Re-running preserves credentials. Keep this directory
outside the source checkout for deployed configuration.

Use HS256 JWTs signed with API_JWT_SECRET, role `vatiolens_api_reader`, audience
`vatiolens-api`, and numeric exp at most one hour in the future. Do not distribute
signing secrets to clients; issue short-lived tokens on a trusted host.

GET `/grid_latest`, `/inverter_latest`, `/grid_history`, `/inverter_history`.
History supports PostgREST filters, ordering and pagination; use observed_at
ranges. observed_ns is a decimal string to preserve precision. RPCs
`grid_buckets` and `inverter_buckets` accept p_source, p_from, p_to,
p_bucket_seconds (60/300/900/3600). Maximum seven days and 1000 buckets.
Grid means are coverage weighted; inverter means are sample means, not
integrated energy. Grid estimates are assigned by observation timestamp, not
split across bucket boundaries. `inverter_daily` accepts p_source and local
p_from/p_to dates (exclusive end, maximum 31 days), in Europe/Madrid; returns
last observed counters, not guaranteed final daily totals. No sign normalization.
No API write permissions. The pre-request authorization function permits only GET and HEAD; RPCs use GET. Negative write probes with nonempty payloads and table integrity checks run only against a restored isolated database. Production checks effective SQL privileges and read endpoints without attempting mutations. HTTP is internal only; TLS and external authentication
integration are required before public exposure.

The private Web backend now uses the API with shared signing authority; see [Web UI](../../docs/web-ui.md). Off-host recovery of the primary API authenticator and Web secrets passed within limits; live credential rotation and public API security remain open.
