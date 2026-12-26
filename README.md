<div align="center">
  <img src="assets/branding/vatiolens-header.png" alt="VatioLens — See your energy. Understand its flow." width="100%">
</div>

# VatioLens

**See your energy. Understand its flow.**

VatioLens is an open-source, self-hosted energy telemetry platform. Collect energy measurements, keep them on your own infrastructure and understand your grid, solar and battery flows without a mandatory cloud service.

**Easy to try. Simple to deploy. Powerful when needed.**

## Try it without hardware

With Git, Python 3.10+ and Docker Compose v2 available, follow the [Getting Started guide](docs/getting-started.md), or start a fresh demo checkout:

```sh
git clone https://github.com/pitill0/vatiolens.git vatiolens-demo
cd vatiolens-demo/deploy/standalone-sql
python3 demo_sql.py --project vatiolens-demo-example
```

Open the Grafana URL printed by the demo (normally `http://127.0.0.1:23000`). Sign in as `admin` with the generated `GRAFANA_PASSWORD` in the local `.env`; choose the DEMO dashboard. To retrieve the generated password from the current deployment directory:

```sh
grep '^GRAFANA_PASSWORD=' .env
```

Run this only in a private local terminal. Copy the value after the equals sign, not the variable name. Do not share the output or the environment file. The default demo is a finite historical synthetic snapshot, not a live feed. All measurements are synthetic. The [quick guide](docs/getting-started.md) explains how to stop, resume and resolve port conflicts.

## Install and extend

| I want to... | Start here |
|---|---|
| Try VatioLens without devices | [Getting Started](docs/getting-started.md) |
| Install a real monitoring system | [Deployment Guide](docs/manuals/chapters/deployment.md) |
| Understand energy readings | [User Guide](docs/manuals/chapters/user.md) |
| Use existing infrastructure or maintain a deployment | [Administrator Guide](docs/manuals/chapters/administrator.md) |
| Contribute code | [Developer Guide](docs/manuals/chapters/developer.md) |

The recommended central stack provides MQTT, TimescaleDB, the SQL ingestor, authenticated read-only PostgREST and optional Grafana. Use the included bootstrap and complete versioned configuration; no InfluxDB or Telegraf is required. Add a compatible Grid receiver or optional experimental inverter collector as needed. VatioLens Web is a separate presentation component, not installed by the default central bootstrap.

![VatioLens data paths](assets/architecture/data-paths.svg)

## What makes VatioLens different?

- Passive, receive-only Grid observation of a compatible existing meter exchange.
- Optional cooperative local inverter acquisition, with explicit provenance and quality.
- Local storage, durable publication options, read-only API and independent visualization.
- Single-host, distributed and existing-infrastructure deployment options.

VatioLens complements Home Assistant and Solarman; it is not a general-purpose automation system. Autonomous monitoring, remote infrastructure, isolated sites and industrial self-consumption are potential applications, not certified deployment profiles. Physical compatibility, safety and field acceptance must be established separately. Multi-site and industrial-scale qualification are outside the first-release scope.

## Technical documentation

Read only what you need: [Reference Manual](docs/manuals/chapters/reference.md), [architecture](docs/architecture.md), [hardware](docs/hardware.md), [API](docs/api.md), [telemetry](docs/telemetry.md), [security](docs/security.md), [validation](docs/validation.md), [current status](docs/current-status.md), [performance](docs/performance.md), [design decisions](docs/decisions/README.md) and [technical report](docs/report/README.md). [Build the PDF manuals](docs/manuals/README.md) from the versioned source. Configuration files are used whole from Git, not copied from PDF fragments.

## Contributing and license

See [Contributing](CONTRIBUTING.md) and [Roadmap](ROADMAP.md). Run `go test ./...`, `go vet ./...` and `python3 tools/run_unit_tests.py` in a suitable development environment.

VatioLens source is distributed under [Apache-2.0](LICENSE); see [licensing](LICENSING.md), [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md) for applicable terms and attributions.

## Project scope and responsibility

VatioLens is an independent, community-oriented, open-source energy telemetry project distributed as source code, together with its documentation.

It is provided on an "AS IS" basis, without warranties or commitments to support, maintenance or availability, subject to the Apache License 2.0 and applicable law.

VatioLens is not a certified electrical protection, industrial safety or safety-critical control system. Operators are responsible for assessing its suitability, validating their deployments and complying with applicable safety and regulatory requirements. Electrical work should be performed by appropriately qualified personnel. Experimental profiles require independent validation.

The project does not provide hosted services or official prebuilt container images. Users build and operate their own deployments. Public build procedures must not require access to the project's private infrastructure or registry.


## Optional grid energy analysis

See the [grid energy analysis guide](docs/grid-energy-analysis.md) for the opt-in persistent energy cache and dashboard.
