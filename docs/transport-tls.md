# Verified transport TLS (038D.1b.2 client candidate)

This source block does not enable TLS on a broker or database, install CA files,
restart services or migrate any installed spool. Real Mosquitto/PostgreSQL
integration and supervised rotation passed in isolated laboratories;
[reference migration](transport-migration.md) remains a separate gate.
Existing private-network `tcp://host:port` and non-strict database URLs remain
supported for compatibility; they do not provide transport confidentiality.

## MQTT runtime clients

Grid `run` and `publish`, inverter, and ingestor use the same validation.
Set the existing broker URL (`VATIOLENS_MQTT_BROKER` for edge,
`VATIOLENS_MQTT_URL` for ingestor) and the following environment settings:

```text
VATIOLENS_MQTT_REQUIRE_TLS=yes
VATIOLENS_MQTT_CA_FILE=/run/vatiolens-tls/mqtt-ca.pem
VATIOLENS_MQTT_CERT_FILE=
VATIOLENS_MQTT_KEY_FILE=
```

Use `ssl://broker.example:8883` (explicit port required). TLS 1.2 or newer,
explicit PEM trust bundle, and verification of the URL's DNS name or IP SAN
are mandatory for SSL. There is no insecure-skip-verify mode or plaintext
fallback. A plaintext address with TLS settings is rejected before acquisition.
TLS requires an explicit CA even for the ingestor's previously supported SSL
scheme. The optional certificate and key must be supplied as a pair, with
absolute paths. Keep existing MQTT user/password and scoped topic ACLs;
client-certificate authentication alone does not configure broker authorization.
The loopback-only demo/replay commands retain their existing address restrictions.

For native systemd and CRUX rc services, use readable absolute paths outside
protected homes. The CRUX rc wrappers export the four settings. For generic
edge OCI, put certificate files in a dedicated directory and use the matching
`compose.grid.tls.yaml` or `compose.inverter.tls.yaml` overlay in addition to
its base file and optional spool overlay; set `GRID_TLS_PATH` or
`INVERTER_TLS_PATH` to the host directory. The corresponding protected env file
sets the SSL URL and container paths. The overlay forces `REQUIRE_TLS=yes`.
The CRUX rootless OCI wrapper accepts `TLS_HOST_DIR` in its protected config
and maps it read-only to the same container path. Ensure the actual runtime
UID (65532 in OCI, mapped under rootless Podman) can traverse the directory and
read its files, without making private keys world-readable. Mount only the
client's CA/certificate/key, never the issuing CA private key or server key.
The older `deploy/docker*` compatibility profiles are not TLS deployment targets
in this block; use the generic edge profiles instead.

## Ingestor to PostgreSQL

Set `VATIOLENS_SQL_REQUIRE_TLS=yes` and supply a URL such as:

```text
postgresql://writer:REPLACE_ME@db.example:5432/vatiolens?sslmode=verify-full&sslrootcert=%2Frun%2Fvatiolens-tls%2Fsql-ca.pem&connect_timeout=5
```

Percent-encode real credentials and option values. Strict mode accepts only
one explicit host/port, user and database, with `sslmode=verify-full`, an
absolute readable CA PEM file, and optional `connect_timeout` and
`application_name`. Reject duplicate/unknown options and external transport
overrides. The PostgreSQL driver performs the actual TLS verification; enforce
TLS 1.2+ and encrypted-only connections on the server as part of the future
service gate. Strict SQL client-certificate configuration is not in this block.
Keep the writer's existing least-privilege grants. Other SQL clients (Grafana,
PostgREST, operational tools) are not migrated by this candidate.

For the external SQL profile combine `compose.yaml` and `compose.tls.yaml`.
Set `INGESTOR_TLS_PATH` to a dedicated certificate directory on the host,
MQTT CA and optional client files to absolute paths under `/run/vatiolens-tls`,
and the strict database URL in the protected `.env`. The overlay forces both
strict flags and mounts the directory read-only. Neither profile provisions
external server certificates, listeners or ACLs.

## Rotation and future migration constraints

MQTT publishers read trust and optional identity files when connecting. Existing
sessions are not force-disconnected. The ingestor reads MQTT configuration on
process start; restart only in a supervised maintenance window. PostgreSQL
rotation/reconnect behavior must be verified with the actual driver/server.
For CA rotation, deploy an overlapping old+new trust bundle first, then rotate
the server identity and reconnect clients under observation. Remove the old CA
only after confirming all relevant clients have migrated; maintain a rollback
bundle during the change. Use atomic replacement within the mounted directory
for each PEM file. A certificate/key pair is not an atomic two-file update;
install and validate the new pair in a dedicated versioned directory and switch
configuration during supervised restart. Never report secret contents.

The edge spool namespace contains the literal broker URL, source topic and
client ID. The TLS endpoint changes this namespace. Do **not** reuse or edit
an old namespace marker, delete queued files, or change the address during the
current soak. A later migration gate must drain and verify old pending data,
stop the old writer, preserve its spool and rollback state, and create a fresh
qualified namespace; reconcile committed SQL payloads and measure any acquisition gap explicitly.
Reference transport remains unchanged; the isolated Inverter update did not change scope.

## Acceptance boundaries

The Go tests generate ephemeral keys and exercise TLS handshakes: trusted and
untrusted CA, DNS/IP match, wrong hostname, expired certificate, older protocol,
mutual authentication, and overlapping/retired trust bundles. They also check
strict SQL URL policy and legacy compatibility. These tests are not broker,
PostgreSQL, ACL, spool migration, or full production security certification.

Real service integration, rotation and dual-broker handover have subsequently passed within limits. The selected dedicated broker, offline queue policy and encrypted escrow are recorded in [current status](current-status.md). Actual runtime credentials, certificate-to-user policy and reference TLS cutover remain pending.
