\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '2s';
SET LOCAL statement_timeout = '30s';
-- Imported snapshots are explicitly not original MQTT payloads. Keep existing
-- non-null hash contract so the live ingestor can quarantine conflicting replays.
ALTER TABLE telemetry.grid_telemetry ADD COLUMN IF NOT EXISTS record_origin text NOT NULL DEFAULT 'mqtt';
ALTER TABLE telemetry.inverter_telemetry ADD COLUMN IF NOT EXISTS record_origin text NOT NULL DEFAULT 'mqtt';
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['grid_telemetry','inverter_telemetry'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid=format('telemetry.%I',t)::regclass AND conname='record_origin_check') THEN
      EXECUTE format('ALTER TABLE telemetry.%I ADD CONSTRAINT record_origin_check CHECK (record_origin IN (''mqtt'',''influxdb2'') AND (record_origin <> ''influxdb2'' OR (payload->>''kind'' IS NOT DISTINCT FROM ''influxdb2_field_snapshot_v1'')))',t);
    END IF;
  END LOOP;
END $$;
INSERT INTO telemetry.schema_migrations(version) VALUES(3) ON CONFLICT DO NOTHING;
COMMIT;
