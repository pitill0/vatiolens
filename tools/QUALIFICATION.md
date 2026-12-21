# Public qualification boundaries

Run the independent unit-test suite from the source checkout:

```sh
python3 tools/run_unit_tests.py
```

The runner executes each unit-test module in a separate process, with a private umask. It does not start a container stack or use an operator's credentials. The following integration programs are deliberately not imported as unit tests:

- `deploy/postgrest/test_api.py`: requires an explicitly prepared isolated API deployment.
- `deploy/timescaledb/test_runtime.py`: requires an explicitly prepared isolated SQL deployment.
- `tools/test_live_pty.py`: requires a compiled grid binary and a synthetic serial capture.

Use the [standalone SQL deployment](../deploy/standalone-sql/README.md) for a disposable runtime. A green unit suite is not a claim that those integrations have run.

## Reference tools and reusable components

The historical live-site installation, cutover, and qualification launchers are not distributed. They remain in the private research and operations history. Public modules preserve the reusable algorithms, configuration checks, and synthetic test support. `grafana_sql_runtime.py`, `grafana_sql_parity.py`, `vatiolens_cutover.py`, and `influx_history.py` are libraries, not automatic reference-site deployment commands. They do not discover a production host or select credentials implicitly.

The historical Influx reconciler retains its fixed two-source reference contract. Its library export requires an explicit scoped query context; SQL migration and reconciliation require an explicit container-engine argv and database target. This is not a general migration wizard. See [history](../deploy/timescaledb/history.md). Never invoke write-mode migration against a live database without independent qualification and an appropriate backup.

## Site-only test ownership

Five test methods belong to the excluded site qualification harness rather than the public product suite. Their original source and previous qualification evidence remain unchanged in the private research history:

- `tools/test_lifecycle_sql.py::test_community_override_is_explicit_and_local`
- `tools/test_resilience_gate.py::test_production_diagnostic_does_not_require_deye`
- `tools/test_resilience_gate.py::test_production_project_rejected_before_docker`
- `tools/test_retention.py::test_restore_refuses_production`
- `tools/test_spool_gate.py::test_production_project_rejected`

The original methods remain in private research history; the public resilience library also has its own tests for the disposable-project and fresh-project guards. All other existing test methods in these mixed modules remain in the public suite. The five site-only methods are not reported as public passes or skips.
