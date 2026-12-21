\set ON_ERROR_STOP on
-- Explicit opt-in; not part of bootstrap or migrations 001–003.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF current_setting('timescaledb.license', true) IS DISTINCT FROM 'timescale' THEN
  RAISE EXCEPTION 'VatioLens advanced lifecycle requires TimescaleDB Community (TSL)' USING ERRCODE='0A000';
 END IF;
END $$;
SET LOCAL search_path=public,pg_catalog;
DO $$ BEGIN
 IF current_database() <> 'vatiolens' OR NOT EXISTS (SELECT FROM telemetry.schema_migrations WHERE version=3) THEN
  RAISE EXCEPTION 'Dedicated VatioLens schema version 3 required';
 END IF;
END $$;
CREATE SCHEMA analytics;
REVOKE ALL ON SCHEMA analytics FROM PUBLIC;
GRANT USAGE ON SCHEMA analytics TO vatiolens_reader;
\echo LIFECYCLE_DDL view=grid_1m
CREATE MATERIALIZED VIEW analytics.grid_1m
WITH (timescaledb.continuous, timescaledb.materialized_only=true) AS
SELECT public.time_bucket(INTERVAL '1 minute', observed_at) AS bucket,
 source_id, schema_version, quality, sign_convention, record_origin,
 count(*) AS windows,
 sum(sample_count) AS samples,
 sum(discontinuities) AS discontinuities,
 sum(coverage_s::numeric) AS reported_coverage_s,
 sum(positive_energy_estimate_wh::numeric) AS positive_energy_estimate_wh,
 sum(negative_energy_estimate_wh::numeric) AS negative_energy_estimate_wh,
 min(power_min_w) AS power_min_w,
 max(power_max_w) AS power_max_w,
 sum(power_mean_w::numeric * sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0) AS power_sample_sum,
 coalesce(sum(sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0),0) AS power_sample_weight
FROM telemetry.grid_telemetry
GROUP BY 1, source_id, schema_version, quality, sign_convention, record_origin
WITH NO DATA;
REVOKE ALL ON analytics.grid_1m FROM PUBLIC;
GRANT SELECT ON analytics.grid_1m TO vatiolens_reader;

\echo LIFECYCLE_DDL view=grid_15m
CREATE MATERIALIZED VIEW analytics.grid_15m
WITH (timescaledb.continuous, timescaledb.materialized_only=true) AS
SELECT public.time_bucket(INTERVAL '15 minutes', observed_at) AS bucket,
 source_id, schema_version, quality, sign_convention, record_origin,
 count(*) AS windows,
 sum(sample_count) AS samples,
 sum(discontinuities) AS discontinuities,
 sum(coverage_s::numeric) AS reported_coverage_s,
 sum(positive_energy_estimate_wh::numeric) AS positive_energy_estimate_wh,
 sum(negative_energy_estimate_wh::numeric) AS negative_energy_estimate_wh,
 min(power_min_w) AS power_min_w,
 max(power_max_w) AS power_max_w,
 sum(power_mean_w::numeric * sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0) AS power_sample_sum,
 coalesce(sum(sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0),0) AS power_sample_weight
FROM telemetry.grid_telemetry
GROUP BY 1, source_id, schema_version, quality, sign_convention, record_origin
WITH NO DATA;
REVOKE ALL ON analytics.grid_15m FROM PUBLIC;
GRANT SELECT ON analytics.grid_15m TO vatiolens_reader;

\echo LIFECYCLE_DDL view=grid_daily
CREATE MATERIALIZED VIEW analytics.grid_daily
WITH (timescaledb.continuous, timescaledb.materialized_only=true) AS
SELECT public.time_bucket(INTERVAL '1 day', observed_at, 'Europe/Madrid') AS bucket,
 source_id, schema_version, quality, sign_convention, record_origin,
 count(*) AS windows,
 sum(sample_count) AS samples,
 sum(discontinuities) AS discontinuities,
 sum(coverage_s::numeric) AS reported_coverage_s,
 sum(positive_energy_estimate_wh::numeric) AS positive_energy_estimate_wh,
 sum(negative_energy_estimate_wh::numeric) AS negative_energy_estimate_wh,
 min(power_min_w) AS power_min_w,
 max(power_max_w) AS power_max_w,
 sum(power_mean_w::numeric * sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0) AS power_sample_sum,
 coalesce(sum(sample_count) FILTER (WHERE power_mean_w IS NOT NULL AND sample_count > 0),0) AS power_sample_weight
FROM telemetry.grid_telemetry
GROUP BY 1, source_id, schema_version, quality, sign_convention, record_origin
WITH NO DATA;
REVOKE ALL ON analytics.grid_daily FROM PUBLIC;
GRANT SELECT ON analytics.grid_daily TO vatiolens_reader;

\echo LIFECYCLE_DDL view=inverter_1m
CREATE MATERIALIZED VIEW analytics.inverter_1m
WITH (timescaledb.continuous, timescaledb.materialized_only=true) AS
SELECT public.time_bucket(INTERVAL '1 minute', observed_at) AS bucket,
 source_id, schema_version, quality, sign_convention, record_origin, correlation, acquisition_mode,
 count(*) AS observations,
 avg(battery_w::numeric) AS battery_w_mean, min(battery_w) AS battery_w_min, max(battery_w) AS battery_w_max,
 avg(grid_w::numeric) AS grid_w_mean, min(grid_w) AS grid_w_min, max(grid_w) AS grid_w_max,
 avg(load_w::numeric) AS load_w_mean, min(load_w) AS load_w_min, max(load_w) AS load_w_max,
 avg(pv1_w::numeric) AS pv1_w_mean, min(pv1_w) AS pv1_w_min, max(pv1_w) AS pv1_w_max,
 avg(pv2_w::numeric) AS pv2_w_mean, min(pv2_w) AS pv2_w_min, max(pv2_w) AS pv2_w_max,
 avg(battery_soc_pct::numeric) AS battery_soc_pct_mean, min(battery_soc_pct) AS battery_soc_pct_min, max(battery_soc_pct) AS battery_soc_pct_max,
 avg(inverter_w::numeric) AS inverter_w_mean, min(inverter_w) AS inverter_w_min, max(inverter_w) AS inverter_w_max
FROM telemetry.inverter_telemetry
GROUP BY 1, source_id, schema_version, quality, sign_convention, record_origin, correlation, acquisition_mode
WITH NO DATA;
REVOKE ALL ON analytics.inverter_1m FROM PUBLIC;
GRANT SELECT ON analytics.inverter_1m TO vatiolens_reader;

\echo LIFECYCLE_DDL view=inverter_15m
CREATE MATERIALIZED VIEW analytics.inverter_15m
WITH (timescaledb.continuous, timescaledb.materialized_only=true) AS
SELECT public.time_bucket(INTERVAL '15 minutes', observed_at) AS bucket,
 source_id, schema_version, quality, sign_convention, record_origin, correlation, acquisition_mode,
 count(*) AS observations,
 avg(battery_w::numeric) AS battery_w_mean, min(battery_w) AS battery_w_min, max(battery_w) AS battery_w_max,
 avg(grid_w::numeric) AS grid_w_mean, min(grid_w) AS grid_w_min, max(grid_w) AS grid_w_max,
 avg(load_w::numeric) AS load_w_mean, min(load_w) AS load_w_min, max(load_w) AS load_w_max,
 avg(pv1_w::numeric) AS pv1_w_mean, min(pv1_w) AS pv1_w_min, max(pv1_w) AS pv1_w_max,
 avg(pv2_w::numeric) AS pv2_w_mean, min(pv2_w) AS pv2_w_min, max(pv2_w) AS pv2_w_max,
 avg(battery_soc_pct::numeric) AS battery_soc_pct_mean, min(battery_soc_pct) AS battery_soc_pct_min, max(battery_soc_pct) AS battery_soc_pct_max,
 avg(inverter_w::numeric) AS inverter_w_mean, min(inverter_w) AS inverter_w_min, max(inverter_w) AS inverter_w_max
FROM telemetry.inverter_telemetry
GROUP BY 1, source_id, schema_version, quality, sign_convention, record_origin, correlation, acquisition_mode
WITH NO DATA;
REVOKE ALL ON analytics.inverter_15m FROM PUBLIC;
GRANT SELECT ON analytics.inverter_15m TO vatiolens_reader;
COMMIT;
