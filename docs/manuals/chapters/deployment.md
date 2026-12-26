# Before you start

VatioLens helps you collect, retain and understand energy measurements on your own infrastructure. You can try it without hardware, then connect a compatible meter. Add other components only when you need them.

| I want to... | Start with |
|---|---|
| Explore energy data without hardware | Try VatioLens |
| Set up a real monitoring installation | Install your central server |
| Use an existing broker or database | Advanced deployments |

For the recommended server and demo, use Linux with Docker Engine and Compose v2 (including `up --wait`), Git, Python 3.10 or later and curl. Allow space for local image builds and database volumes. Docker Desktop on Apple Silicon has been exercised in isolated qualification; physical serial access needs a Linux edge. The first build requires internet access to public dependencies. No private registry or cloud account is required.

Check the prerequisites in Bash:

```sh
python3 --version
git --version
docker version
docker compose version
docker compose up --help
```

The Docker daemon must respond and Compose must support `--wait`. If your host requires sudo for Docker, use its approved privilege policy: set `VATIOLENS_SUDO=1` for the Python bootstrap and use sudo for direct Docker commands. Do not mix different Docker contexts during an installation.

**Get the source.** Copy the repository URL and release tag or commit from the distributor. Use a fresh checkout for each deployment; do not copy individual configuration files out of the repository to build the central server.

```sh
read -r -p 'Repository URL: ' REPO_URL
read -r -p 'Release tag or commit: ' REVISION
git clone "$REPO_URL" vatiolens-demo
cd vatiolens-demo
git checkout --detach "$REVISION"
git status --short
```

The checkout should be clean. Keep this Bash session for the examples. Do not enter credentials in a repository URL. VatioLens monitors energy; it is not a certified meter or electrical protection or control system. Physical wiring and device compatibility need separate qualified acceptance.

# Try VatioLens

**1. Start the demo.** From the fresh checkout root, choose an unused project name. The demo installs the broker, SQL storage, ingestor, read-only API and Grafana. It generates its own credentials and synthetic observations.

```sh
cd deploy/standalone-sql
python3 demo_sql.py --project vatiolens-demo-example
```

Wait for `DEMO_SQL_GATE=PASS`, `DEMO_SOURCE_ACL=PASS` and `DEMO_READY`. The final line prints the actual Grafana and API URLs. The default Grafana URL is `http://127.0.0.1:23000`. If any default ports (21883, 23001, 23000) are occupied, choose a fresh project and checkout and request automatic ports on the first invocation:

```sh
MQTT_PORT=0 API_PORT=0 GRAFANA_PORT=0 \
  python3 demo_sql.py --project vatiolens-demo-example
```

This is an alternative initial invocation, not an instruction to rerun a partially configured installation with different ports.

**2. See your first energy data.** Open the reported Grafana URL. Log in as `admin`. Find the value of `GRAFANA_PASSWORD` in the protected `.env` file in the current directory using a local editor. Do not share that file. To retrieve the password locally:

```sh
grep '^GRAFANA_PASSWORD=' .env
```

Run this only in a private local terminal. Copy the value after the equals sign, not the variable name. Do not share the output or the environment file. Open the dashboard marked DEMO from the Dashboards menu; choose a recent time range. The default run supplies twelve pairs of historical one-second samples spaced 60 seconds apart. The values are simulated, not measured. The default demo is a historical snapshot, not a live feed.

**3. Try a changing solar day (optional).** In the same directory and project:

```sh
python3 demo_sql.py --project vatiolens-demo-example \
  --scenario cloudy --samples 120 --spacing 1 --live
```

The run is finite. Look at recent data in Grafana while it runs; cumulative counters describe the simulated day, not the actual energy total of your home.

**4. Stop the demo.** Keep the same directory and project name:

```sh
docker compose --env-file .env -f .demo-compose.yaml \
  -p vatiolens-demo-example --profile observability stop
```

This preserves the demo volumes and credentials. To try it again, use the same demo command and workspace. Do not turn the demo into a real installation. Use a separate checkout and project for physical data.

If startup fails, check the Docker daemon, the initial image downloads and port conflicts. Read the reported failing operation; keep the local private logs and `.env` confidential. The full demo reference is `deploy/standalone-sql/demo.md`.

# Install your central server

This installs the recommended SQL-primary central server with Grafana. It does not install a physical collector or the separate VatioLens Web application. No InfluxDB or Telegraf is required.

**1. Make a separate checkout.** In Bash, using the repository URL and revision from the first section, move outside the demo checkout. For example, from the demo's `deploy/standalone-sql` directory:

```sh
cd ../../..
git clone "$REPO_URL" vatiolens-home
cd vatiolens-home
git checkout --detach "$REVISION"
cd deploy/standalone-sql
```

If you skipped the demo, clone into `vatiolens-home` directly from your chosen parent directory using the same repository URL and revision. Choose an unused Compose project. The following defaults assume free loopback ports 11883 (MQTT), 13001 (API) and 13000 (Grafana).

**2. Install.** The bootstrap creates random passwords, local networks, persistent volumes and a locally built ingestor. It initializes SQL and configures Grafana.

```sh
python3 bootstrap.py --project vatiolens-home \
  --profile observability
```

Expect the following result:

```text
SQL_STANDALONE_BOOTSTRAP=PASS profile=observability
```

 If ports are unavailable, choose unused values for `MQTT_PORT`, `API_PORT` and `GRAFANA_PORT` before the first bootstrap in a fresh workspace. Never edit generated passwords to resolve a port conflict.

**3. Check and open Grafana.**

```sh
docker compose --env-file .env -f compose.yaml \
  -p vatiolens-home --profile observability ps
```

Expect the five services (broker, database, ingestor, PostgREST and Grafana) to be running with the intended loopback bindings. Open `http://127.0.0.1:13000` (or the configured port), log in as `admin` using `GRAFANA_PASSWORD` from the local `.env`, and open the VatioLens SQL dashboard. An empty dashboard is normal until a compatible source publishes data. Retrieve the password from the central deployment directory with:

```sh
grep '^GRAFANA_PASSWORD=' .env
```

Run this only in a private local terminal. Copy the value after the equals sign, not the variable name. Do not share the output or the environment file.

The default listeners are local to the server. If using a remote workstation, use an authorized SSH session with a verified host key. For the default Grafana port, on the workstation:

```sh
read -r -p 'SSH destination (user@server): ' SERVER
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:13000:127.0.0.1:13000 "$SERVER"
```

Keep the tunnel open and browse to the same loopback URL. Do not expose the database, API or unauthenticated MQTT to the internet.

The complete central configuration already exists under `deploy/standalone-sql/`. Use `compose.yaml`, `bootstrap.py`, `mosquitto.conf` and `mosquitto.acl` in place. There is no need to recreate any of them from this guide. For a server without Grafana, select `--profile minimal` instead on first installation.

# Connect your energy meter

The Grid collector is a passive, receive-only observer of a compatible existing serial exchange. A USB serial adapter alone does not establish a safe electrical connection. The demonstrated reference is the Deye SUN-5K-SG03LP1-EU and Eastron SDM230-Modbus exchange at 9600 baud, 8N1. The reference acquisition is equipment-specific; verify the meter protocol, isolation, wiring and physical direction before use. Do not connect or transmit on an unqualified bus. See `docs/hardware.md` for equipment requirements and `docs/field-acceptance.md` for field checks.

**Recommended first real collector: native Linux.** Use a separate checkout on the Linux edge. A native process can use the server's loopback broker on the same host, or a separately protected connection from a remote host. This example uses systemd and the default Grid source identity.

**1. Build on the edge.** With a Go toolchain compatible with `go.mod`, from the checkout root:

```sh
go build -trimpath -o /tmp/vatiolens-grid ./cmd/vatiolens-grid
```

Use a dedicated non-root service account and the supplied systemd unit. On a fresh host with systemd and standard Linux account utilities, as an authorized administrator:

```sh
sudo groupadd --system vatiolens-edge
sudo useradd --system --gid vatiolens-edge \
  --no-create-home vatiolens-edge
sudo install -d -m 0755 /etc/vatiolens
sudo install -m 0755 /tmp/vatiolens-grid /usr/local/bin/
sudo install -m 0644 deploy/edge/systemd/vatiolens-grid.service \
  /etc/systemd/system/
sudo install -m 0600 deploy/edge/grid.env.example \
  /etc/vatiolens/grid.env
```

If the account or files already exist, inspect them instead of overwriting them. Use the operating system's account tools if these commands are not available. Grant the service account only the serial device access needed for receive-only acquisition. Identify the stable device symlink and its group; do not relax device permissions globally.

**2. Configure the collector.** Edit the complete installed `grid.env` as root. The following table lists what to change, not a replacement file.

| Setting | Value |
|---|---|
| `VATIOLENS_SERIAL_DEVICE` | Accepted stable serial device path |
| `VATIOLENS_MQTT_BROKER` | Reachable protected broker URL |
| `VATIOLENS_SOURCE_ID` | `grid-meter-01` |
| `VATIOLENS_MQTT_CLIENT_ID` | A unique client ID |
| `VATIOLENS_MQTT_USER` | `vatiolens-grid` |
| `VATIOLENS_MQTT_PASSWORD` | Server's `MQTT_GRID_PASSWORD` |

Copy only the publisher credential over an authorized private channel. Never copy the central `.env` or database/JWT secrets to the edge. On the same host with the default broker port the native URL is `tcp://127.0.0.1:11883`. A remote edge requires separately reviewed connectivity: a verified, loopback-only SSH forward can be used in a supervised lab, but is not an unattended production solution. Do not expose the loopback broker publicly. See Advanced deployments for verified TLS and container alternatives.

**3. Start only after hardware, permissions and transport acceptance.**

```sh
sudo systemctl daemon-reload
sudo systemctl start vatiolens-grid
sudo systemctl status vatiolens-grid
sudo journalctl -u vatiolens-grid -n 50
```

Check fresh Grid observations on the central dashboard. A running process is not proof of correct acquisition. Compare measurements against an independent reading and stop on unexpected bus behavior. Enable boot activation only after successful start/stop and field acceptance:

```sh
sudo systemctl enable vatiolens-grid
```

For other Linux service managers or OCI deployment, consult the edge README. CRUX-specific packages are available in the two package directories below. Use the complete files from the repository:

```text
deploy/edge/README.md
deploy/crux/
deploy/crux-inverter-oci/
```

# Connect your inverter

This is optional. The cooperative local inverter collector is experimental and is not the passive Grid observer. Verify model/logger compatibility, coexistence with existing polling and the explicit opt-in requirement before acquisition. Do not start multiple clients for the same endpoint. Keep candidate acceptance disabled until the separate field checks pass.

Use the files in the edge deployment directory:

```text
deploy/edge/inverter.env.example
deploy/edge/systemd/vatiolens-inverter.service
```

On the edge, build `./cmd/vatiolens-inverter` instead of Grid and install the binary and unit using the same native Linux approach. Configure the accepted logger address and serial, `inverter-01` source identity, a unique MQTT client ID and the `vatiolens-inverter` publisher. Use only the server credential named below:

```text
MQTT_INVERTER_PASSWORD
```

The inverter needs no serial device mapping. Do not enable the service until cooperative protocol and transport checks pass. The complete procedure and OCI alternative are in `deploy/edge/README.md`. Recovery boundaries are in `docs/inverter-resilience.md`.

# Visualize your energy

Start with the included Grafana SQL dashboard. Select a recent time window, inspect Grid first, then Inverter if deployed. Missing or stale readings are not zero. Power is measured in W; energy is accumulated in Wh or kWh. Verify physical direction before interpreting export and battery flow.

{{screenshot:overview-light}}

The figure shows the separate VatioLens Web application with synthetic data; it is not the Grafana dashboard installed by the default bootstrap. For this optional focused interface, use the private WebUI profile in `deploy/web/compose.yaml` and the setup in `docs/web-ui.md` and the Administrator Guide. It needs a private API network, a locally built Web image and protected signing and viewer credentials. Do not expose it as an anonymous public proxy. The User Guide explains everyday reading of values, history and diagnostics.

# Verify your installation

From the central server's `deploy/standalone-sql` directory, check authenticated API access using its actual API port (13001 by default):

```sh
TOKEN=$(python3 bootstrap.py --token)
curl -fsS -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:13001/grid_latest
unset TOKEN
```

Do not enable shell tracing or share the token. A fresh server without a publisher may return an empty array. A configured meter should produce fresh observations with the expected source ID. A request without authorization must be rejected. Check each source separately. Compare the observed values with an independent measurement before interpreting physical energy balance. Keep demo data out of real projects.

| Symptom | First check |
|---|---|
| Bootstrap fails | Docker access, image downloads, unused ports |
| Grafana will not open | Actual loopback binding and tunnel |
| Dashboard is empty | Time window, publisher and expected source ID |
| Collector cannot connect | Broker address, ACL, publisher credential |
| Serial access denied | Stable device path and service group |
| Values look wrong | Units, timestamps, quality and field acceptance |

Do not weaken security to pass a check. Never run synthetic or destructive tests against the real installation.

## Test synthetic ingestion without hardware

Use a new disposable checkout of the same revision, not the demo or central workspace. From the parent directory of your checkouts, using the repository URL and revision from the first section:

```sh
git clone "$REPO_URL" vatiolens-smoke-clean
cd vatiolens-smoke-clean
git checkout --detach "$REVISION"
cd deploy/standalone-sql
python3 smoke.py --project vatiolens-test-first-user-clean
```

The project name must start with the prefix below. It must be unused and the checkout must not contain a generated environment file or existing project containers.

```text
vatiolens-test-
```

The test starts the minimal and observability profiles, injects synthetic data, checks security, SQL, API, Grafana and service recreation. Wait for:

```text
SQL_STANDALONE_GATE=PASS
```

The test can leave the five services running. To remove only this disposable project's containers, networks and volumes, from the same directory:

```sh
docker compose --env-file .env -f compose.yaml \
  -p vatiolens-test-first-user-clean \
  --profile '*' down --volumes --remove-orphans
```

This deletes test data. Never use this cleanup for a real deployment. Check that no project containers remain:

```sh
PROJECT=vatiolens-test-first-user-clean
docker ps -a --filter "label=com.docker.compose.project=$PROJECT"
```

Use a new checkout and project for another test. Retain the source checkout if you need to inspect evidence.

# Maintain your installation

Retain the complete checkout, `.env`, `.project`, `.mqtt-auth/` and named volumes together. Protect all recovery material and rehearse a restore in isolation. Back up SQL using the versioned lifecycle procedures, not an unverified copy of a running database directory. For backup and restore, consult:

```text
deploy/timescaledb/lifecycle/recovery.md
```

The Administrator Guide covers retention, monitoring and upgrades.

To stop the central server, first stop acquisition if it cannot safely spool offline. Then from the central deployment directory:

```sh
docker compose --env-file .env -f compose.yaml \
  -p vatiolens-home --profile observability stop
```

This retains data. Restart using the same bootstrap command and project. Never use `down --volumes` on a real installation. Verify recovery before updating and keep a rollback plan. No unattended update or universal recovery guarantee is implied.

# Advanced deployments

The recommended path does not require the following profiles. Choose only the extension you need, after the basic setup is understood. Use complete files from the same source revision, never typeset fragments.

**OCI or native edge.**

`deploy/edge/README.md`

**Existing broker or SQL infrastructure.**

`deploy/external-sql/README.md`

**Separately managed SQL.**

`deploy/timescaledb/README.md`

**Independent read-only API.**

`deploy/postgrest/README.md`

**Private WebUI.**

`docs/web-ui.md`

**Grafana integration.**

`deploy/grafana-sql/README.md`

**Verified TLS.**

`docs/transport-tls.md`

**Durable edge queues.**

`docs/edge-spool.md`

**Backup, monitoring and retention.**

`deploy/timescaledb/lifecycle/README.md`

The Reference Manual explains topology and contracts; the Administrator Guide documents detailed operational acceptance. Remote, industrial and isolated-site designs are potential applications, not certified profiles. Qualification applies to the specific tested architectures, source revisions and scenarios. See `docs/current-status.md` and `docs/validation.md` for evidence and outstanding limits.

# Optional grid energy analysis

After the basic SQL installation is working, optionally enable Grid energy analysis using the complete guide at `deploy/timescaledb/energy-cache/README.md`. Apply the extension migration only once to a qualified schema, configure the source profile, validate the worker and acquisition before enabling the host timer, and grant the actual Grafana datasource role read-only view access. Import the dashboard at `deploy/grafana-sql/grid-energy.json` and reconcile its UID with existing provisioning. Do not duplicate providers or restart acquisition services. The core bootstrap does not enable this extension automatically. Use an isolated test database and a verified recovery plan first.
