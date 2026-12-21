\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM telemetry.schema_migrations WHERE version=1) THEN
  RAISE EXCEPTION 'migration 001 is required';
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_api_owner') THEN
  CREATE ROLE vatiolens_api_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_api_reader') THEN
  CREATE ROLE vatiolens_api_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_api_authenticator') THEN
  CREATE ROLE vatiolens_api_authenticator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
 END IF;
END $$;
-- Existing roles are accepted only if they have the expected attributes and
-- memberships; never silently repurpose an unrelated privileged role.
DO $$ BEGIN
 IF EXISTS (SELECT FROM pg_roles WHERE rolname IN ('vatiolens_api_owner','vatiolens_api_reader','vatiolens_api_authenticator')
   AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit
     OR rolcanlogin <> (rolname='vatiolens_api_authenticator'))) THEN
  RAISE EXCEPTION 'unexpected API role attributes';
 END IF;
 IF EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member JOIN pg_roles g ON g.oid=m.roleid
   WHERE r.rolname IN ('vatiolens_api_owner','vatiolens_api_reader','vatiolens_api_authenticator')
   AND NOT (r.rolname='vatiolens_api_authenticator' AND g.rolname='vatiolens_api_reader' AND NOT m.admin_option AND NOT m.inherit_option AND m.set_option)) THEN
  RAISE EXCEPTION 'unexpected API role membership';
 END IF;
END $$;
ALTER ROLE vatiolens_api_authenticator PASSWORD :'api_password';
ALTER ROLE vatiolens_api_authenticator SET statement_timeout = '5s';
ALTER ROLE vatiolens_api_authenticator SET lock_timeout = '2s';
ALTER ROLE vatiolens_api_authenticator SET default_transaction_read_only = on;
ALTER ROLE vatiolens_api_authenticator SET timezone = 'UTC';
ALTER ROLE vatiolens_api_reader SET statement_timeout = '5s';
GRANT vatiolens_api_reader TO vatiolens_api_authenticator WITH INHERIT FALSE, SET TRUE;
GRANT CONNECT ON DATABASE vatiolens TO vatiolens_api_authenticator;
GRANT USAGE ON SCHEMA telemetry TO vatiolens_api_owner;
GRANT SELECT (observed_at, observed_ns, timestamp_utc, source_id, message_id, schema_version, received_at, power_mean_w, power_min_w, power_max_w, power_last_w, positive_energy_estimate_wh, negative_energy_estimate_wh, coverage_s, coverage_fraction, window_start_elapsed_s, window_end_elapsed_s, sample_count, discontinuities, quality, sign_convention) ON telemetry.grid_telemetry TO vatiolens_api_owner;
GRANT SELECT (observed_at, observed_ns, timestamp_utc, source_id, message_id, schema_version, received_at, battery_a, battery_charge_daily_kwh, battery_discharge_daily_kwh, battery_soc_pct, battery_temp_c, battery_v, battery_w, grid_bought_daily_kwh, grid_hz, grid_sold_daily_kwh, grid_v, grid_w, inverter_w, load_daily_kwh, load_w, pv1_w, pv2_w, pv_daily_kwh, quality, correlation, sign_convention, acquisition_mode) ON telemetry.inverter_telemetry TO vatiolens_api_owner;

CREATE SCHEMA IF NOT EXISTS api_v1 AUTHORIZATION vatiolens_api_owner;
CREATE SCHEMA IF NOT EXISTS api_private AUTHORIZATION vatiolens_api_owner;
DO $$ BEGIN
 IF EXISTS (SELECT FROM pg_namespace n JOIN pg_roles r ON n.nspowner=r.oid
   WHERE n.nspname IN ('api_v1','api_private') AND r.rolname <> 'vatiolens_api_owner') THEN
  RAISE EXCEPTION 'unexpected API schema owner';
 END IF;
END $$;
REVOKE ALL ON SCHEMA api_v1, api_private FROM PUBLIC, vatiolens_api_authenticator, vatiolens_api_reader;
GRANT USAGE ON SCHEMA api_v1, api_private TO vatiolens_api_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE vatiolens_api_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
SET LOCAL ROLE vatiolens_api_owner;

CREATE OR REPLACE VIEW api_v1.grid_history AS
 SELECT observed_at,
        observed_ns::text AS observed_ns,
        timestamp_utc,
        source_id,
        message_id,
        schema_version,
        received_at,
        power_mean_w,
        power_min_w,
        power_max_w,
        power_last_w,
        positive_energy_estimate_wh,
        negative_energy_estimate_wh,
        coverage_s,
        coverage_fraction,
        window_start_elapsed_s,
        window_end_elapsed_s,
        sample_count,
        discontinuities,
        quality,
        sign_convention
 FROM telemetry.grid_telemetry;
CREATE OR REPLACE VIEW api_v1.grid_latest AS
 SELECT DISTINCT ON (source_id) observed_at,
        observed_ns::text AS observed_ns,
        timestamp_utc,
        source_id,
        message_id,
        schema_version,
        received_at,
        power_mean_w,
        power_min_w,
        power_max_w,
        power_last_w,
        positive_energy_estimate_wh,
        negative_energy_estimate_wh,
        coverage_s,
        coverage_fraction,
        window_start_elapsed_s,
        window_end_elapsed_s,
        sample_count,
        discontinuities,
        quality,
        sign_convention
 FROM telemetry.grid_telemetry
 ORDER BY source_id, observed_at DESC, telemetry.grid_telemetry.observed_ns DESC, message_id DESC;

CREATE OR REPLACE VIEW api_v1.inverter_history AS
 SELECT observed_at,
        observed_ns::text AS observed_ns,
        timestamp_utc,
        source_id,
        message_id,
        schema_version,
        received_at,
        battery_a,
        battery_charge_daily_kwh,
        battery_discharge_daily_kwh,
        battery_soc_pct,
        battery_temp_c,
        battery_v,
        battery_w,
        grid_bought_daily_kwh,
        grid_hz,
        grid_sold_daily_kwh,
        grid_v,
        grid_w,
        inverter_w,
        load_daily_kwh,
        load_w,
        pv1_w,
        pv2_w,
        pv_daily_kwh,
        quality,
        correlation,
        sign_convention,
        acquisition_mode
 FROM telemetry.inverter_telemetry;
CREATE OR REPLACE VIEW api_v1.inverter_latest AS
 SELECT DISTINCT ON (source_id) observed_at,
        observed_ns::text AS observed_ns,
        timestamp_utc,
        source_id,
        message_id,
        schema_version,
        received_at,
        battery_a,
        battery_charge_daily_kwh,
        battery_discharge_daily_kwh,
        battery_soc_pct,
        battery_temp_c,
        battery_v,
        battery_w,
        grid_bought_daily_kwh,
        grid_hz,
        grid_sold_daily_kwh,
        grid_v,
        grid_w,
        inverter_w,
        load_daily_kwh,
        load_w,
        pv1_w,
        pv2_w,
        pv_daily_kwh,
        quality,
        correlation,
        sign_convention,
        acquisition_mode
 FROM telemetry.inverter_telemetry
 ORDER BY source_id, observed_at DESC, telemetry.inverter_telemetry.observed_ns DESC, message_id DESC;

-- No anonymous role. In addition to PostgREST's signature/time checks, require
-- the exact audience, a reader claim, and a short-lived explicit expiry.
CREATE OR REPLACE FUNCTION api_private.require_reader() RETURNS void
LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
DECLARE c jsonb := coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb;
DECLARE e numeric;
BEGIN
 IF current_user <> 'vatiolens_api_reader' OR c->>'role' IS DISTINCT FROM 'vatiolens_api_reader'
    OR c->>'aud' IS DISTINCT FROM 'vatiolens-api' OR jsonb_typeof(c->'exp') IS DISTINCT FROM 'number' THEN
   RAISE SQLSTATE 'PT401' USING MESSAGE='A valid VatioLens reader token is required';
 END IF;
 e := (c->>'exp')::numeric;
 IF e <= extract(epoch from statement_timestamp()) OR e > extract(epoch from statement_timestamp()) + 3600 THEN
   RAISE SQLSTATE 'PT401' USING MESSAGE='Reader token expired or exceeds lifetime limit';
 END IF;
 IF current_setting('request.method', true) IS DISTINCT FROM 'GET'
    AND current_setting('request.method', true) IS DISTINCT FROM 'HEAD' THEN
   RAISE SQLSTATE 'PT405' USING MESSAGE='VatioLens API is read-only';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION api_private.check_bucket(p_source text, p_from timestamptz, p_to timestamptz, p_bucket_seconds integer) RETURNS void
LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
BEGIN
 IF p_source IS NULL OR p_source !~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$'
   OR p_from IS NULL OR p_to IS NULL OR NOT isfinite(p_from) OR NOT isfinite(p_to)
   OR p_to <= p_from OR p_bucket_seconds IS NULL OR p_bucket_seconds NOT IN (60,300,900,3600) THEN
  RAISE EXCEPTION 'Invalid source, time range or bucket' USING ERRCODE='22023';
 END IF;
 IF p_to - p_from > interval '7 days' OR ceil(extract(epoch FROM p_to-p_from)/p_bucket_seconds) + 1 > 1000 THEN
  RAISE EXCEPTION 'Time range exceeds seven days or 1000 buckets' USING ERRCODE='22023';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION api_v1.grid_buckets(p_source text, p_from timestamptz, p_to timestamptz, p_bucket_seconds integer DEFAULT 60)
RETURNS TABLE(bucket_start timestamptz, records bigint, power_mean_weighted_w double precision,
 power_min_w double precision, power_max_w double precision,
 positive_energy_estimate_wh double precision, negative_energy_estimate_wh double precision,
 coverage_s double precision, sample_count numeric, discontinuities numeric, qualities text[], sign_conventions text[])
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
 PERFORM api_private.check_bucket(p_source,p_from,p_to,p_bucket_seconds);
 RETURN QUERY
 SELECT date_bin(make_interval(secs=>p_bucket_seconds), t.observed_at, '2000-01-01 00:00:00+00'::timestamptz),
  count(*), sum(t.power_mean_w*t.coverage_s) FILTER (WHERE t.power_mean_w IS NOT NULL)
    / nullif(sum(t.coverage_s) FILTER (WHERE t.power_mean_w IS NOT NULL),0),
  min(t.power_min_w), max(t.power_max_w), sum(t.positive_energy_estimate_wh), sum(t.negative_energy_estimate_wh),
  sum(t.coverage_s), sum(t.sample_count), sum(t.discontinuities),
  array_agg(DISTINCT t.quality ORDER BY t.quality), array_agg(DISTINCT t.sign_convention ORDER BY t.sign_convention)
 FROM telemetry.grid_telemetry t
 WHERE t.source_id=p_source AND t.observed_at>=p_from AND t.observed_at<p_to
 GROUP BY 1 ORDER BY 1;
END $$;

CREATE OR REPLACE FUNCTION api_v1.inverter_buckets(p_source text, p_from timestamptz, p_to timestamptz, p_bucket_seconds integer DEFAULT 60)
RETURNS TABLE(bucket_start timestamptz, records bigint,
 pv1_mean_w double precision, pv2_mean_w double precision, load_mean_w double precision,
 grid_mean_w double precision, battery_mean_w double precision, inverter_mean_w double precision,
 battery_soc_last_pct double precision, last_observed_at timestamptz,
 pv_daily_last_kwh double precision, load_daily_last_kwh double precision,
 grid_bought_daily_last_kwh double precision, grid_sold_daily_last_kwh double precision,
 battery_charge_daily_last_kwh double precision, battery_discharge_daily_last_kwh double precision,
 qualities text[], sign_conventions text[], correlations text[], acquisition_modes text[])
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
 PERFORM api_private.check_bucket(p_source,p_from,p_to,p_bucket_seconds);
 RETURN QUERY
 SELECT date_bin(make_interval(secs=>p_bucket_seconds), t.observed_at, '2000-01-01 00:00:00+00'::timestamptz),
  count(*), avg(t.pv1_w), avg(t.pv2_w), avg(t.load_w), avg(t.grid_w), avg(t.battery_w), avg(t.inverter_w),
  (array_agg(t.battery_soc_pct ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1], max(t.observed_at),
  (array_agg(t.pv_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  (array_agg(t.load_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  (array_agg(t.grid_bought_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  (array_agg(t.grid_sold_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  (array_agg(t.battery_charge_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  (array_agg(t.battery_discharge_daily_kwh ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC))[1],
  array_agg(DISTINCT t.quality ORDER BY t.quality), array_agg(DISTINCT t.sign_convention ORDER BY t.sign_convention),
  array_agg(DISTINCT t.correlation ORDER BY t.correlation), array_agg(DISTINCT t.acquisition_mode ORDER BY t.acquisition_mode)
 FROM telemetry.inverter_telemetry t
 WHERE t.source_id=p_source AND t.observed_at>=p_from AND t.observed_at<p_to
 GROUP BY 1 ORDER BY 1;
END $$;

CREATE OR REPLACE FUNCTION api_v1.inverter_daily(p_source text, p_from date, p_to date)
RETURNS TABLE(local_day date, records bigint, observed_at timestamptz, timestamp_utc text,
 pv_daily_kwh double precision, load_daily_kwh double precision,
 grid_bought_daily_kwh double precision, grid_sold_daily_kwh double precision,
 battery_charge_daily_kwh double precision, battery_discharge_daily_kwh double precision,
 quality text, correlation text, sign_convention text, acquisition_mode text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
 IF p_source IS NULL OR p_source !~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$'
  OR p_from IS NULL OR p_to IS NULL OR NOT isfinite(p_from) OR NOT isfinite(p_to) OR p_to<=p_from THEN
  RAISE EXCEPTION 'Invalid source or local date range' USING ERRCODE='22023';
 END IF;
 IF p_to-p_from>31 THEN
  RAISE EXCEPTION 'Local date range exceeds 31 days' USING ERRCODE='22023';
 END IF;
 RETURN QUERY
 WITH ranked AS (
  SELECT (t.observed_at AT TIME ZONE 'Europe/Madrid')::date AS day,
   count(*) OVER (PARTITION BY (t.observed_at AT TIME ZONE 'Europe/Madrid')::date) AS n,
   row_number() OVER (PARTITION BY (t.observed_at AT TIME ZONE 'Europe/Madrid')::date
     ORDER BY t.observed_at DESC,t.observed_ns DESC,t.message_id DESC) AS rn,
   t.observed_at,t.timestamp_utc,t.pv_daily_kwh,t.load_daily_kwh,t.grid_bought_daily_kwh,t.grid_sold_daily_kwh,
   t.battery_charge_daily_kwh,t.battery_discharge_daily_kwh,t.quality,t.correlation,t.sign_convention,t.acquisition_mode
  FROM telemetry.inverter_telemetry t
  WHERE t.source_id=p_source
   AND t.observed_at >= (p_from::timestamp AT TIME ZONE 'Europe/Madrid')
   AND t.observed_at < (p_to::timestamp AT TIME ZONE 'Europe/Madrid')
 ) SELECT r.day,r.n,r.observed_at,r.timestamp_utc,r.pv_daily_kwh,r.load_daily_kwh,r.grid_bought_daily_kwh,r.grid_sold_daily_kwh,
   r.battery_charge_daily_kwh,r.battery_discharge_daily_kwh,r.quality,r.correlation,r.sign_convention,r.acquisition_mode
 FROM ranked r WHERE r.rn=1 ORDER BY r.day;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA api_v1 FROM PUBLIC, vatiolens_api_authenticator, vatiolens_api_reader;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA api_v1, api_private FROM PUBLIC, vatiolens_api_authenticator, vatiolens_api_reader;
GRANT SELECT ON api_v1.grid_history, api_v1.grid_latest, api_v1.inverter_history, api_v1.inverter_latest TO vatiolens_api_reader;
GRANT EXECUTE ON FUNCTION api_v1.grid_buckets(text,timestamptz,timestamptz,integer),
 api_v1.inverter_buckets(text,timestamptz,timestamptz,integer), api_v1.inverter_daily(text,date,date),
 api_private.require_reader() TO vatiolens_api_reader;
RESET ROLE;
INSERT INTO telemetry.schema_migrations(version) VALUES(2) ON CONFLICT DO NOTHING;
COMMIT;
