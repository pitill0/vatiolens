# 038F — Web UI implementation and reference operation

Implemented and deployed in the supervised reference installation; see the
[bounded qualification evidence](web-qualification.md). The web service is a read-only Go backend with
embedded HTML/CSS/JavaScript/SVG, no frontend runtime or external assets.
See [energy semantics](web-energy.md), [API](api.md) and [validation](validation.md).
The UI offers Overview (live flow, SOC and latest daily counters), History
(1h/24h/7d and seven local calendar days), Diagnostics (raw readings,
source identities, observation/receive timestamps, quality, freshness),
English/Spanish and light/dark theme. No control of physical equipment.

## Contract and safety

All web routes require separate HTTP Basic credentials; no anonymous health
route, no public cache, no CORS, no arbitrary upstream proxy, no writes.
Only fixed GET routes are supported. The upstream JWT is minted for five
minutes from a file-held HS256 secret, role and audience as in API v1.
The secret stays on the server. It is still a signing credential: the web
service must be treated as trusted infrastructure. Never reuse the browser
password. Use high entropy credentials. Basic authentication is suitable
only on a trusted local connection or HTTPS; no multi-user/session/logout
or rate-limited public access is provided in this candidate.

`/api/live` caches the two raw latest reads for five seconds and projects
freshness anew on every response. Sources can fail independently and a
failed source is removed, not silently substituted. History and daily
responses are cached for 60 seconds per fixed profile; errors are cached
briefly by the same TTL; no stale fallback. Cache refreshes are serialized
per key, total concurrent handlers capped at 24, upstream connections at
four per host. Upstream timeouts 7s/request, 15s/cache refresh, 2 MiB per
response; redirect and environment proxy disabled. Browser polls live at
five-second intervals after completion; clears unavailable readings and
stops animation on failure or expired snapshot. Browser never receives
upstream bearer tokens. Direction opt-in defaults off. Animation requires
both candidate opt-in and temporal/quality pair eligibility; no balance
or loss estimate is emitted. A raw reading is not a verified direction.

History is restricted to fixed half-open completed UTC buckets: 1h/60s,
24h/300s, 7d/900s. Grid means are coverage weighted, inverter means sample
means; chart skips missing/low-quality or incompatible provenance buckets
and does not interpolate gaps. Daily counters use the Europe/Madrid date
contract of API v1, show the observation time, and are not finalized totals.
No claim of complete historical daily coverage or physical certification.

## Build and supervised deployment

Build a native static executable from the repository root:

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o /tmp/vatiolens-web ./cmd/vatiolens-web
```

ARM64 cross-build uses `GOARCH=arm64`. For an OCI image copy the corresponding
binary into a temporary build context with [Dockerfile](../deploy/web/Dockerfile)
(no credentials in the context) and build with the target platform. The
[Compose example](../deploy/web/compose.yaml) is separate and opt-in. The
service joins the existing external API network and a project-scoped,
non-internal access bridge (IPv6 disabled, NAT, default host binding
127.0.0.1). An internal-only bridge did not publish the port in the first
reference attempt; the second bridge corrected this without restarting other
services. The access bridge is not an egress isolation boundary. The explicit
port mapping is loopback-only; do not publish on LAN/public addresses or
attach other services to the access bridge. Container HTTP is deliberately
explicit; use a trusted local connection or SSH tunnel. For native TLS, set
the certificate and key files below; for HTTPS upstream in scratch, provide
a CA file inside the mounted secret directory (or an explicitly configured
read-only CA mount) and set its container path. No insecure TLS override.

| Environment | Meaning |
|---|---|
| `VATIOLENS_WEB_LISTEN` | Default 127.0.0.1:8080 |
| `VATIOLENS_WEB_ALLOW_HTTP` | Explicit opt-in for trusted private HTTP (default false) |
| `VATIOLENS_WEB_TLS_CERT`, `VATIOLENS_WEB_TLS_KEY` | Native HTTPS files |
| `VATIOLENS_WEB_API_URL` | Fixed PostgREST origin, no path or query |
| `VATIOLENS_WEB_ALLOW_API_HTTP` | Explicit private upstream HTTP opt-in (default false) |
| `VATIOLENS_WEB_API_CA` | Optional trusted CA PEM |
| `VATIOLENS_WEB_JWT_FILE` | Raw existing API signing secret, at least 32 bytes |
| `VATIOLENS_WEB_PASSWORD_FILE` | Separate high entropy browser password, at least 16 bytes |
| `VATIOLENS_WEB_USER` | Browser user, default viewer |
| `VATIOLENS_WEB_GRID_SOURCE`, `VATIOLENS_WEB_INVERTER_SOURCE` | Explicit distinct source IDs |
| `VATIOLENS_WEB_CANDIDATE_DIRECTIONS` | Explicit opt-in for candidate sign profile, default false |
| `VATIOLENS_WEB_GRID_MAX_AGE`, `VATIOLENS_WEB_INVERTER_MAX_AGE` | 30s and 120s defaults |
| `VATIOLENS_WEB_MAX_PAIR_SKEW`, `VATIOLENS_WEB_DEADBAND_W` | 45s and 50 W defaults |

Secret files must be regular, at most 4096 bytes, not accessible to other
users and not group-writable. Provide read access to UID 65532 or the
mapped container user as appropriate; do not make secrets world-readable.
Use private test credentials for isolated labs. Configuration changes require
restart; only language and theme are editable in the browser. The full user,
admin, developer and reference guides remain deferred until after Web UI
qualification. Bounded real PostgREST integration, AMD64 OCI and mixed load,
and supervised reference deployment are recorded separately. Subsequent
[bounded field acceptance](field-acceptance.md) includes synthetic and reference
browser and native ARM64 Web runtime. ARM64 cgroups and real PostgREST,
public/proxy hardening and physical certification remain open.

## Reference operating procedure

The supervised AMD64 service uses project `vatiolens-web`, container
`svc-vatiolens-web`, explicit `WEB_PORT=18081`, `WEB_API_NETWORK=vatiolens-timescale_sql`
and `WEB_API_URL=http://svc-postgrest:3000`. Private upstream HTTP and candidate
directions are explicit reference opt-ins, not recommended global defaults.
The original qualified binary is retained; the deployed base Compose plus
`compose.reference.yaml` overlay is the effective configuration. The overlay
sets the reference container name, access network name and attempt ownership
labels. The consolidated generic Compose now includes the access topology;
this source change is not a command to recreate the running reference service.

For a new supervised deployment, require an unused port, target directory,
project and access network; verify API audience/reader contract, fresh source
IDs, secret format and Docker cgroup support. Build the image from the qualified
binary with a credential-free context; record its SHA-256 and image ID. Keep
`.env` private, set `WEB_IMAGE` to the verified image, `WEB_SECRET_DIR` to the
private mounted directory, `WEB_GRID_SOURCE` / `WEB_INVERTER_SOURCE` to the
actual source IDs and pin the port. The reference secret root is
`/var/lib/vatiolens-web` (root:root 0700), with `secrets` and its `jwt` and
`password` files owned by 65532:65532 (0700 directory, 0600 files). The raw
HS256 signing key must be obtained by a trusted administrator and never logged,
passed as argv, or added to the image or repository. Generate a separate high
entropy viewer password. Root-owned secrets are outside the reference Docker
backup tree; recovery/rotation must be planned separately, not assumed covered.

On the reference host open an interactive SSH session before `sudo -v`
(do not feed the SSH password prompt from a shell heredoc). In the private
service directory, the installed reference Compose can be inspected with:

```sh
sudo docker compose --project-name vatiolens-web --env-file .env \
  -f compose.yaml -f compose.reference.yaml ps
```

For access from a trusted workstation, use a separate interactive terminal:

```sh
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:18081:127.0.0.1:18081 reference-host.example
```

Open `http://127.0.0.1:18081` in the browser, authenticate as the configured
viewer, and retrieve the password locally via authorized sudo without sharing
it in logs or reports. Do not expose this Basic authentication endpoint to an
untrusted network. Verify requested and effective port bindings, access bridge
membership, non-root UID/GID, zero capability masks and NoNewPrivs, read-only
root configuration, and actual cgroup v2 limits (128 MiB / half a CPU / 64 PIDs).
Check authenticated assets, live readings, history and counters and compare
existing service identities before/after. Restart policy remains `no` during
qualification; unattended reboot/recovery is not yet accepted.

Rollback is scoped to the new web project: verify ownership labels and container
identity, stop/remove only its container, remove the owned empty access bridge
and newly created image only if unused, and remove newly created configuration
and secrets only after successful cleanup and explicit recovery review. Never
remove the external SQL network, shared signing key from PostgREST, or existing
services; never run global prune. If ownership or identity cannot be verified,
stop and investigate. The failed first attempt's scoped rollback was observed
to pass; a rollback of the currently successful deployment has not been tested.
For an intentional temporary stop, retain configuration and secrets and use
the same reference Compose invocation with `stop web`, after checking identity.

The two reference Web secret files have since passed encrypted off-host readback; see [current status](current-status.md). This does not authorize live restore, secret rotation, public exposure or acceptance of the shared signing authority. No secret values belong in documentation examples.
