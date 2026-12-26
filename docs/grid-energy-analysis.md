# Grid energy analysis

The optional SQL energy cache provides daily and cumulative import/export estimates, period totals and explicit coverage/quality indicators. See the [deployment and operations guide](../deploy/timescaledb/energy-cache/README.md) for setup, permissions, refresh scheduling, limitations and recovery. The existing dashboards and raw acquisition path are unchanged. This feature is opt-in and does not add a permanent container. Historical partial-day boundaries are not supported. Values are observed estimates, not billing measurements.
