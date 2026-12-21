-- Body of a transaction assembled by monitor_identity.py. Never apply implicitly.
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
SET LOCAL password_encryption='scram-sha-256';
DO $$ BEGIN
 IF current_database() <> 'vatiolens' OR current_setting('timescaledb.license',true) IS DISTINCT FROM 'apache' OR
 (SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations) IS DISTINCT FROM ARRAY[1,2,3] THEN
 RAISE EXCEPTION 'VatioLens Apache schema 3 required'; END IF;
END $$;
-- Fail on an existing role. Never silently replace its password or privileges.
CREATE ROLE vatiolens_monitor LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 4 PASSWORD :'monitor_password';
ALTER ROLE vatiolens_monitor SET default_transaction_read_only=on;
ALTER ROLE vatiolens_monitor SET statement_timeout='5s';
ALTER ROLE vatiolens_monitor SET lock_timeout='2s';
ALTER ROLE vatiolens_monitor SET idle_in_transaction_session_timeout='15s';
ALTER ROLE vatiolens_monitor SET search_path=pg_catalog,public;
GRANT CONNECT ON DATABASE vatiolens TO vatiolens_monitor;
GRANT USAGE ON SCHEMA telemetry TO vatiolens_monitor;
GRANT SELECT (version) ON telemetry.schema_migrations TO vatiolens_monitor;
GRANT SELECT (observed_at,source_id) ON telemetry.grid_telemetry TO vatiolens_monitor;
GRANT SELECT (observed_at,source_id) ON telemetry.inverter_telemetry TO vatiolens_monitor;
DO $$ DECLARE t text; BEGIN
 IF has_database_privilege('vatiolens_monitor','vatiolens','CREATE,TEMP') OR has_schema_privilege('vatiolens_monitor','public','CREATE') OR has_schema_privilege('vatiolens_monitor','telemetry','CREATE') THEN RAISE EXCEPTION 'unexpected monitor DDL privilege'; END IF;
 FOREACH t IN ARRAY ARRAY['telemetry.grid_telemetry','telemetry.inverter_telemetry','telemetry.rejected_messages','telemetry.schema_migrations'] LOOP
  IF has_table_privilege('vatiolens_monitor',t,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege('vatiolens_monitor',t,'INSERT,UPDATE,REFERENCES') THEN RAISE EXCEPTION 'unexpected monitor write privilege'; END IF;
 END LOOP;
 FOREACH t IN ARRAY ARRAY['telemetry.grid_telemetry','telemetry.inverter_telemetry'] LOOP
  IF has_column_privilege('vatiolens_monitor',t,'payload','SELECT') OR has_column_privilege('vatiolens_monitor',t,'message_id','SELECT') OR has_column_privilege('vatiolens_monitor',t,'payload_sha256','SELECT') THEN RAISE EXCEPTION 'unexpected monitor payload access'; END IF;
 END LOOP;
 IF has_any_column_privilege('vatiolens_monitor','telemetry.rejected_messages','SELECT') THEN RAISE EXCEPTION 'unexpected monitor rejection log access'; END IF;
END $$;
