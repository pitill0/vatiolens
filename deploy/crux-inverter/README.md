# CRUX snapshot port

Use `bash deploy/crux-ports/prepare.sh /absolute/new/directory` from a clean committed checkout. It generates all three recipes and a common vendored source tarball. Review and build with pkgmk; create footprints and sign using the collection maintainer’s normal workflow. Local unsigned snapshots are not public releases.

Copy `/etc/vatiolens/inverter.conf.dist` to `/etc/vatiolens/inverter.conf` (root:root 0600). Existing live configuration is not package-owned.

# Native CRUX inverter collector

Independent package; does not replace the grid collector or its service.
After consolidation, run `bash deploy/crux-inverter/prepare-port.sh /tmp/vatiolens-inverter-port`
from a committed checkout. Inspect the local port and build with pkgmk
using the local snapshot policy documented in `deploy/crux/README.md`.
No public release or signed footprint is implied.

Before starting, configure root-owned `/etc/vatiolens/inverter.conf`
(mode 0600), choose an existing non-root UID/GID, and create the regular
log file `/var/log/vatiolens-inverter.log` (0640, owned by that UID/GID).
Set the logger and MQTT destination; use distinct source/client IDs.
Explicitly accept candidate-only correlation. The rc script does not
create users, supervise crashes or restart a terminal protocol failure.
Check start/status/stop manually before adding `vatiolens-inverter` to
SERVICES. Preserve configuration on package upgrades. Log rotation remains future work. Optional authenticated MQTT is configured
using the protected `VATIOLENS_MQTT_USER` and `VATIOLENS_MQTT_PASSWORD` pair. Never start multiple inverter
collectors for the same logger without a separate coexistence evaluation.

For verified transport and optional durable queue configuration see [generic edge](../edge/README.md). The reference Inverter uses OCI, not this native alternative. Never run both.
