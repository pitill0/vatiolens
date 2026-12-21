\set ON_ERROR_STOP on
BEGIN;
CREATE EXTENSION IF NOT EXISTS timescaledb;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE vatiolens FROM PUBLIC;
CREATE SCHEMA IF NOT EXISTS telemetry;
REVOKE ALL ON SCHEMA telemetry FROM PUBLIC;
CREATE TABLE IF NOT EXISTS telemetry.schema_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_writer') THEN
  CREATE ROLE vatiolens_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_reader') THEN
  CREATE ROLE vatiolens_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
 END IF;
END $$;
\getenv writer_password VATIOLENS_WRITER_PASSWORD
ALTER ROLE vatiolens_writer PASSWORD :'writer_password';
ALTER ROLE vatiolens_writer SET statement_timeout = '5s';
ALTER ROLE vatiolens_writer SET lock_timeout = '3s';
GRANT CONNECT ON DATABASE vatiolens TO vatiolens_writer, vatiolens_reader;
GRANT USAGE ON SCHEMA telemetry TO vatiolens_writer, vatiolens_reader;

CREATE TABLE IF NOT EXISTS telemetry.grid_telemetry (
  observed_at timestamptz NOT NULL,
  observed_ns bigint NOT NULL,
  timestamp_utc text NOT NULL,
  source_id text NOT NULL CHECK (source_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$'),
  message_id text NOT NULL CHECK (message_id ~ '^[0-9a-f]{64}$'),
  schema_version integer NOT NULL CHECK (schema_version = 1),
  topic text NOT NULL,
  payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  received_at timestamptz NOT NULL DEFAULT now(),
  power_mean_w double precision,
  power_min_w double precision,
  power_max_w double precision,
  power_last_w double precision,
  positive_energy_estimate_wh double precision NOT NULL,
  negative_energy_estimate_wh double precision NOT NULL,
  coverage_s double precision NOT NULL,
  coverage_fraction double precision NOT NULL,
  window_start_elapsed_s double precision NOT NULL,
  window_end_elapsed_s double precision NOT NULL,
  sample_count bigint NOT NULL,
  discontinuities bigint NOT NULL,
  quality text NOT NULL,
  sign_convention text NOT NULL,
  PRIMARY KEY (observed_at, source_id, message_id),
  CHECK (topic = 'vatiolens/v1/' || source_id || '/grid/telemetry'),
  CHECK (window_end_elapsed_s > window_start_elapsed_s),
  CHECK (sample_count >= 0 AND discontinuities >= 0),
  CHECK (coverage_fraction BETWEEN 0 AND 1 AND coverage_s >= 0),
  CHECK (positive_energy_estimate_wh >= 0 AND negative_energy_estimate_wh >= 0)
);

SELECT public.create_hypertable('telemetry.grid_telemetry', public.by_range('observed_at', INTERVAL '1 day'), if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS grid_telemetry_source_time ON telemetry.grid_telemetry(source_id, observed_at DESC);
REVOKE ALL ON telemetry.grid_telemetry FROM PUBLIC, vatiolens_writer, vatiolens_reader;
GRANT INSERT ON telemetry.grid_telemetry TO vatiolens_writer;
GRANT SELECT (observed_at,source_id,message_id,payload_sha256) ON telemetry.grid_telemetry TO vatiolens_writer;
GRANT SELECT ON telemetry.grid_telemetry TO vatiolens_reader;

CREATE TABLE IF NOT EXISTS telemetry.inverter_telemetry (
  observed_at timestamptz NOT NULL,
  observed_ns bigint NOT NULL,
  timestamp_utc text NOT NULL,
  source_id text NOT NULL CHECK (source_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$'),
  message_id text NOT NULL CHECK (message_id ~ '^[0-9a-f]{64}$'),
  schema_version integer NOT NULL CHECK (schema_version = 1),
  topic text NOT NULL,
  payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  received_at timestamptz NOT NULL DEFAULT now(),
  battery_a double precision NOT NULL,
  battery_charge_daily_kwh double precision NOT NULL,
  battery_discharge_daily_kwh double precision NOT NULL,
  battery_soc_pct double precision NOT NULL,
  battery_temp_c double precision NOT NULL,
  battery_v double precision NOT NULL,
  battery_w double precision NOT NULL,
  grid_bought_daily_kwh double precision NOT NULL,
  grid_hz double precision NOT NULL,
  grid_sold_daily_kwh double precision NOT NULL,
  grid_v double precision NOT NULL,
  grid_w double precision NOT NULL,
  inverter_w double precision NOT NULL,
  load_daily_kwh double precision NOT NULL,
  load_w double precision NOT NULL,
  pv1_w double precision NOT NULL,
  pv2_w double precision NOT NULL,
  pv_daily_kwh double precision NOT NULL,
  quality text NOT NULL,
  correlation text NOT NULL,
  sign_convention text NOT NULL,
  acquisition_mode text NOT NULL,
  PRIMARY KEY (observed_at, source_id, message_id),
  CHECK (topic = 'vatiolens/v1/' || source_id || '/inverter/telemetry')
);

SELECT public.create_hypertable('telemetry.inverter_telemetry', public.by_range('observed_at', INTERVAL '1 day'), if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS inverter_telemetry_source_time ON telemetry.inverter_telemetry(source_id, observed_at DESC);
REVOKE ALL ON telemetry.inverter_telemetry FROM PUBLIC, vatiolens_writer, vatiolens_reader;
GRANT INSERT ON telemetry.inverter_telemetry TO vatiolens_writer;
GRANT SELECT (observed_at,source_id,message_id,payload_sha256) ON telemetry.inverter_telemetry TO vatiolens_writer;
GRANT SELECT ON telemetry.inverter_telemetry TO vatiolens_reader;

CREATE TABLE IF NOT EXISTS telemetry.rejected_messages (
 topic_sha256 text NOT NULL,
 payload_sha256 text NOT NULL,
 reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 128),
 received_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (topic_sha256,payload_sha256,reason)
);
REVOKE ALL ON telemetry.rejected_messages FROM PUBLIC, vatiolens_writer, vatiolens_reader;
GRANT INSERT ON telemetry.rejected_messages TO vatiolens_writer;
INSERT INTO telemetry.schema_migrations(version) VALUES(1) ON CONFLICT DO NOTHING;
COMMIT;
