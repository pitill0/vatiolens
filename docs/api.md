# REST API v1

PostgREST exposes `api_v1` on its private SQL network, internal port 3000. No host port or public proxy is configured. All requests use GET or HEAD; RPCs use GET. Use a short-lived HS256 bearer token signed on a trusted host, role `vatiolens_api_reader`, audience `vatiolens-api`, numeric `exp` no more than one hour ahead. Do not distribute the signing secret. See [deployment](../deploy/postgrest/README.md) and [security](security.md).

| GET path | Meaning |
|---|---|
| `/grid_latest` | Latest grid observation per source |
| `/inverter_latest` | Latest inverter observation per source |
| `/grid_history` | Filterable grid observations |
| `/inverter_history` | Filterable inverter observations |
| `/rpc/grid_buckets` | Coverage-weighted grid means and window estimates |
| `/rpc/inverter_buckets` | Inverter sample means |
| `/rpc/inverter_daily` | Last observed daily counters in local dates |

Example from an authorized client on the internal network; `API_TOKEN` must be supplied securely and not logged:

```sh
curl --fail --get 'http://svc-postgrest:3000/grid_history' \
  -H "Authorization: Bearer $API_TOKEN" \
  --data-urlencode 'source_id=eq.grid-meter-01' \
  --data-urlencode 'order=observed_at.desc' \
  --data-urlencode 'limit=20'
```

Use `observed_at=gte.<UTC timestamp>` and `observed_at=lt.<UTC timestamp>` for bounded history; use order, limit and offset for pagination. Responses are capped at 1,000 rows. `observed_ns` is a decimal string, preserving nanoseconds beyond JSON integer precision. The API does not expose internal payload hashes or credentials as a general storage API.

Bucket RPC parameters: `p_source`, `p_from`, `p_to`, `p_bucket_seconds` (60, 300, 900 or 3600). Range is half-open, maximum seven days and 1,000 buckets (the guard conservatively includes a possible boundary bucket). Grid means are coverage weighted; estimates are attributed by observation timestamp, not split at bucket boundaries. Inverter means are sample means, not integrated energy. Daily RPC parameters: `p_source`, `p_from`, `p_to` as local dates, exclusive end, maximum 31 days, Europe/Madrid. The last observed counter is not necessarily the final daily total. No sign normalization.

HTTP 405 rejects write methods; missing or invalid authorization is rejected. Effective SQL privileges independently deny mutation. The reference gate measured point queries only, not sustained throughput. Consult [migration 002](../deploy/postgrest/migrations/002.sql) for exact view and RPC output columns; [telemetry](telemetry.md) defines source fields.

The private Web backend consumes these fixed read endpoints without exposing JWTs to browsers. Later bounded API load tests and Web integration are in [performance](performance.md) and [Web qualification](web-qualification.md); they do not establish maximum throughput or public API security.
