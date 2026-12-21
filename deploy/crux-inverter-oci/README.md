# CRUX rootless OCI integration

Install a verified local image separately, using the generic OCI build instructions.
Copy the two .dist files to /etc/vatiolens/inverter-oci.conf and inverter-oci.env.
The first must be root:root 0600, the second root:<runtime user's primary group>
0640. Configure an existing non-root user and the immutable local image ID.
Configure rootless Podman (subuid/subgid, overlay, crun, pasta, cgroupfs on CRUX).
The service loads tun and creates/checks the runtime directory. A valid clock
and network are prerequisites; boot order and actual reboot remain untested.
Never run the native and OCI inverter collectors together. Process checks are
best effort, not a distributed lock. Bounded `on-failure:5` restart policy; no automatic image pull. The updated
collector handles explicitly classified missing observation cycles and initial
TCP dial failures internally with capped waits. Unsafe protocol conditions still
terminate the process; the existing restart budget is deliberately retained.
See [resilience notes](../../docs/inverter-resilience.md). The rootless reference OCI deployment and controlled correction passed bounded field checks; long-run candidate recovery and reboot acceptance remain open. See [current status](../../docs/current-status.md).
Explicit restart recreates the container to apply configuration changes; inspect
or save previous logs before starting again. Enable in SERVICES only after
manual lifecycle and prolonged acceptance tests. No API daemon is needed.

The optional `TLS_HOST_DIR` mounts a dedicated certificate directory read-only
at `/run/vatiolens-tls`. See [transport security](../../docs/transport-tls.md)
for client policy, namespace migration constraints and certificate permissions.
