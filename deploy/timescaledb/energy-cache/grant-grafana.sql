-- Run only when the Grafana SQL role exists. No write privileges.
BEGIN;
SET LOCAL lock_timeout='100ms';
GRANT USAGE ON SCHEMA energy_cache TO vatiolens_grafana;
GRANT SELECT ON energy_cache.clean, energy_cache.live TO vatiolens_grafana;
COMMIT;
