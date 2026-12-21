-- Shared by explicit monitor provisioning and later OSS initialization.
DO $$ DECLARE v text; BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_monitor') OR to_regnamespace('analytics_oss') IS NULL THEN RETURN; END IF;
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_monitor' AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit)) OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='vatiolens_monitor') THEN RAISE EXCEPTION 'unexpected monitor role attributes'; END IF;
 GRANT USAGE ON SCHEMA analytics_oss TO vatiolens_monitor;
 GRANT SELECT (day) ON analytics_oss.sealed_days TO vatiolens_monitor;
 FOREACH v IN ARRAY ARRAY['grid_1m','grid_15m','grid_daily','inverter_1m','inverter_15m'] LOOP
  EXECUTE format('GRANT SELECT (bucket) ON analytics_oss.%I TO vatiolens_monitor',v);
 END LOOP;
END $$;
