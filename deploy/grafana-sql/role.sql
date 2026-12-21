\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
SET LOCAL password_encryption='scram-sha-256';
-- New dedicated role. Fail rather than repurpose an existing role.
CREATE ROLE vatiolens_grafana LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD :'grafana_password';
ALTER ROLE vatiolens_grafana SET default_transaction_read_only=on;
ALTER ROLE vatiolens_grafana SET statement_timeout='15s';
ALTER ROLE vatiolens_grafana SET lock_timeout='2s';
ALTER ROLE vatiolens_grafana SET timezone='UTC';
GRANT CONNECT ON DATABASE vatiolens TO vatiolens_grafana;
GRANT USAGE ON SCHEMA telemetry TO vatiolens_grafana;
GRANT SELECT (observed_at, observed_ns, source_id, message_id, power_mean_w, power_min_w, power_max_w, power_last_w, positive_energy_estimate_wh, negative_energy_estimate_wh, coverage_s, coverage_fraction, sample_count, discontinuities, quality, sign_convention) ON telemetry.grid_telemetry TO vatiolens_grafana;
GRANT SELECT (observed_at, observed_ns, source_id, message_id, battery_a, battery_charge_daily_kwh, battery_discharge_daily_kwh, battery_soc_pct, battery_temp_c, battery_v, battery_w, grid_bought_daily_kwh, grid_hz, grid_sold_daily_kwh, grid_v, grid_w, inverter_w, load_daily_kwh, load_w, pv1_w, pv2_w, pv_daily_kwh, quality, correlation, sign_convention, acquisition_mode) ON telemetry.inverter_telemetry TO vatiolens_grafana;
DO $$ DECLARE t text; BEGIN
 IF EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='vatiolens_grafana') THEN RAISE EXCEPTION 'unexpected role membership'; END IF;
 IF has_schema_privilege('vatiolens_grafana','telemetry','CREATE') OR has_schema_privilege('vatiolens_grafana','public','CREATE') OR has_database_privilege('vatiolens_grafana','vatiolens','CREATE,TEMP') THEN RAISE EXCEPTION 'unexpected DDL privilege'; END IF;
 FOREACH t IN ARRAY ARRAY['telemetry.grid_telemetry','telemetry.inverter_telemetry','telemetry.rejected_messages','telemetry.schema_migrations'] LOOP
  IF has_table_privilege('vatiolens_grafana',t,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege('vatiolens_grafana',t,'INSERT,UPDATE,REFERENCES') THEN RAISE EXCEPTION 'unexpected write privilege'; END IF;
 END LOOP;
 FOREACH t IN ARRAY ARRAY['telemetry.grid_telemetry','telemetry.inverter_telemetry'] LOOP
  IF has_column_privilege('vatiolens_grafana',t,'payload','SELECT') OR has_column_privilege('vatiolens_grafana',t,'payload_sha256','SELECT') THEN RAISE EXCEPTION 'unexpected raw payload privilege'; END IF;
 END LOOP;
 IF has_any_column_privilege('vatiolens_grafana','telemetry.rejected_messages','SELECT') THEN RAISE EXCEPTION 'unexpected rejection log access'; END IF;
END $$;
COMMIT;
