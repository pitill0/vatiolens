# OCI inverter collector

Build a static binary for the target Linux architecture from the reviewed
source (`CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o
/path/to/context/vatiolens-inverter ./cmd/vatiolens-inverter`, using amd64
for x86-64). Copy this Dockerfile into that otherwise empty context and
build with Docker or Podman, explicitly selecting the target architecture.
Explicitly set the context executable to mode 0755 and build with a
normal umask (022), even if the private audit workspace uses umask 077.
Verify that the executable and its parent directories are accessible by
UID/GID 65532; a matching content hash alone is not sufficient. The
035E6A15D smoke test confirmed this procedure on rootless ARM64 Podman.
Do not place binaries or local configuration in Git.

The scratch image uses UID/GID 65532, has no published ports or devices,
and requires only outbound TCP access to the configured logger and broker.
Configure `.env` from `.env.example` before using Compose. Candidate-only
telemetry requires explicit opt-in. The container has no automatic restart
policy so terminal ambiguity and exhausted recovery cannot be hidden by
the orchestrator. Start again manually after reviewing the failure.
The current runtime supports plain TCP MQTT only; authentication and TLS
remain pending. Do not run native and OCI inverter collectors together.

For the maintained generic optional TLS/spool profiles see [edge deployment](../edge/README.md); the rootless reference rollout and remaining gates are in [current status](../../docs/current-status.md).
