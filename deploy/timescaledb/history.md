# Reference history migration (InfluxDB 2 to TimescaleDB)

**Historical reference-site record.** The original site migration launcher is not distributed. The public `tools/influx_history.py` retains the fixed two-source library: `export` requires an explicit scoped query context, and `psql`, `migration` and `apply` require an explicit Docker or Podman argv and database target. `validate_manifest` can be used without a live service. These are library entry points, not a supported automatic migration CLI; qualify an isolated restore before using any write mode. See [public qualification boundaries](../../tools/QUALIFICATION.md).

`tools/influx_history.py` exports the two physical reference sources only (`grid-meter-01`,
`inverter-01`) using the existing scoped Influx reader. Demo sources and other buckets
are outside this gate. A fixed end time, at least two minutes behind live acquisition,
excludes recent asynchronous flushes. Export discovers the retained bounds of each
source, reads half-open 15-minute batches and records a SHA-256 manifest. The export is
not a cross-engine transactional snapshot; late arrivals and retention changes need a
subsequent catch-up check before cutover. Unknown fields, missing required values,
ambiguous timestamp/field identity or mismatched overlap stop the gate. The four
nullable grid power fields may be absent. Original nanoseconds, IDs and typed values
are retained; the UTC text is normalized from the Influx timestamp, not recovered
from an original MQTT message.

Migration 003 adds `record_origin` (`mqtt` or `influxdb2`) to both hypertables.
For imported rows only, the `payload` column contains an explicitly tagged
`influxdb2_field_snapshot_v1` envelope, not the original MQTT JSON. Its
`payload_sha256` is the hash of the canonical ASCII JSON snapshot (sorted keys,
compact separators), not the original MQTT payload hash. `received_at` is the import
transaction time. Topic is derived from the known source contract. Native rows and
original message IDs remain unchanged. The existing ingestor will quarantine a later
MQTT replay under an imported identity if the payload hash differs; no automatic
promotion or replacement is attempted. API v1 response fields are unchanged; SQL
administrators can inspect `record_origin`. Exposing provenance through the API is
separate work. Do not equate imported snapshots with original acquisition evidence.

The reference acceptance launcher freezes and exports history, creates a protected
logical backup, restores it to an isolated database, applies migration 003 and imports
the entire export twice (second import must insert zero rows). Only then does it
apply migration 003 and insert missing rows in production, followed by a full
manifest reconciliation. Each batch is an atomic transaction; previous successful
batches remain after a failure, and rerunning against the same snapshot is idempotent.
No native row is updated or deleted. Different IDs at the same source nanosecond
or mismatched fields abort the current batch. Numeric comparison uses relative and
absolute tolerance 1e-10. No database or broker ports are opened. The shared services
and legacy storage stay active.

Keep the protected workspace, manifest and backup on the reference host; do not
commit or distribute the raw export. A failure after production import begins can
leave completed batches and the additive schema in place. Do not restore an older
backup over a live database or delete historical rows automatically. Inspect the
report and resume the same manifest after resolving the cause. The backup is a
recovery artifact, not permission to discard new live data. Final cutover, retention,
scheduling, generic deployment, API provenance and extended historical Grafana
rendering remain separate gates.

The R1 launcher can reuse the retained R0 export after validating its complete
manifest, counts, source identities and per-batch SHA-256 digests. It takes a fresh
logical backup before any production change. SQL failures report the last fixed
step, SQLSTATE and psql input line only; raw server diagnostics and payloads are
not copied to audit reports. PVA01 denotes a field mismatch or missing row; PVA02
denotes a different message ID at the same source nanosecond.

R2 fixes unbalanced numeric comparison predicates in the reconciliation SQL.
Regression tests execute the generated selection predicates for both telemetry
tables, covering missing rows, identity conflicts, native/imported provenance,
NULLs and absolute/relative numeric tolerances. The local relational test engine
is not PostgreSQL; the complete isolated TimescaleDB import and repeat remain
mandatory before production writes. R2 reuses the verified R0 manifest after
confirming that R1 also stopped in the isolated import phase.
