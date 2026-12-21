# Generic Linux edge collectors

The Go binaries own acquisition, aggregation/publication and signal handling.
The host service manager or container runtime owns process lifecycle. No CRUX
init script is required inside an OCI image. Grid and inverter are separate
processes; never start two collectors for the same physical endpoint. The grid
observer requires the existing receive-only hardware boundary. Inverter
acquisition is cooperative and experimental; explicit opt-in is required.

## Build and configuration

From the repository root with a Go toolchain matching `go.mod` or later:

```sh
go test ./...
go vet ./...
CGO_ENABLED=0 go build -trimpath -o /tmp/vatiolens-grid ./cmd/vatiolens-grid
CGO_ENABLED=0 go build -trimpath -o /tmp/vatiolens-inverter ./cmd/vatiolens-inverter
```

The grid `run` command accepts its existing flags (which override the new
environment defaults). `VATIOLENS_SERIAL_DEVICE`, `VATIOLENS_MQTT_BROKER`,
`VATIOLENS_SOURCE_ID` and `VATIOLENS_MQTT_CLIENT_ID` map to those defaults.
The inverter uses its existing environment configuration. Both use the same
optional MQTT pair `VATIOLENS_MQTT_USER` and `VATIOLENS_MQTT_PASSWORD`, also
supported by grid `publish` and MQTT demo mode. Both must be nonempty or both
empty; empty preserves legacy anonymous-broker compatibility. Standalone
requires authentication. Copy only the publisher-specific credentials from the
protected server configuration; never distribute its database or JWT secrets.
Use distinct client IDs, and ACLs that match the source ID. The default
standalone ACL permits `grid-meter-01` and `inverter-01` only; arbitrary source
IDs need an explicit ACL and dashboard changes. Do not send test samples into
production. Verified MQTT TLS is an opt-in client candidate; see
[transport security](../../docs/transport-tls.md). Do not expose MQTT publicly. Environment credentials are visible to privileged inspection and
potentially other processes of the same UID. Never attach env files or raw
container inspection to reports.

## Native Linux (systemd)

Create a dedicated unprivileged user/group `vatiolens-edge` using the host's
account management tools. Install the two binaries under `/usr/local/bin` with
0755 permissions and the units from `systemd/` under `/etc/systemd/system`.
As root, create `/etc/vatiolens` and copy the applicable `*.env.example` to
`/etc/vatiolens/grid.env` or `inverter.env`, root-owned mode 0600. Set the real
broker and hardware settings; add the service user to the group owning the
serial device for grid only. Check the stable device symlink and group on the
host. Do not grant write permission to the observer unnecessarily. The unit
uses a restricted service user, no capabilities, bounded restart and SIGTERM
shutdown. Device access and restart after host boot are separate field gates.
After ensuring the previous collector is stopped and the connection is safe,
run `systemctl daemon-reload`, then `systemctl enable --now vatiolens-grid`
(or `vatiolens-inverter`). Inspect `journalctl -u vatiolens-grid` and stop with
`systemctl stop vatiolens-grid`. Disable the service before changing runtimes.

## Generic Docker Compose

Use distinct deployment directories/projects if operating multiple edges.
From this directory create only the relevant protected env files (umask 077):

```sh
umask 077
cp grid.env.example grid.env
cp .env.example .env
# Edit both files before starting grid; set real serial path/GID and broker.
docker compose -f compose.grid.yaml up -d --build
# Or for inverter, with its own credentials and explicit opt-in:
cp inverter.env.example inverter.env
# Edit inverter.env before starting.
docker compose -f compose.inverter.yaml up -d --build
```

These separate Compose files let inverter operate without a serial device.
Use an explicit `-p` per deployment if running both. Set the grid host serial
path and numeric device GID in `.env`; Compose maps it read-only to
`/dev/vatiolens`. The process runs as UID/GID 65532 with the device group added
and no extra capabilities. Rootless serial mapping is runtime-specific and
requires a separate permission check. The scratch images execute the binary
directly as PID 1; there is no shell or init script. A container's loopback is
not the broker host: replace the example URL with a reachable broker address.
The [standalone SQL](../standalone-sql/README.md) listener is loopback-only by
default; arrange a trusted tunnel or a reviewed network configuration before
using a remote edge. Use `docker compose -f compose.grid.yaml stop` (or the
inverter file) before switching runtimes. Podman OCI compatibility, real serial
mapping, actual systemd activation and physical inverter coexistence are not
established by an AMD64 synthetic gate.

## CRUX

The existing [native grid](../crux/README.md), [native inverter](../crux-inverter/README.md)
and [CRUX OCI integration](../crux-inverter-oci/README.md) are retained. The
optional MQTT pair can be set in their existing protected configuration files;
the native rc scripts export the pair, while the OCI service uses its env file.
No change to an installed reference service is required by this candidate.

## Inverter recovery

The production CLI keeps the same MQTT worker while renewing failed observation
sessions. Known external-cycle absence and pre-session TCP dial failures retry
with cancellable exponential waits of 5, 10, 20, 40, 80 and at most 120 seconds.
A missing fresh cycle during timing recovery closes the connection and imposes
a 120-second cooldown before the next observation-only session. No correlation,
sequence history or timing window is carried across sockets. The next session
must independently satisfy the existing cooperative policy before any request.
A completed session resets the delay and bounded in-session transport budget.

Invalid or ambiguous protocol data, partial observation frames, unknown traffic,
exhausted timing skip/deadline budgets and unclassified errors remain terminal.
In-session transport errors retain the three-failure budget. Host restart policies
remain bounded; do not make them unlimited as a substitute for protocol safety.
SIGTERM cancels both active observation and cooldown waits; queued MQTT work
retains its existing bounded shutdown behavior.

See the [resilience acceptance and rollout notes](../../docs/inverter-resilience.md).

## Acceptance boundaries

The disposable edge gate builds both generic images from source, runs Go tests
and vet, checks their non-root scratch entrypoints, checks the common publisher
against authenticated MQTT for each source and verifies the grid publisher CLI
through SQL. Native unit files and OCI Compose are checked structurally; the gate
does not operate hardware, install host services or certify ARM64. Full hardware,
external infrastructure and demo acceptance remain separate work.

`tools/edge_portability.py` is a separate offline runtime gate for rootless AMD64 Podman and ARM64 cross-builds. It does not claim native ARM64 execution or physical acquisition. See the [SQL demo and portability guide](../standalone-sql/demo.md).

Native ARM64 offline acceptance uses `tools/arm64_native_gate.py` with the exact cross-build archive (verified SHA-256), then constructs disposable scratch test images from those binaries and compares native and container behavior. Grid executes a deterministic model, inverter rejects missing opt-in, ingestor rejects absent MQTT configuration. These are native CPU/ABI and OCI execution checks, not a native source-build or complete server/physical acquisition gate. No hardware or production network is accessed.

## Optional durable publication

See the [spool contract](../../docs/edge-spool.md). Do not enable until actual
edge timing/storage acceptance is complete. Native systemd units provision
`/var/lib/vatiolens-grid` and `/var/lib/vatiolens-inverter` with mode 0700;
set `VATIOLENS_SPOOL_DIR` in the matching protected environment file to that
path. CRUX native: precreate separate directories with `install -d -m 0700
-o RUN_UID -g RUN_GID /var/lib/vatiolens-grid` (use the actual grid serial GID,
not the literal placeholders), then set the matching `VATIOLENS_SPOOL_DIR` in
its protected shell config. Use the inverter's own UID/GID and directory.

Rootful Compose: precreate a dedicated directory owned by 65532:65532, mode
0700; set `GRID_SPOOL_PATH` or `INVERTER_SPOOL_PATH` in the deployment `.env`
and use both Compose files for **every** lifecycle command, for example
`docker compose -f compose.grid.yaml -f compose.grid.spool.yaml up -d --build`.
The optional overlay binds only that directory read-write; the root filesystem
remains read-only. For rootless Podman use `podman unshare` to inspect/set
ownership in the container's UID namespace, not host UID 65532 blindly.
Do not share directories, change the destination identity with pending records,
or delete pending files during rollback. Stop the old collector before switching
and keep a separate rollback plan for the pending backlog.

CRUX rootless OCI: set `SPOOL_HOST_DIR` in protected `inverter-oci.conf` to a
precreated directory accessible to `RUN_USER`; from that user's Podman
namespace verify `podman unshare stat -c '%u:%a' PATH` returns `65532:700`.
Use `podman unshare chown 65532:65532 PATH` only when provisioning a new empty
spool; the rc script checks mapping and mounts the directory without chowning
existing data. Keep `VATIOLENS_SPOOL_DIR` empty in the OCI env file when using
this managed bind. Do not mount an ephemeral container directory as a spool.

To opt into segmented persistence, set `VATIOLENS_SPOOL_FORMAT=segment` in
the collector's protected environment file (or native CRUX configuration)
and provision a new dedicated spool directory. The default file format is
unchanged. Never reuse a directory across formats. See
[spool design](../../docs/edge-spool.md) for replay and retained capacity.

Reference Grid Segment and Inverter File are deployed with bounded field evidence; the 13 December correction is active. This does not waive storage qualification on other hardware. See [current status](../../docs/current-status.md). Dedicated TLS staging is not authorized yet.
