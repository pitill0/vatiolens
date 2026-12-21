# Collector-only container (candidate)

Requires Linux Docker Engine and Compose, a physically receive-only serial
adapter and an existing MQTT broker. This is not the full monitoring stack.
From the repository root:

```sh
cd deploy/docker
cp .env.example .env
# Set SERIAL_DEVICE, SERIAL_GID (stat -Lc %g DEVICE), MQTT_BROKER and IDs.
docker compose up -d --build
docker compose logs -f collector
```

The image runs the native binary as PID 1 with a non-root UID, read-only
filesystem, no capabilities, and read-only access to the single serial
character device. The device's host permissions must allow group read.
No host ports are exposed. A device unplug/replug may require container
recreation because Docker device mappings can retain the old major/minor.
Rootless device group access varies by runtime; rootful Docker is the target.
Do not start this beside another collector on the same adapter or reuse a
live MQTT client ID. This older Compose example exposes only the plain TCP configuration. The runtime now supports authentication, verified TLS and optional spools; use the [generic edge profiles](../edge/README.md) for current deployment settings. Do not expose the legacy profile to an untrusted network.
The builder tag is a candidate matching the development toolchain; verify
availability and pin its digest before public distribution.
