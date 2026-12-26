BEGIN;
SET LOCAL lock_timeout='100ms';
SET LOCAL statement_timeout='5s';
CREATE ROLE vatiolens_energy_refresh NOLOGIN;
CREATE SCHEMA energy_cache;
CREATE TABLE energy_cache.profile(source_id text NOT NULL, zone text NOT NULL, PRIMARY KEY(source_id,zone));
CREATE TABLE energy_cache.generation(source_id text, zone text, day date, rev bigint NOT NULL DEFAULT 0, PRIMARY KEY(source_id,zone,day));
CREATE TABLE energy_cache.daily(source_id text, zone text, day date, rev bigint NOT NULL, algorithm text NOT NULL, row_data jsonb NOT NULL, PRIMARY KEY(source_id,zone,day));
CREATE FUNCTION energy_cache.invalidate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO energy_cache.generation(source_id,zone,day,rev)
 SELECT DISTINCT p.source_id,p.zone,d::date,1
 FROM (SELECT OLD.source_id AS source_id,OLD.observed_at AS t WHERE TG_OP <> 'INSERT'
       UNION ALL SELECT NEW.source_id,NEW.observed_at WHERE TG_OP <> 'DELETE') x
 JOIN energy_cache.profile p USING(source_id)
 CROSS JOIN LATERAL generate_series(
 ((x.t-interval '2 hours') AT TIME ZONE p.zone)::date::timestamp,
 ((x.t+interval '2 hours') AT TIME ZONE p.zone)::date::timestamp, interval '1 day') d
 ORDER BY 1,2,3
 ON CONFLICT(source_id,zone,day) DO UPDATE SET rev=energy_cache.generation.rev+1;
 RETURN NULL;
END $$;
CREATE TRIGGER invalidate AFTER INSERT OR UPDATE OR DELETE ON telemetry.grid_telemetry
 FOR EACH ROW EXECUTE FUNCTION energy_cache.invalidate();
CREATE VIEW energy_cache.clean AS SELECT c.source_id,c.zone,c.day,c.row_data FROM energy_cache.daily c
 JOIN energy_cache.generation g USING(source_id,zone,day) WHERE c.rev=g.rev AND c.algorithm='041c-r3';

ALTER FUNCTION energy_cache.invalidate() SECURITY DEFINER;
ALTER FUNCTION energy_cache.invalidate() SET search_path TO pg_catalog;
REVOKE ALL ON FUNCTION energy_cache.invalidate() FROM PUBLIC;
ALTER TABLE energy_cache.profile ADD COLUMN first_day date NOT NULL;
CREATE TABLE energy_cache.live_snapshot(source_id text NOT NULL, zone text NOT NULL, cutoff timestamptz NOT NULL, snapshot_at timestamptz NOT NULL, row_data jsonb NOT NULL, PRIMARY KEY(source_id,zone));
CREATE VIEW energy_cache.live AS SELECT s.* FROM energy_cache.live_snapshot s;
GRANT USAGE ON SCHEMA telemetry TO vatiolens_energy_refresh;
GRANT SELECT ON telemetry.grid_telemetry TO vatiolens_energy_refresh;
GRANT USAGE ON SCHEMA energy_cache TO vatiolens_energy_refresh,vatiolens_reader;
GRANT SELECT ON energy_cache.profile TO vatiolens_energy_refresh;
GRANT SELECT,INSERT,UPDATE ON energy_cache.generation,energy_cache.daily,energy_cache.live_snapshot TO vatiolens_energy_refresh;
GRANT SELECT ON energy_cache.clean,energy_cache.live TO vatiolens_reader,vatiolens_energy_refresh;
GRANT TEMP ON DATABASE vatiolens TO vatiolens_energy_refresh;
COMMIT;
