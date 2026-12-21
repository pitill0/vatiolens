# Synthetic SQL demo and portability

Use this deployment to explore VatioLens without a meter, inverter, serial
adapter, solar installation or existing infrastructure. It reuses the actual
Go deterministic household model, SQL ingestor, migrations, authenticated
PostgREST and Grafana. No InfluxDB, Telegraf or CRUX service is required.

## Start a demo

Use a separate fresh Git checkout of VatioLens, not the physical installation
workspace. From its `deploy/standalone-sql` directory:

```sh
python3 demo_sql.py --project vatiolens-demo-example
```

Set `VATIOLENS_SUDO=1` if Docker requires sudo. The command creates a dedicated
observability project with its own secrets, data volumes, MQTT ACL and dashboard.
It generates demo assets from canonical versioned configuration. It refuses to
use a physical project or a mismatched workspace marker. Do not manually edit
generated assets or use the normal bootstrap to change the demo's identity.
Default loopback ports are MQTT 21883, API 23001 and Grafana 23000 (set the usual
port variables to other values, or 0 for automatic allocation, on first use).
The printed addresses report the actual allocated ports. Use the protected
`.env` for the Grafana admin password and `python3 bootstrap.py --token` to mint
a reader JWT. Never share credentials or inspect output.

The default run generates 12 pairs of one-second samples spaced 60 seconds apart
in a recent historical interval. Every pair is published at a controlled pace and
reconciled against the SQL row and exact original timestamp. A bounded live demo:

```sh
python3 demo_sql.py --project vatiolens-demo-example --scenario cloudy \
  --samples 120 --spacing 1 --live
```

The model is finite (up to 120 pairs per invocation), not an always-on simulator.
`sunny`, `cloudy`, `winter` and `high-consumption` use the existing seeded Go
engine. `--seed` controls the deterministic load variation; replay timestamps
are assigned separately. The model warms up from simulated midnight to noon.
The six cumulative daily counters reflect simulated elapsed time, not the actual
local-day energy balance; they may reset between invocations. Sparse replay
represents sampled one-second intervals, not a continuous measured series.
The model assumes lossless power balance, 10 kWh capacity, positive import and
positive battery charging. PV channels are an equal split of model generation;
voltage, frequency and temperature are illustrative constants, current is derived
from model battery power and nominal voltage. Do not infer physical calibration
or device accuracy from the demo. No real acquisition is performed.

The source IDs `demo-grid-01` and `demo-inverter-01`, synthetic quality,
model-only correlation and synthetic sign metadata distinguish these records.
MQTT is the genuine transport (`record_origin=mqtt`); that does not make the
measurements physical. The demo ACL denies writes to physical source topics and
cross-source writes. The dashboard is explicitly marked DEMO; its daily panels
refer to the simulated day. The physical dashboard and ACL remain unchanged.

## Stop or retain

Use the exact project and generated Compose file from the same directory:

```sh
docker compose --env-file .env -f .demo-compose.yaml \
  -p vatiolens-demo-example --profile observability stop
```

Use sudo if required on the host. This preserves named volumes and secrets.
For an intentionally disposable demo only, `down --volumes` with the exact
same project removes its data. Keep `.env`, `.project` and `.mqtt-auth/` if
preserving the deployment. The generated Compose and public assets carry no
literal credentials. They are regenerated or checked on subsequent runs.

## Portability acceptance

The reference-host demo gate runs only on a fresh isolated project, checks
all SQL fields and payload hashes, negative MQTT ACLs, 35 Grafana targets and
PostgREST authentication/aggregation/write rejection. It compares all existing
container identities and production SQL freshness before and after the test.

`tools/edge_portability.py WORKSPACE` builds the existing edge OCI targets in
rootless Podman on AMD64. It executes the model twice with networking disabled,
checks deterministic output and checks that the inverter refuses acquisition
without opt-in. The build stage then cross-compiles all three Go binaries for
Linux ARM64 with CGO disabled and no network. The output archive is validated
for its exact members and AArch64 ELF headers. No device is mapped and no native
service is installed. `WORKSPACE` must be a dedicated writable directory owned
by the caller. Test images are uniquely tagged and may remain in local cache.
Cross-compilation is not native execution, and neither test demonstrates full
ARM64 Compose support or physical access. Those are subsequent gates, together
with external infrastructure and systemd activation.

The diagnostics dashboard is derived with the same synthetic source isolation. Existing generated demo workspaces from earlier versions may differ from the new assets; retain the old project and use a new checkout/project rather than replacing generated files or deleting data blindly.

The subsequent native ARM64 offline gate and 51-target dashboard checks are recorded in [validation](../../docs/validation.md). This does not certify full ARM64 server deployment or physical acquisition.
