\set ON_ERROR_STOP on
-- Configure layout only; explicitly convert individual closed chunks after validation.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF current_setting('timescaledb.license', true) IS DISTINCT FROM 'timescale' THEN
  RAISE EXCEPTION 'VatioLens advanced lifecycle requires TimescaleDB Community (TSL)' USING ERRCODE='0A000';
 END IF;
END $$;
DO $$ BEGIN
 IF current_database() <> 'vatiolens' OR NOT EXISTS (SELECT FROM telemetry.schema_migrations WHERE version=3) THEN
  RAISE EXCEPTION 'Dedicated VatioLens schema version 3 required';
 END IF;
END $$;
ALTER TABLE telemetry.grid_telemetry SET (timescaledb.enable_columnstore=true, timescaledb.segmentby='source_id', timescaledb.orderby='observed_at DESC, message_id ASC');
ALTER TABLE telemetry.inverter_telemetry SET (timescaledb.enable_columnstore=true, timescaledb.segmentby='source_id', timescaledb.orderby='observed_at DESC, message_id ASC');
COMMIT;
