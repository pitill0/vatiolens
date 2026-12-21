\set ON_ERROR_STOP on
-- Optional, after initial backfill and successful backup/restore acceptance.
-- No data expiration. Never expand the refresh horizon into deleted raw data.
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
SELECT public.add_continuous_aggregate_policy('analytics.grid_1m', start_offset=>INTERVAL '7 days', end_offset=>INTERVAL '1 minute', schedule_interval=>INTERVAL '5 minutes', initial_start=>now()+INTERVAL '1 hour');
SELECT public.add_continuous_aggregate_policy('analytics.grid_15m', start_offset=>INTERVAL '7 days', end_offset=>INTERVAL '15 minutes', schedule_interval=>INTERVAL '15 minutes', initial_start=>now()+INTERVAL '1 hour');
SELECT public.add_continuous_aggregate_policy('analytics.grid_daily', start_offset=>INTERVAL '7 days', end_offset=>INTERVAL '1 day', schedule_interval=>INTERVAL '1 hour', initial_start=>now()+INTERVAL '1 hour');
SELECT public.add_continuous_aggregate_policy('analytics.inverter_1m', start_offset=>INTERVAL '7 days', end_offset=>INTERVAL '1 minute', schedule_interval=>INTERVAL '5 minutes', initial_start=>now()+INTERVAL '1 hour');
SELECT public.add_continuous_aggregate_policy('analytics.inverter_15m', start_offset=>INTERVAL '7 days', end_offset=>INTERVAL '15 minutes', schedule_interval=>INTERVAL '15 minutes', initial_start=>now()+INTERVAL '1 hour');
CALL public.add_columnstore_policy('telemetry.grid_telemetry', after=>INTERVAL '14 days', initial_start=>now()+INTERVAL '1 hour');
CALL public.add_columnstore_policy('telemetry.inverter_telemetry', after=>INTERVAL '14 days', initial_start=>now()+INTERVAL '1 hour');
COMMIT;
