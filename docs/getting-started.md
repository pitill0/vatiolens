# Getting started with VatioLens

Try the complete monitoring pipeline without connecting hardware. VatioLens runs locally and uses real storage, MQTT and visualization with simulated measurements.

## 1. Prepare your machine

Use Git, Python 3.10+ and Docker with Compose v2 (`up --wait`). Linux or Docker Desktop on Apple Silicon is suitable for the synthetic demo. You need internet access for the first local image build and enough space for container images and volumes. Check:

```sh
python3 --version
git --version
docker version
docker compose version
docker compose up --help
```

If Docker requires sudo under your host policy, export `VATIOLENS_SUDO=1` for Python commands and use sudo for direct Docker commands. Use the same Docker context throughout. Use a fresh checkout, never your real monitoring workspace.

## 2. Get the code

```sh
git clone https://github.com/pitill0/vatiolens.git vatiolens-demo
cd vatiolens-demo
cd deploy/standalone-sql
```

For a particular release, check out its tag before entering `deploy/standalone-sql`. If testing a release candidate distributed as a Git bundle, clone that bundle instead of the URL; the remaining steps are identical.

## 3. Start the demo

```sh
python3 demo_sql.py --project vatiolens-demo-example
```

The first run downloads public dependencies, builds VatioLens locally, creates its own credentials and starts Mosquitto, TimescaleDB, the ingestor, PostgREST and Grafana. No private registry or physical device is required. Wait for `DEMO_READY` and the printed Grafana URL (normally `http://127.0.0.1:23000`). If those ports are occupied, start from a fresh demo checkout with automatic port allocation:

```sh
MQTT_PORT=0 API_PORT=0 GRAFANA_PORT=0 \
  python3 demo_sql.py --project vatiolens-demo-example
```

## 4. See your first data

Open the printed Grafana address on the same machine. Sign in as `admin` with `GRAFANA_PASSWORD` from the generated `.env` in this directory (open it in a local editor; never share it). To retrieve the password locally:

```sh
grep '^GRAFANA_PASSWORD=' .env
```

Run this only in a private local terminal. Copy the value after the equals sign, not the variable name. Do not share the output or the environment file. Open Dashboards and select the dashboard marked DEMO. Choose a recent time range. The default run publishes twelve synthetic sample pairs spaced one minute apart. The default demo is a historical snapshot, not a live feed. It is finite, not a continuous simulation.

Optional: explore a bounded live scenario using the same project:

```sh
python3 demo_sql.py --project vatiolens-demo-example \
  --scenario cloudy --samples 120 --spacing 1 --live
```

## 5. Stop or explore further

```sh
docker compose --env-file .env -f .demo-compose.yaml \
  -p vatiolens-demo-example --profile observability stop
```

This retains data and credentials. Reuse the same directory and project to resume. Never turn this demo into a physical installation; start a separate checkout.

Next: [Install your central server and connect a meter](manuals/chapters/deployment.md). For the underlying configuration see [SQL deployment](../deploy/standalone-sql/README.md) and [demo details](../deploy/standalone-sql/demo.md). The optional dedicated [VatioLens Web UI](web-ui.md) is not part of this demo. VatioLens is monitoring software, not a certified electrical protection or control system.
