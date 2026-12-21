# CRUX snapshot port

Use `bash deploy/crux-ports/prepare.sh /absolute/new/directory` from a clean committed checkout. It generates all three recipes and a common vendored source tarball. Review and build with pkgmk; create footprints and sign using the collection maintainer’s normal workflow. Local unsigned snapshots are not public releases.

Copy `/etc/vatiolens/grid.conf.dist` to `/etc/vatiolens/grid.conf` (root:root 0600). Existing live configuration is not package-owned.

Configure `/etc/vatiolens/grid.conf` as root (mode 0600), choose an existing
non-root numeric UID, the actual serial device GID, a stable device path,
and a reachable MQTT broker. Create `/var/log/vatiolens-native.log` mode
0640 owned by that UID/GID before starting. Use unique source/client IDs.
Enable `vatiolens` in SERVICES in `/etc/rc.conf` only after a successful
manual start/status/stop test. Keep configuration protected on upgrades
using CRUX pkgadd.conf rules. The service does not auto-create users.
Never run two collectors on the same serial adapter. SSD is lifecycle
management, not a crash supervisor. Log rotation acceptance remains open. The native wrapper supports optional MQTT authentication, verified TLS and a private durable spool; see [edge deployment](../edge/README.md). Reference TLS migration is pending. The adapter must be physically receive-only.
