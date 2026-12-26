# Deployment boundaries

The intended administrator audience is an operator of a private, self-hosted installation. The versioned installation and operations documents remain the maintained procedures for the selected revision. This draft does not authorize hardware wiring, public exposure or a live transport cutover.

# Source-derived deployment example

The complete edge Dockerfile illustrates the OCI build and non-root runtime stages. Start with the Deployment Guide for a practical installation walkthrough.

{{listing:edge-dockerfile}}

# Operational acceptance

A complete deployment procedure must cover configuration, access control, backups, restore validation and rollback. Test in isolation before connecting acquisition hardware. Follow the [deployment boundaries](#deployment-boundaries) above.

# Deployment foundations and prerequisites

## Choose the deployment before installing

VatioLens separates acquisition, durable transport, SQL storage and presentation. An administrator may place these responsibilities on separate hosts or combine them where resource and isolation requirements permit. The reference topology is not a requirement to reproduce its host names or operating systems. Keep a record of the actual equipment, firmware, physical interfaces, source identities and software revisions before making changes.

VatioLens is a monitoring platform, not a protective controller. Arrange qualified electrical work independently of software deployment. Do not connect a receiver or issue inverter requests merely because an adapter fits the connector. Establish the electrical characteristics, protocol and coexistence conditions first. Preserve existing monitoring and control functions.

## Select an evidence-backed profile

| Profile | Evidence and limitations |
|---|---|
| Reference edge | Native ARM64 Grid collector and rootless OCI Inverter collector; equipment-specific field evidence |
| Reference server | AMD64 Docker with SQL-primary ingestion and independent presentation |
| Isolated minimal and observability Compose profiles | Laboratory bootstrap and recreation; not a clean-host production qualification |
| ARM64 native and OCI binaries | Offline execution exercised; physical equipment acceptance remains separate |
| ARM64 Web | Synthetic authenticated API exercised; actual ARM64 PostgREST integration and cgroup enforcement remain open |

The 038B portability records and the Reference Manual describe the tested profiles. Building an image for a target architecture does not establish that its complete deployment works there. Treat other combinations as candidates requiring their own acceptance. Use a supported host operating system and runtime appropriate to the selected profile; CRUX rc.d and rootless Podman are reference implementation choices, not universal installation prerequisites.

## Plan the components and trust boundaries

| Responsibility | Administrator preparation |
|---|---|
| Grid acquisition | Confirm meter profile, passive receive path and electrical non-interference |
| Inverter acquisition | Confirm bounded cooperative protocol and existing client coexistence |
| Edge persistence | Allocate writable persistent storage and supervise backlog and free space |
| MQTT transport | Define broker reachability, identities, topic permissions and transport security |
| SQL ingestion | Establish database lifecycle, restricted writer and schema compatibility |
| Presentation | Provide restricted read access, private network exposure and browser access policy |
| Recovery | Define backup destination, restore procedure and recovery objectives |

Grid and Inverter do not share identical acquisition guarantees. The former observes an existing conversation; the latter uses bounded cooperative requests. Qualify each separately before enabling both. Do not enable physical direction labels simply because signed measurements are available.

## Host and resource readiness

Inventory CPU architecture, operating system, container runtime, available memory, persistent storage, time synchronization, network interfaces and administrative access. Record which services run natively and which run in containers. Verify that required storage is writable by the intended runtime identity and persists across recreation. A rootless runtime needs its own user-namespace and storage prerequisites; a successful image build alone does not demonstrate runtime isolation.

The reference nominal cadence is one Grid observation per second and one Inverter observation per 30 seconds, or 89,280 observations per day together. The bounded storage model in the Reference Manual estimates approximately 4.28--4.45 GB per 30 days for relation allocation alone. This is a planning illustration, not a minimum disk specification. Allow separately for WAL, backups, database overhead, edge queues and free-space policy. Measure actual growth before setting retention or purchasing storage. Do not count two queues on the same filesystem as independent capacity.

Use synchronized clocks and record the time zone used for daily presentation. Preserve observation timestamps across buffering and replay. Verify network reachability between the intended components without opening unnecessary public listeners. Local-first operation does not remove the need for authentication, access control or recovery planning.

## Pre-installation acceptance checklist

| Check | Evidence to retain |
|---|---|
| Equipment and physical interface | Model, revision, approved connection and coexistence review |
| Runtime and architecture | Versions, architecture and target execution test |
| Software provenance | Revision, image identity and configuration inventory |
| Storage and time | Persistent paths, capacity estimate and clock status |
| Network and credentials | Intended communication paths and identity policy, without secret values |
| Recovery | Backup destination, access and planned restore test |
| Change control | Baseline, rollback boundary and acceptance owner |

A successful checklist is permission to proceed with a bounded installation test, not permission to migrate a live installation. Test on an isolated environment first. Keep production credentials and private evidence out of example configuration and public reports. The following chapters build on these prerequisites with installation and security guidance; operations and recovery remain separate increments.

# Installation and configuration

## Freeze the installation inputs

Use a single reviewed source revision for binaries, image definitions, schema migrations and configuration examples. Record the image identities, target architecture and runtime. Do not mix a collector from one revision with an unreviewed configuration from another. Keep a separate site configuration and secret store; never edit a published example to contain real credentials.

The 038B records describe isolated minimal and observability Compose profiles, repeat bootstrap and recreation. Select the corresponding tracked files from the chosen revision rather than constructing a new stack from the reference host's service names. The following commands are read-only discovery commands, run from the checked-out repository; they are not an installer.

```sh
git rev-parse HEAD
git status --short
git ls-files | grep -Ei 'compose|dockerfile|containerfile|migration|example|runbook|deploy'
```

Review the selected profile, its documented invocation, environment inputs and volume mappings together. The exact invocation is profile-specific. Do not assume that a Compose file is a complete deployment merely because it exists. Resolve any missing installation inputs before starting services. This chapter provides the deployment sequence and acceptance boundaries; a clean-host installation walkthrough remains a separate qualification task.

## Install in dependency order

| Stage | Configuration to establish | Evidence before proceeding |
|---|---|---|
| Persistent storage and network | Dedicated storage paths, runtime identities, private network and clock | Writable persistent paths and intended reachability |
| MQTT broker | Endpoint, separate publisher and subscriber identities, topic policy and session persistence | Authorized delivery and rejection of unauthorized access |
| SQL store | PostgreSQL 17 / TimescaleDB reference compatibility, database roles and migration state | Schema and extension checks; restricted writer and reader access |
| MQTT ingestor | Broker and SQL connection settings, unique subscriber identity and intended topic scope | Controlled observation committed to SQL; duplicate replay reconciled |
| Edge collectors | Source identity, hardware profile, cadence, transport settings and separate persistent queues | Qualified acquisition and successful delivery for each source |
| PostgREST and Web | Restricted read contract, server-side credentials and private browser access | Authenticated reads, freshness and missing-data behavior |
| Optional Grafana | Restricted SQL datasource and compatible dashboards | Queries and dashboard targets verified |

This is a dependency order, not a command list. Individual services may start in another order if their documented readiness and retry contracts allow it. Process startup is not acceptance of the complete data path.

## Prepare the broker and SQL services

Use the selected profile's broker configuration and define unique identities for publishers and subscribers. Check topic authorization, session persistence and bounded queues. The reference deployment still uses a shared plaintext MQTT listener and plaintext SQL clients at the declared evidence cutoff; that is not a recommendation for new installations. The dedicated TLS design has isolated laboratory evidence, not completed production migration acceptance. Do not switch a running deployment to the candidate transport as part of this installation procedure.

The SQL-primary path uses a dedicated PostgreSQL 17 / TimescaleDB instance and Go MQTT ingestor. Apply the tracked schema bootstrap and migrations in their documented order, with the appropriate migration identity; use restricted runtime roles thereafter. Confirm the extension and schema before allowing ingestion. Keep SQL private; do not publish a database port simply to connect a service on the same private network. The minimal SQL-only profile does not require Telegraf or InfluxDB. Do not delete legacy data or services as an installation prerequisite.

## Configure acquisition separately for each source

Grid is passive receive-only acquisition of an existing meter conversation. Establish electrical compatibility, non-interference and the supported meter profile before connecting anything. Inverter uses bounded cooperative requests; confirm the protocol and existing client coexistence before enabling it. Follow the equipment-specific reviewed procedure, not generic serial settings. A matching connector or valid decoded frame is not evidence of physical compatibility.

The reference Grid collector runs natively on ARM64 and the Inverter collector runs in rootless OCI on ARM64. Native service management and OCI lifecycle commands are not interchangeable. Use the actual target profile's service definitions, configuration examples and documented binary invocation. Check runtime permissions and persistent queue ownership separately for each collector. Do not reuse a source identity or queue directory between independent acquisition processes. Start and accept one source at a time.

## Connect the read services

The Web service uses PostgREST rather than direct SQL access. Configure its upstream and server-side credentials using the selected revision's documented contract. Keep signing credentials away from browsers. Grafana is optional and reads through a restricted SQL datasource. Neither presentation service is necessary for acquisition or SQL ingestion. Begin with private access and verify authentication, read permissions and failure behavior before permitting additional clients. Public exposure requires a separate security review.

## Initial acceptance and rollback boundary

| Observation | Expected interpretation |
|---|---|
| Collector running | Process health only; acquisition still requires evidence |
| Broker acknowledgement | Transport delivery boundary, not SQL persistence |
| SQL observation committed | Storage evidence for that observation, not physical accuracy |
| Authenticated Web read | Read path works for the tested request |
| Fresh independent Grid and Inverter readings | Source-specific availability; not proof of physical direction or correlation |
| History and diagnostics | Check coverage and quality; missing data must remain distinguishable from zero |

Retain the revision, redacted configuration inventory, service status, controlled observation identifiers and reconciliation results. Test recreation without discarding persistent volumes. Never use a destructive volume reset as a troubleshooting shortcut. If a stage fails, stop advancing, preserve queues and evidence, and return to the last accepted boundary using the selected profile's reviewed recovery procedure. Do not perform an unqualified rollback against a changed SQL schema. Keep live migration and physical direction acceptance separate from installation checks.

# Security and hardening

## Establish the security baseline

Keep a site-specific inventory of endpoints, runtime identities, authorized topics, SQL roles, credential locations, network boundaries and backup access. Record whether each control is implemented in source, demonstrated in a laboratory, or verified on the actual deployment. These states are not interchangeable. The Reference Manual records the evidence cutoff of 13 December 2026; later operational acceptance must be established separately.

The reference deployment at that cutoff retains shared plaintext MQTT and plaintext SQL clients. The dedicated TLS design is implemented and tested in isolation but is not accepted for production cutover. Use the private reference access profile; do not expose the reference services directly to the Internet. This chapter is an administrative checklist, not permission to migrate a running system.

- **Physical acquisition.** Administrative control: Qualified hardware profile and non-interference. Acceptance evidence: Source-specific electrical and protocol acceptance.
- **Collector to broker.** Administrative control: Separate identities, scoped topics, verified TLS candidate. Acceptance evidence: Authorized delivery and negative authorization probes.
- **Broker to ingestor.** Administrative control: Independent subscription and session policy. Acceptance evidence: Intended subscription and session isolation.
- **Ingestor to SQL.** Administrative control: Restricted writer and verified SQL TLS candidate. Acceptance evidence: Exact committed observations and denied unauthorized access.
- **Read services.** Administrative control: Restricted SQL reader, authenticated HTTP contract. Acceptance evidence: Allowed reads and rejected writes.
- **Browser access.** Administrative control: Loopback binding and approved SSH access. Acceptance evidence: Bind address, authentication and route checks.
- **Recovery.** Administrative control: Protected logical backups and separate secret escrow. Acceptance evidence: Integrity and isolated restoration.

## Isolate services and limit exposure

Inventory listening sockets and container port publications before allowing access. On Linux, `ss -lnt` is a read-only starting point; compare its output with the selected runtime configuration and firewall policy. Host socket listings alone do not prove that a port is unreachable from another network. Test reachability from the intended client network and an unauthorized network in an approved test environment. Keep the broker, SQL and API on the smallest required network scope. A private container bridge is not a security guarantee, and outbound connectivity must be reviewed separately.

The first-release reference Web profile is private loopback access through SSH. Use the site-approved SSH account and forwarding policy; do not publish Web, PostgREST or SQL ports merely for convenience. Public reverse-proxy exposure, internal HTTP encryption and access-bridge egress require separate review. Basic authentication must not be sent over an untrusted plaintext connection.

## Configure transport identities and trust

Assign distinct MQTT publisher and subscriber identities. Scope publication and subscription to their documented topics; deny unrelated reads and writes, including wildcard and retained-message access where applicable. Client IDs identify sessions, not authorization principals. The shared-broker experiments showed that topic ACLs did not prevent duplicate client-ID displacement. The selected candidate therefore uses an independent TLS-only broker, its own persistence and network, and no bridge to the legacy broker. Certificate-to-user binding and client policy on the actual broker still require acceptance.

The strict MQTT candidate requires an SSL URL with an explicit port, a PEM trust bundle, TLS 1.2 or newer and server identity verification against the URL host. A client certificate and private key, if configured, must be supplied together. Do not disable identity checks to work around certificate errors. Keep the issuing CA private key off runtime hosts. Use the selected revision's actual configuration contract; the native and OCI certificate locations differ.

The strict SQL candidate requires a single explicit host, port, user and database. Use `sslmode=verify-full` and specify the CA file using an absolute path. Enforce encrypted-only access and minimum protocol policy on the database server as well as the client. SQL client certificates are not part of this candidate. Do not switch legacy SQL clients or retire their access rules before an approved migration gate. The operational monitor and backup clients have separate connection requirements.

## Separate SQL and Web authority

Keep schema migration authority separate from the runtime ingestor, reader and monitor roles. Grant only the operations required by each documented contract. Do not grant the Web process direct database access: it uses PostgREST. The reference PostgREST contract has no anonymous role and exposes restricted reads. Validate actual grants and function execution privileges rather than relying on role names. Grafana should use its restricted SQL datasource, not the writer identity.

The Web backend holds an HS256 signing key and issues short-lived reader JWTs; it is a trusted issuer, not merely a token consumer. Keep that key server-side and separate from browser Basic credentials. Short token expiry does not protect against a stolen signing key. Validate authentication, audience, role, expiry, fixed upstream routes and rejected writes in the isolated acceptance environment. Never log tokens or credentials in an audit report.

## Protect runtime and secret material

Use dedicated runtime accounts and only the hardware devices, writable directories and network access required by each service. Review the selected native service and container definitions independently. The reference Web review found non-root execution, zero capabilities, NoNewPrivs, read-only configuration and kernel limits; verify these controls on the actual instance rather than assuming every container shares them. Avoid exposing the host container socket to application processes. Administrative Docker authority remains privileged even when the SQL monitoring role is restricted.

Store credentials outside versioned examples and public evidence. Restrict ownership and permissions to the intended service identity. Check backup selection and historical copies separately; excluding a current bind root does not remove older secret copies. Keep recovery material protected and accessible to authorized recovery operators. Redact configuration inventories before sharing, and never dump the full process environment as evidence.

## Rotate credentials under supervision

Prepare new trust and leaf credentials, confirm permissions and identity, and stage overlapping trust where the documented rotation procedure permits it. Validate new connections, reconcile observations and only then retire old trust. Existing sessions may survive a trust-file change; certificate and key replacement is not an atomic two-file operation. The isolated transport rotation lab demonstrated publisher reconnection and supervised ingestor restart, not uninterrupted physical acquisition.

The native Web rotation lab demonstrated controlled Basic and JWT transitions, mismatch handling and rollback. Restoring an old signing key can revalidate an unexpired old token; after suspected compromise recover forward with a fresh independent key rather than restoring compromised authority. OCI Web rotation, database password rotation and unattended recovery remain open. Record a maintenance authorization, rollback boundary and evidence before any live rotation.

## Verify security positively and negatively

- **Authorized MQTT identity and topic.** Expected outcome: Intended publication and subscription succeed.
- **Wrong trust, host identity or missing required client identity.** Expected outcome: TLS connection rejected.
- **Wrong password or unauthorized topic.** Expected outcome: Access denied.
- **Plaintext or downgrade attempt against strict endpoint.** Expected outcome: Rejected.
- **Duplicate session ID and unrelated broker access.** Expected outcome: Isolation verified; no claim of same-broker impersonation protection.
- **SQL wrong trust or hostname.** Expected outcome: Connection rejected.
- **Reader attempting a write; anonymous or invalid JWT.** Expected outcome: Access denied.
- **Missing secret or mismatched rotation state.** Expected outcome: Failure visible; no insecure fallback.

Record the revision, image identities, redacted policy, test scope, expected and actual outcomes. Do not run disruptive negative probes against production collectors. An accepted TLS connection is not proof of SQL persistence, measurement accuracy or physical safety. A compromised collector can still submit false observations under its own identity.

## Preserve migration and recovery boundaries

The G0 through G6 migration sequence in the Reference Manual is separately authorized. G0 was NO-GO at the stated evidence cutoff. Do not treat this documentation increment as a new G0 decision. A transport endpoint change creates a new spool identity; preserve both namespaces and reconcile uncertain records before forward movement or rollback. Never delete queues to force a successful transition. Keep unrelated legacy clients intact and do not retire shared infrastructure as part of the VatioLens cutover. The next chapter covers operational monitoring, backup and recovery.

# Operations, monitoring, backup and recovery

## Establish an operational baseline

Record the deployed revisions, image identities, source identities, storage locations and approved security profile. Record the expected sampling cadence and freshness policy for each source. Keep a dated inventory of services, dependencies, monitoring rules and recovery owners. Compare the running configuration with the approved revision before making changes.

Use the evidence cutoff in the Reference Manual when assessing the reference deployment. This chapter does not authorize a transport migration or declare a new G0 outcome. The operational procedures below are acceptance guidance; use the actual versioned site procedures for commands, credentials and paths.

## Monitor the complete observation path

- **Acquisition.** Check advancing source timestamps, decoding errors and physical communication. A running collector alone does not establish valid observations.
- **Edge persistence.** Check pending records, oldest pending age, durable storage errors, available capacity and delivery progress. Interpret trends for each source independently.
- **MQTT.** Check connectivity, session stability and acknowledgements. A broker acknowledgement does not establish a committed SQL row.
- **SQL ingestion.** Check recent commits, rejected records, duplicates and source-specific freshness. Reconcile suspect observations using their original identity rather than inserting replacement values.
- **Read services.** Check authenticated requests, coverage and freshness. A successful HTTP response does not imply a fresh or physically valid reading.
- **Host resources.** Observe disk allocation, memory, CPU, clock synchronization and service restarts. Investigate sustained changes against a measured baseline.

Use read-only checks first. If Grid is fresh but Inverter is stale, investigate the Inverter path rather than restarting the entire stack. If both are stale, inspect shared dependencies while preserving source evidence. Avoid disruptive probes during an approved observation period.

## Monitor durable queues and storage

Keep persistent collector state separate from disposable runtime files. Queue state belongs to the source and transport namespace. Do not copy an active queue as if it were a consistent backup or edit its records to force progress. A growing queue can indicate an unavailable broker or slower downstream delivery; it is not proof of data loss. Confirm eventual SQL reconciliation independently of transport acknowledgements.

Distinguish a process restart from a sudden power failure. The isolated replay tests demonstrate process-crash recovery within their tested scope, not media endurance or power-loss durability. Before maintenance, record outstanding and uncertain observations and preserve the original namespace. Do not discard records to make a monitoring indicator green.

Monitor SQL data, indexes, WAL, backup allocation and spool growth separately. Measure growth over representative operating periods. The reference policy preserves raw history by default. Day archives and rollups supplement history management; they do not replace logical backups. Production raw expiry and rollup scheduling are not authorized by the documented evidence. Do not enable them merely to recover disk space.

## Verify scheduled checks and backups

The reference server uses a one-minute SQL check cadence and an hourly backup tick. A new snapshot is due after 24 hours; the hourly tick validates the latest bundle. Corruption fails closed. These are reference settings rather than universal scheduling requirements. The 8 GiB minimum free-space floor is not a storage sizing guarantee.

Check the last successful execution, the age of the latest verified bundle and the next scheduled execution. Check alert delivery independently. A healthy timer does not demonstrate that an operator receives an alert or that a reboot recovers the service. There is no automatic backup pruning in the reference policy. Plan retention and capacity before deleting any verified copy.

The scheduled host services have administrative Docker authority. The SQL monitor uses a restricted database role, but this does not remove host-level privilege. Protect installed code and state and review effective access. Do not broaden database grants to resolve an operational check failure.

## Protect recovery material

Use transaction-consistent logical dumps with their manifests and checksums. A live filesystem copy of PostgreSQL data is not an equivalent logical backup. Record the compatible database and extension versions, schema and migration state. Protect the configuration and credential escrow separately, including the material needed to regain authorized access.

Keep an independently recoverable copy outside the source host. Restrict backup access and verify the restored files against their manifest. Avoid exposing configuration secrets in evidence reports. A successful copy operation does not prove that the copied database can be restored. Keep the legacy InfluxDB history on its own compatible recovery path where applicable.

## Rehearse restoration without production mutations

1. Select the intended backup and record its age, manifest and checksums. Reject incomplete or corrupt bundles.
2. Provision an isolated destination with compatible PostgreSQL and TimescaleDB support. Prevent accidental access to live networks and production volumes.
3. Follow the versioned extension and restore procedure. Reconcile roles, schema and migration state before granting access.
4. Verify row counts and fingerprints, source identities and restricted reader views. Verify that unauthorized writes remain denied in the appropriate acceptance environment.
5. Test the read-side services separately if they are part of the recovery objective. Confirm live acquisition and freshness only during an authorized site recovery.
6. Record elapsed time, excluded stages, unresolved gaps and the cleanup outcome. Preserve the verified source backup.

The 12 December NAS drill used a Duplicati-restored bundle. Remote-only restoration was operator-attested, not independently instrumented. The isolated clone checks passed, including row fingerprints and restricted reader views. HTTP and JWT validation were outside that drill. The measured restore time is not a certified recovery time objective; transfer, host provisioning and full service acceptance were not included. Snapshot age is not a measured recovery point objective.

{{diagram:recovery-sequence}}

## Plan maintenance, upgrades and rollback

Record the exact starting revision, effective configuration and approved target. Verify recovery material and the compatibility of the target with existing data before starting. Define success criteria and a rollback boundary. Use isolated qualification before live changes and obtain explicit maintenance authorization.

Preserve queues and database state. Treat schema changes and transport changes as separate acceptance boundaries. A rollback of a binary does not automatically reverse a schema migration. A changed broker address creates a new spool namespace. Reconcile old and new records before switching direction. Never delete a namespace to force a rollback.

After an approved change, compare service identity, freshness, queue trends, SQL observations and read-side coverage with the baseline. Record the observation period and outstanding issues. Stop at a failed gate rather than proceeding to unrelated changes.

## Record operational acceptance

Keep a dated record of the tested revision, scope, expected outcome, observed outcome and limitations. Distinguish implemented checks, laboratory evidence and actual site acceptance. Full-host disaster recovery, independent-media recovery and certified recovery objectives remain outside the documented reference acceptance. The next chapter covers troubleshooting and operational acceptance.

# Troubleshooting and operational acceptance

## Preserve evidence before intervention

Record the symptom, observation time, affected sources, deployed revision and last known good state. Capture relevant service logs and read-only health checks. Use a common time basis when comparing observations across hosts. Remove credentials, tokens and sensitive household data from reports shared outside the site.

Do not restart the whole stack as a first response. Change one component at a time after recording its state. Keep maintenance separate from an active acceptance or observation period. Escalate electrical faults to a qualified installer; VatioLens is not a safety controller.

## Locate the first failing boundary

- **No new Grid observations.** Check the meter communication and passive receiver status. Verify that timestamps advance and decoding succeeds. Do not introduce a second active bus master to diagnose a passive acquisition path.
- **No new Inverter observations.** Check the configured source identity, connectivity, request failures and observation age. Do not infer a physical zero from a failed request.
- **Both sources stale.** Check common network, broker, storage and clock dependencies. Compare source timestamps with delivery and database timestamps before attributing the problem to acquisition.
- **Growing edge queue.** Inspect pending count, oldest pending age, storage errors and acknowledgement progress. Preserve the queue and its namespace. Confirm downstream reconciliation before declaring recovery.
- **MQTT connection rejected.** Check the configured endpoint, identity, authorization and session conflicts. For a strict TLS profile, check trust, hostname and certificate validity. Never bypass identity verification to restore connectivity.
- **SQL ingestion stalled.** Check database reachability, available storage, schema compatibility and writer privileges. Inspect rejected records and duplicate identities. Do not grant administrative privileges to the writer as a workaround.
- **Web or Grafana unavailable.** Check the relevant read service, authentication and restricted data access. Compare with the stored observations before changing acquisition settings.
- **Dashboard gaps or stale readings.** Compare coverage, quality exclusions and source freshness. A successful request can still return incomplete history. Do not replace missing observations with zero or interpolate them as measured values.

## Handle storage and backup incidents

When capacity falls below the approved threshold, identify which storage area is growing. Distinguish database files, WAL, indexes, backups and edge queues. Preserve pending observations and verified recovery material. Expand capacity or use an approved retention procedure; do not delete raw history or queue records as an emergency shortcut.

If a backup verification fails, quarantine the suspect bundle and retain the last verified copy. Investigate the failure before relying on a replacement. Restore into an isolated compatible destination and verify the restored data before considering a live recovery. Do not overwrite the production database as a diagnostic step.

## Verify recovery and decide whether to escalate

Record the intervention and compare the resulting state against the operational baseline. Verify advancing observations, queue progress, SQL persistence and read-side coverage independently. A green process or HTTP status is insufficient. Reconcile outstanding observations using their original identities and record any unresolved gaps.

Stop if the recovery requires an unapproved schema change, transport migration, credential policy change or destructive storage action. Use the relevant versioned site procedure and obtain authorization. A successful local repair does not qualify a different deployment or establish a new migration gate result.

## Operational glossary

- **Freshness:** age of an observation relative to the configured policy.
- **Coverage:** available eligible intervals relative to the expected intervals.
- **Spool:** local queue holding observations pending delivery.
- **Reconciliation:** comparison of original observation identities across delivery and persistence boundaries.
- **Least privilege:** granting only the operations a component requires.
- **Recovery point objective:** acceptable data loss expressed as a time interval.
- **Recovery time objective:** target time to restore a defined service scope.
- **Acceptance gate:** explicit evidence-based decision to proceed or stop.

## Administrator acceptance checklist

- Record the chosen revision, deployment profile, configuration and source identities.
- Verify acquisition, transport, persistence and read-side access independently.
- Verify positive and negative authorization checks in the approved environment.
- Establish freshness, coverage, queue and storage monitoring with an alert owner.
- Verify backup integrity and rehearse isolated restoration for the intended recovery scope.
- Document maintenance authorization, rollback boundaries and unresolved limitations.
- Keep site-specific commands and credentials in controlled operational procedures.

## Where to go next

Use the Reference Manual for engineering decisions, experimental evidence and the evidence cutoff. Use the User Guide for energy interpretation and dashboard guidance. Use the Developer Guide for implementation contracts and extension work.

This completes the Administrator Guide content draft. Independent clean-host installation, full-host recovery, production transport migration acceptance and final editorial review remain separate qualification activities. Operate within the evidence available for the selected revision and site.

# Configuration appendix: standalone SQL server

Use complete configuration files from the selected Git revision. The source digest is recorded in the build manifest; changes to approved configuration content require review. The repository is the canonical machine-readable configuration.

## Standalone broker configuration

{{listing:standalone-mqtt}}

The listener uses MQTT on port 1883 without TLS. Anonymous access is disabled. The password file and ACL are separate runtime inputs; neither a generated password file nor a private key is included here. Persistence uses the broker data directory, which requires durable storage and appropriate permissions. The listener directive alone does not restrict host exposure: the Compose port bindings and network policy determine reachability. This is a laboratory baseline, not a distributed TLS deployment recipe. The following sections describe the standalone server procedure and its qualification limits.


## Choose the installation profile

The standalone SQL profile is a dedicated server, not a migration of an existing database or broker. It has no InfluxDB or Telegraf dependency. The minimal profile runs Mosquitto, TimescaleDB, the Go ingestor and PostgREST. The observability profile adds Grafana. Neither installs VatioLens Web or the reference TLS broker. Web is a separate deployment; remote publisher transport and TLS require a separately reviewed configuration.

Use a complete, writable Git checkout of the selected revision, a Linux host with Docker Engine and Compose v2 supporting `up --wait`, and Python 3.10 or later. Allow storage for images and persistent volumes. The supplied image digests are reference inputs, not evidence of compatibility with every host architecture. The ingestor build may need access to the image registry and Go module sources. A completely offline installation is not demonstrated by this procedure.

Use a dedicated workspace and an unused Compose project. Do not point bootstrap at an existing production stack. Check Docker access, available storage, and whether the intended loopback ports are available before creating the project.

## Complete standalone Compose configuration

{{listing:standalone-compose}}

The repository file is used directly by bootstrap. Use the complete checkout, not a manually reconstructed configuration. The build context points to the repository root and the optional dashboards reference neighboring deployment directories.

| Service or resource | Responsibility and boundary |
|---|---|
| Mosquitto | Authenticated MQTT; persistent broker volume |
| TimescaleDB | Dedicated SQL database; no published SQL port |
| Go ingestor | Joins MQTT and SQL networks; writer identity only |
| PostgREST | Restricted read API on SQL and frontend networks |
| Grafana | Optional observability profile; separate reader role |
| MQTT network | Broker and ingestor communication |
| SQL network | Internal database network |
| Frontend network | Local API and optional Grafana access |
| Named volumes | Broker data, SQL data and optional Grafana state |

Default host bindings are loopback only: MQTT 11883, API 13001 and Grafana 13000. Internal ports are not interchangeable with host ports. SQL connections use plaintext inside the private SQL network; MQTT is also plaintext. Do not publish these listeners on an untrusted network. Compose network separation is not a substitute for host access control.

## Bootstrap and initialization

From the root of the chosen checkout, using the example project name consistently:

```sh
cd deploy/standalone-sql
python3 bootstrap.py --project vatiolens-example --profile minimal
```

To add Grafana to that same project, run:

```sh
python3 bootstrap.py --project vatiolens-example --profile observability
```

For sudo-managed Docker, set `VATIOLENS_SUDO=1` for the bootstrap invocation. This is not a requirement to run the Python script as root. The default project, if omitted, is `vatiolens-sql`. Project names must satisfy the bootstrap naming rule; the demo prefix is reserved for the separate demo workflow.

The first invocation accepts `MQTT_PORT`, `API_PORT` and `GRAFANA_PORT` as environment overrides. Values are persisted in the generated `.env`; distinct nonzero ports are required. Zero requests an automatically assigned host port. Use the actual resolved port for subsequent client checks, not the default shown in an example. Changing these variables on later invocations is not a port migration procedure.

Bootstrap performs the following sequence:

1. Checks project ownership and workspace markers, prepares public bind assets, and creates distinct random secrets and MQTT hashes when appropriate.
2. Validates Compose configuration without printing expanded secrets and probes broker mount readability as UID 1883.
3. Starts TimescaleDB and Mosquitto, waits for database readiness and requires an authenticated MQTT handshake.
4. Applies SQL migrations 001, 002 and 003 in order and verifies schema versions `1,2,3`.
5. For observability, provisions the restricted Grafana role. Builds and starts the ingestor and PostgREST, then starts optional Grafana.

The private `.env` must be a regular file with mode 0600. The `.project` marker associates the workspace with its project; `.mqtt-auth/passwords` contains password hashes. Preserve matching credentials and state. Re-running bootstrap retains secrets and named volumes; it does not remove an existing Grafana service when selecting minimal. Do not use bootstrap as an undocumented credential rotation or schema upgrade procedure. Stop on ownership or missing-credential errors instead of recreating credentials over existing state.

The generated secret names are grouped below. Values are never included in the manual.

| Secret group | Names |
|---|---|
| Database | `TIMESCALE_ADMIN_PASSWORD`, `TIMESCALE_WRITER_PASSWORD` |
| API | `API_DB_PASSWORD`, `API_JWT_SECRET` |
| Grafana | `GRAFANA_PASSWORD`, `GRAFANA_DB_PASSWORD` |
| Publishers | `MQTT_GRID_PASSWORD`, `MQTT_INVERTER_PASSWORD` |
| Consumer | `MQTT_INGESTOR_PASSWORD` |

Docker administrators can inspect runtime secrets. Keep `.bootstrap-private.log`, expanded Compose configuration, tokens, database URLs and MQTT hashes out of shared reports and screenshots. Treat backups containing them as private.

## Broker authorization

{{listing:standalone-acl}}

The Grid identity writes only its telemetry and status topics for `grid-meter-01`. The Inverter identity writes only the corresponding topics for `inverter-01`. The ingestor subscribes to Grid and Inverter telemetry across source IDs and has no publish grant. Changing source identities requires coherent ACL and collector configuration; the supplied dashboard uses these reference source IDs. Do not reuse the ingestor credentials for collectors or infer a general multi-installation authorization policy from this example.

## SQL schema and ingestion

Bootstrap uses the following canonical migrations. They are executable sources, not manual SQL snippets to run independently against an existing database.

- `deploy/timescaledb/migrations/001.sql` creates the telemetry schema, writer and reader roles, Grid and Inverter hypertables and rejected-message storage. The writer has insert rights and limited identity/hash reads.
- `deploy/postgrest/migrations/002.sql` creates the restricted API roles, views and functions with the bootstrap-supplied authenticator password.
- `deploy/timescaledb/migrations/003.sql` adds the record-origin contract distinguishing MQTT records from imported InfluxDB snapshots.

The bootstrap injects required credentials locally; the schema version check is not a full database reconciliation. Do not run these migrations against a shared database without the external SQL procedure and its ownership checks. No automatic raw-data expiration or historical backfill is enabled by this standalone baseline.

{{listing:sql-ingestor-dockerfile}}

The Compose build overrides the Dockerfile's default Go image with a pinned digest. The build runs Go tests and vet with locked modules and creates a static ingestor in a scratch image. Runtime UID and GID are 65532; the standalone Compose service uses a read-only filesystem, drops capabilities and applies resource limits.

| Ingestor setting | Meaning |
|---|---|
| `VATIOLENS_DATABASE_URL` | Writer connection to the dedicated SQL database |
| `VATIOLENS_MQTT_URL` | Broker URL on the MQTT network |
| `VATIOLENS_MQTT_CLIENT_ID` | Stable, unique subscriber identity |
| `VATIOLENS_MQTT_USER` | Subscribe-only broker account |
| `VATIOLENS_MQTT_PASSWORD` | Private broker credential |

The subscriber acknowledges QoS 1 delivery after committed SQL, including the applicable rejection handling. This is not an end-to-end exactly-once or lossless guarantee. Keep the subscriber identity stable within a deployment and unique across consumers; verify delivery and freshness independently of container state.

## Verify the server

Run the following checks from the standalone SQL directory, using the same project and default Docker access mode as bootstrap. For sudo-managed Docker, prefix Docker commands with sudo.

```sh
docker compose --env-file .env -f compose.yaml -p vatiolens-example ps
docker compose --env-file .env -f compose.yaml -p vatiolens-example port mosquitto 1883
docker compose --env-file .env -f compose.yaml -p vatiolens-example port postgrest 3000
```

Verify the returned host bindings are loopback and match the intended ports. For the observability profile use the same project with `--profile observability` and check Grafana port 3000 as well. A running container is not proof of fresh telemetry. The bootstrap success marker is `SQL_STANDALONE_BOOTSTRAP=PASS` with the selected profile.

With the default API port, test a local authenticated read; the token is a short-lived credential. Do not enable shell tracing or share the output of token generation. Substitute the actual port if it differs.

```sh
TOKEN=$(python3 bootstrap.py --token)
curl -fsS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:13001/grid_latest
unset TOKEN
```

The API uses a ten-minute reader token. Check separately that anonymous access is rejected. An empty fresh database is expected before a compatible publisher sends measurements; it is not evidence of a zero-power observation. Verify source identity, timestamps and quality with known test telemetry only in a dedicated synthetic project. Do not inject synthetic data into a physical-source deployment.

For Grafana, use the local listener (default port 13000), the admin user and the protected generated password. Check the provisioned energy and grid dashboards. Grafana is optional; the independent Web service is covered in the presentation appendix.

## Persistence and acceptance boundaries

Preserve the broker, SQL and optional Grafana named volumes and their matching workspace credentials. Compose `stop` retains the containers and volumes; `down` without a volume-removal option retains named volumes. Never use `down --volumes` on an installation that holds data. A live filesystem copy of PostgreSQL data is not a consistent logical database backup. Establish and rehearse a separately qualified backup and restore plan before relying on the deployment.

The canonical standalone procedure is in `deploy/standalone-sql/README.md`. The smoke harness in the same directory is restricted to a fresh disposable project and checkout; its direct invocation leaves test containers running for inspection. It checks synthetic ingestion, duplicate handling, REST authorization, bootstrap repetition and persistence after test container recreation. The observability acceptance includes dashboard queries. Use the separate demo procedure only for synthetic-only installations. Do not run failure-injection tests on live infrastructure.

These instructions document the versioned server configuration and bootstrap contract. They do not establish clean-host installation, architecture portability, full-host recovery, physical source sign verification, distributed TLS deployment or sustained-load acceptance. Those remain separate qualification activities. The Edge, API/Web, external SQL and recovery appendices extend this server baseline without changing its qualification status.


## Independent SQL server with an existing broker

For a distributed installation that owns its database but reuses an existing MQTT broker, use the independent TimescaleDB profile, rather than the bundled broker or externally managed SQL profile. The canonical procedure is `deploy/timescaledb/README.md`; the service definition is `deploy/timescaledb/compose.yaml` and the initializer is `deploy/timescaledb/bootstrap.sh`.

Build the ingestor from the selected repository revision, stage the profile in a new persistent service directory and provision the broker network, URL, unique client identity and scoped read credentials before initialization. The database is on an internal network and has no published SQL port; only the ingestor joins the existing broker network. Use authenticated TLS MQTT where supported. The private SQL connection in this profile uses plaintext transport. Record the selected immutable image identities and verify the writer grants, migration state, subscriber and committed observations.

The bootstrap creates separate administrative and writer secrets in a private environment file. Preserve that file and the data directory together; missing credentials with existing data require recovery, not regeneration. Do not reuse container names, client IDs or data directories. Do not expose SQL to add a reader: provision the separate API or Grafana read path using its canonical instructions. The bounded reference deployment is not a clean-host qualification for every topology.

# Configuration appendix: Edge acquisition and deployment

## Select the collector and runtime

Grid and Inverter are separate processes. The Grid observer requires a physically receive-only adapter and a stable serial device path. Software read-only device mapping does not prove electrical receive-only operation. Inverter acquisition is cooperative, experimental and requires explicit candidate opt-in. Do not start a second collector for the same physical endpoint. Stop and verify the old process before changing runtime or hardware configuration.

| Profile | Status and boundary |
|---|---|
| Grid native ARM64 CRUX | Reference; Segment queue; physical loading, metrology and endurance open |
| Inverter rootless ARM64 OCI | Reference; File queue; candidate-only correlation; bounded field evidence |
| Generic systemd | Versioned native alternative; activation and boot checks separate |
| Generic Compose | Disposable AMD64 synthetic checks; physical device and host acceptance separate |
| Native CRUX Inverter | Alternative; never run alongside OCI Inverter |

See `docs/current-status.md`, `docs/validation.md` and `docs/inverter-resilience.md` for current qualification boundaries. Native ARM64 offline binary and OCI execution checks are not complete native server or hardware qualification.

## Build and prepare a native collector

From the repository root, use Go 1.24 or later as required by `go.mod` and the locked modules. Build the collector appropriate to the endpoint; these commands do not acquire hardware.

```sh
go test ./...
go vet ./...
CGO_ENABLED=0 go build -trimpath -o /tmp/vatiolens-grid ./cmd/vatiolens-grid
CGO_ENABLED=0 go build -trimpath -o /tmp/vatiolens-inverter ./cmd/vatiolens-inverter
```

The canonical generic instructions are in `deploy/edge/README.md`. Use a dedicated non-root service account. For Grid, inspect the stable serial symlink and its actual device group; grant only required access. For Inverter, identify the logger address and serial using the installation's verified information. Do not enable candidate acquisition merely to test service startup.

## Grid environment template

{{listing:edge-grid-env}}

Grid run flags override the corresponding environment defaults. Set a real serial path, reachable broker URL and stable source and client identity. Container deployments override the serial path inside the container. Never assume host loopback is reachable from a container.

## Inverter environment template

{{listing:edge-inverter-env}}

The empty logger fields are intentional. Set them for the verified endpoint and leave candidate opt-in disabled until the cooperative acquisition policy has been reviewed and accepted. Do not interpret candidate correlation as certified physical measurement.

| Shared setting | Interpretation |
|---|---|
| `VATIOLENS_MQTT_BROKER` | Reachable broker URL |
| `VATIOLENS_SOURCE_ID` | Source identity matching broker ACL and consumers |
| `VATIOLENS_MQTT_CLIENT_ID` | Stable, unique MQTT client identity |
| MQTT user and password | Both supplied or both empty; standalone requires authentication |
| MQTT TLS settings | Reviewed transport policy; dedicated TLS staging not authorized |
| Spool settings | Optional persistent queue; explained below |

Copy only the source-specific publisher credential from the protected server configuration. Never distribute database or JWT credentials to collectors. The default standalone ACL permits the example source identities only; review authorization and dashboards before changing them. Do not attach live env files or raw container inspection to reports.

## Native Linux service units

Install the applicable binary under `/usr/local/bin` with mode 0755 and its unit under `/etc/systemd/system`. Create the dedicated `vatiolens-edge` user/group using the host account tools. Install the matching environment template as `/etc/vatiolens/grid.env` or `/etc/vatiolens/inverter.env`, root-owned mode 0600, then edit privately. For Grid only, grant the service account the actual serial group. Do not grant unnecessary device write permission.

{{listing:edge-grid-unit}}

{{listing:edge-inverter-unit}}

After verifying the endpoint is safe and no previous collector is running, the administrator can activate the applicable unit. The following example is Grid; substitute `vatiolens-inverter` only for an explicitly accepted Inverter installation.

```sh
systemctl daemon-reload
systemctl enable --now vatiolens-grid
systemctl status vatiolens-grid
journalctl -u vatiolens-grid
```

Stop with `systemctl stop vatiolens-grid` and disable before switching runtimes. The units restrict capabilities and use bounded restarts and SIGTERM shutdown. Actual device access and boot behavior require field acceptance.

## Generic container deployment

Use distinct deployment directories or Compose project names. From `deploy/edge`, prepare only the relevant protected environment files. For Grid, copy `.env.example` to `.env` and set `SERIAL_DEVICE` and the actual numeric `SERIAL_GID`. For Inverter no serial mapping is required.

{{listing:edge-compose-grid}}

{{listing:edge-compose-inverter}}

For a new Grid deployment only, after reviewing the settings and stopping any old collector:

```sh
umask 077
cp grid.env.example grid.env
cp .env.example .env
# Edit both files privately before starting.
docker compose -p vatiolens-grid-example -f compose.grid.yaml up -d --build
docker compose -p vatiolens-grid-example -f compose.grid.yaml ps
```

For Inverter copy `inverter.env.example` to `inverter.env`, edit privately, explicitly accept the candidate policy when appropriate, and use `compose.inverter.yaml` with a different project name. Do not overwrite an existing deployment's env files. The scratch images run as UID/GID 65532, with a read-only root filesystem and bounded restart policy. Rootless serial mapping is runtime-specific; do not assume Docker device mappings work unchanged in Podman. The default standalone broker is loopback-only on the host; a remote edge needs a reviewed reachable endpoint or trusted tunnel. Do not expose MQTT publicly.

## Durable queue configuration

The default is volatile publication unless a spool directory is configured. Reference Grid uses Segment and reference Inverter uses File; enabling either elsewhere requires timing and storage acceptance. Use a separate absolute directory per collector and format. The defaults are 86,400 records, 134,217,728 logical bytes and 268,435,456 bytes of estimated free-space reserve. Override with `VATIOLENS_SPOOL_MAX_RECORDS`, `VATIOLENS_SPOOL_MAX_BYTES` and `VATIOLENS_SPOOL_RESERVE_BYTES`. Limits without a spool directory are rejected. Grid stdin publish, demo and replay do not implement this persistence feature.

{{listing:edge-grid-spool}}

{{listing:edge-inverter-spool}}

For systemd set `VATIOLENS_SPOOL_DIR` to the applicable private StateDirectory under `/var/lib`. For rootful Compose precreate a dedicated directory owned by 65532:65532 with mode 0700 and set the appropriate host path variable in `.env`. Use both base and spool overlay for every lifecycle operation, including stop. Example for a new Grid project after directory provisioning:

```sh
docker compose -p vatiolens-grid-example -f compose.grid.yaml \
  -f compose.grid.spool.yaml up -d --build
```

For rootless Podman inspect ownership in its UID namespace using `podman unshare`; do not blindly set host UID 65532. Segment is selected with `VATIOLENS_SPOOL_FORMAT=segment` in a new dedicated directory. Never reuse a directory across formats. File is the default format when a spool is enabled. Preserve pending payloads, identity and destination across rollback; never remove a backlog to make a deployment appear healthy. See `docs/edge-spool.md` for capacity, replay and acceptance details. A broker PUBACK is not proof of SQL commit.

## Native CRUX packages and services

Use `bash deploy/crux-ports/prepare.sh /absolute/new/directory` from a clean committed checkout to generate the three local port recipes and vendored archive. Review and build with pkgmk, generate footprints and sign according to the collection's workflow. Unsigned local snapshots are not public releases. See `deploy/crux/README.md` and `deploy/crux-inverter/README.md` for the canonical native instructions.

For the native CRUX services, use the matching configuration and service:

- Grid: `/etc/vatiolens/grid.conf`.
  Service: `vatiolens`.
- Inverter: `/etc/vatiolens/inverter.conf`.
  Service: `vatiolens-inverter`.

Copy the packaged `.dist` file only for a new installation. Protect the active configuration as root:root 0600. Set an existing non-root UID and appropriate GID. Grid needs the serial device group.

Precreate the corresponding regular log file, mode 0640, owned by that identity:

- Grid: `/var/log/vatiolens-native.log`.
- Inverter: `/var/log/vatiolens-inverter.log`.

Provision separate private spool directories as documented in the generic instructions. Preserve config on pkgadd upgrades. Test start/status/stop before enabling in SERVICES in `/etc/rc.conf`. SSD is not a crash supervisor; log rotation and reboot acceptance remain separate.

For exact native configuration keys, consult the following templates:

- Grid: `deploy/crux/vatiolens.conf`
- Inverter: `deploy/crux-inverter/vatiolens-inverter.conf`

These are root-owned shell configuration templates, not generic Edge environment files. Grid selects the device, serial group, broker and source identity; Inverter selects the logger address and serial, broker and source identity, and requires explicit candidate opt-in after coexistence assessment. Both expose optional paired MQTT credentials, TLS trust files and durable spool limits. Leave secrets out of Git and do not enable a spool without provisioning its private directory and capacity. Match the runtime user and group to the installed service.

## CRUX rootless OCI Inverter

The reference Inverter uses the rootless OCI integration. Install a verified local image separately and configure an existing non-root runtime user, immutable local image ID and rootless Podman prerequisites (subuid/subgid, overlay, crun, pasta and cgroupfs on CRUX). See `deploy/crux-inverter-oci/README.md`.

{{listing:crux-oci-conf}}

{{listing:crux-oci-env}}

For a new deployment copy the corresponding packaged templates to these destinations:

- `/etc/vatiolens/inverter-oci.conf` (root:root 0600).
- `/etc/vatiolens/inverter-oci.env` (root:runtime user's primary group 0640).

With a managed spool bind, set `SPOOL_HOST_DIR` to a private precreated directory. Leave `VATIOLENS_SPOOL_DIR` empty in the OCI env file. From the runtime user's Podman namespace, verify the actual directory with:

```sh
podman unshare stat -c '%u:%a' PATH
```

The expected result is `65532:700`. Change mapped ownership only when provisioning a new empty spool. The service checks mapping and mounts the directory without chowning existing data. The optional TLS directory is mounted read-only; transport migration is separate.

The service uses a bounded on-failure restart policy and no automatic image pull. Explicit restart recreates the container; preserve relevant logs first. Test manual lifecycle before enabling `vatiolens-inverter-oci` in SERVICES. Never run native and OCI Inverter together. A valid clock and network are prerequisites; boot order and actual reboot acceptance remain open.

## Verify acquisition and recovery boundaries

Check the intended service identity, device mapping or logger endpoint, protected spool ownership, bounded restart configuration and broker authorization. Inspect collector logs privately and verify source identity, timestamps, quality and fresh observations through the SQL read path. Check independent collector health rather than inferring it from a running service or retained status. Verify backlog and capacity without injecting failures into a physical installation.

Inverter initial-cycle absence and pre-session dial failures retry with capped cancellable exponential waits; missing fresh cycle during timing recovery imposes a 120-second cooldown before a new observation-only session. Unsafe or unclassified protocol conditions remain terminal; do not make restarts unlimited. The reference correction has bounded field evidence, not completed long-run acceptance. See `docs/inverter-resilience.md` and `docs/current-status.md`.

The generic synthetic edge gate, offline portability gate and native ARM64 execution gate demonstrate distinct properties; none certifies physical acquisition, metrology, full clean-host installation or endurance. Legacy source-specific Docker recipes (`deploy/docker/README.md`, `deploy/docker-inverter/README.md`) remain available but are not the generic reference instructions here. Dedicated TLS staging and general publication review remain pending.


# API and presentation deployment appendix

## Choose the API deployment

Standalone SQL already includes PostgREST; do not bootstrap a second API against that database. Its host port is loopback-only (default 13001). The independent API profile below instead joins an existing private SQL network and publishes no host port. Use that profile only with the separately managed SQL deployment. See `deploy/postgrest/README.md` for the canonical procedure.

{{listing:postgrest-compose}}

For a new independent deployment, stage the versioned API directory, including migrations, outside the checkout in a private directory. Supply the verified digest-pinned image as `POSTGREST_IMAGE` and the existing network as `SQL_NETWORK`. Set `API_DB_HOST` to the actual SQL container name (default svc-timescaledb). Use `VATIOLENS_SUDO=1` only if required by the local Docker policy. Run the bootstrap from the staged directory:

```sh
python3 bootstrap.py
docker compose ps
```

Bootstrap generates private credentials and applies migration 002; reruns preserve credentials. Review the migration and backup prerequisites before executing it against an existing database. Keep the generated environment and migration log private. Do not copy the signing secret to clients. The database URI uses private HTTP-independent SQL transport without TLS; network isolation is not encryption.

## Authorization and query contracts

The authenticator connects to the database; a valid HS256 token selects the restricted reader role. Tokens use audience `vatiolens-api`, role `vatiolens_api_reader` and numeric expiry at most one hour ahead. The pre-request function permits GET and HEAD only; no anonymous role is configured. The database separately denies writes. Issue short-lived tokens on trusted infrastructure and never print them in reports.

| GET endpoint | Meaning |
|---|---|
| `/grid_latest` | Latest Grid per source |
| `/inverter_latest` | Latest Inverter per source |
| `/grid_history` | Filtered Grid observations |
| `/inverter_history` | Filtered Inverter observations |
| `/rpc/grid_buckets` | Coverage-weighted means |
| `/rpc/inverter_buckets` | Sample means |
| `/rpc/inverter_daily` | Last observed daily counters |

History is capped at 1000 rows per response; filter by UTC observation time and paginate. Bucket RPCs use half-open time ranges of at most seven days and 1000 buckets, with intervals of 60, 300, 900 or 3600 seconds. Grid estimates are assigned by observation timestamp, not split across boundaries. Inverter daily uses Europe/Madrid dates, exclusive end and at most 31 days; the last counter is not necessarily a final daily total. See `docs/api.md` for the exact parameters and migration 002 for output columns.

## Web build and private access

Web is an independent opt-in service, not part of the standalone bootstrap. Build from the selected committed source with the Go toolchain appropriate to that revision. Example for Linux AMD64 from the repository root:

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
  go build -trimpath -o /tmp/vatiolens-web ./cmd/vatiolens-web
```

Use arm64 for the corresponding target. Stage the binary and the Dockerfile in a temporary build context without credentials. Build for the target platform and record the immutable local image identity.

{{listing:web-dockerfile}}

{{listing:web-compose}}

For a new installation stage Compose in a separate private deployment directory. Set `WEB_IMAGE` to the verified image, `WEB_API_NETWORK` to the existing isolated API network, and `WEB_API_URL` to the fixed PostgREST origin. Use the actual service alias: standalone SQL uses postgrest, whereas the independent example defaults to svc-postgrest. For trusted private HTTP only, explicitly enable `WEB_ALLOW_API_HTTP`; otherwise use HTTPS with a trusted CA. Never expose the API network publicly.

Set `WEB_SECRET_DIR` to a private directory containing regular files named jwt and password. The jwt file contains the existing raw signing secret (at least 32 bytes); password contains a separate high-entropy browser password (at least 16 bytes). Each file must be at most 4096 bytes, not accessible to other users and not group-writable. Grant read access to the actual mapped runtime identity; do not make secrets world-readable. Web is trusted signing infrastructure, not an untrusted browser client.

Set `WEB_GRID_SOURCE` and `WEB_INVERTER_SOURCE` to the actual distinct source IDs. Keep candidate directions off unless the sign profile has been explicitly accepted. Default freshness limits are 30 seconds for Grid and 120 seconds for Inverter; maximum pair skew is 45 seconds. The deadband defaults to 50 W. Do not widen these limits merely to hide stale observations.

After reviewing the environment and ensuring the loopback port and project are unused, start the new isolated project from its deployment directory:

```sh
docker compose -p vatiolens-web-example up -d
docker compose -p vatiolens-web-example ps
```

The default host port is 18080, bound to loopback. The access bridge is not an egress isolation boundary. Do not attach unrelated services or widen the host binding. Use a trusted local connection or an authenticated SSH tunnel; Basic authentication over untrusted HTTP is unsafe. Native HTTPS and upstream CA options are documented in `docs/web-ui.md`. The reference overlay is installation-specific; these generic instructions are not a command to recreate the running reference service.

## Grafana provisioning

The standalone observability profile adds Grafana, with the default host port 13000 bound to loopback. Its persistent volume holds Grafana state. Provisioning and dashboards are mounted read-only. The datasource uses the dedicated restricted login, not the ingestor or API authenticator. The password is supplied through the private bootstrap environment, not embedded in the YAML.

{{listing:grafana-datasource}}

{{listing:grafana-dashboard}}

The energy and Grid diagnostics dashboards are versioned in the following files:

- `deploy/grafana-sql/energy.json`
- `deploy/grafana-sql/grid.json`

The role definition is `deploy/grafana-sql/role.sql`; it grants selected telemetry columns, not raw payloads or rejection logs. Do not run that role creation script blindly against an existing installation. Grafana users with datasource access can query any permitted columns, not only the panels. The standalone datasource is default; the separate reference provisioning procedure originally added a non-default datasource to an existing Grafana. Do not confuse these profiles. Consult `deploy/grafana-sql/runtime.md` and the current cutover documentation for the historical reference integration. Routine checks must not reactivate Telegraf or replace existing dashboards.

For existing Grafana infrastructure, start with `deploy/grafana-sql/README.md` and the runtime instructions, rather than copying the standalone provisioning blindly. Check the datasource and dashboard UIDs, restricted reader grants and query results; preserve unrelated dashboards and do not change global home-dashboard preferences. `deploy/grafana-sql/cutover.md` documents the reference-specific retirement of the exclusive legacy Telegraf path, not a portable installer. Preserve rollback configuration and container identity, verify the historical import and fresh SQL observations, and never stop a mixed-use collector to reproduce the reference gate.

## Read-path verification

Check service status, private network membership, expected loopback bindings and effective SQL reader grants. From an authorized private client, use a securely supplied short-lived token for GET queries. Check both latest sources and their timestamps, then bounded history and daily counters. Do not log bearer headers or expanded environment variables. Production verification is read-only; negative write probes with payloads belong exclusively to an isolated restored database.

Open Web through the trusted local connection and authenticate. Verify Overview, History and Diagnostics independently; stale or failed sources must not become zero readings. Live cache is five seconds; history and daily cache is 60 seconds. Browser requests do not receive upstream bearer tokens. Check Grafana datasource health and both dashboard source freshness without assuming panel success proves physical accuracy.

Record the deployed revision, image identities, source IDs, query results and limitations without credentials. Existing bounded API, Web and Grafana evidence does not establish a clean-host installation, public exposure hardening, unlimited throughput or physical metrology. Consult `docs/web-qualification.md` and `docs/current-status.md`. Public exposure, live rotation and comprehensive transport security remain separate acceptance activities.


## Synthetic demonstrations and acceptance probes

The synthetic demonstration has three canonical sources:

- Procedure: `deploy/standalone-sql/demo.md`
- Driver: `deploy/standalone-sql/demo_sql.py`
- Asset generator: `deploy/standalone-sql/demo_assets.py`

The driver and asset generator use a dedicated synthetic project, source identities and derived dashboards. Use a fresh separate checkout and private credentials; never use the physical installation workspace or manually repurpose its generated assets. Synthetic observations are not physical measurements.

The standalone `deploy/standalone-sql/smoke.py` includes destructive and recreation checks and belongs only in a freshly allocated disposable project. `deploy/postgrest/test_api.py` requires an explicit isolated or production mode, verifies target identities and exercises API authentication and reads. Review the selected mode and its assertions before execution; do not transpose isolated write or outage probes onto production. These tools provide bounded acceptance evidence, not routine installation steps.

# External infrastructure and transport security appendix

## External broker and database

The external SQL profile deploys only the ingestor. It does not create or remove the external broker, database, networks, API or Grafana. Use a dedicated compatible TimescaleDB database and a restricted writer. Review the canonical migrations before applying them; never bootstrap a shared database indiscriminately. Provision separate existing MQTT and SQL networks. The ingestor publishes no host ports.

{{listing:external-sql-compose}}

Build the image from the selected committed checkout. Stage the external SQL directory in a private deployment directory; copy its versioned environment example to a new `.env` with mode 0600. Set actual network names, a unique MQTT client ID, scoped broker credentials and the writer URL. Percent-encode credentials in the SQL URL. Select a verified image; do not rely on an unverified mutable tag. Shell variables can override the environment file, so review conflicting settings without printing credentials.

For a new isolated installation only, from the staged directory:

```sh
docker compose --env-file .env -p vatiolens-external config --quiet
docker compose --env-file .env -p vatiolens-external up -d
docker compose --env-file .env -p vatiolens-external ps
```

Stop any old ingestor for the same source before switching. Check the subscription marker `MQTT_SUBSCRIBED qos=1`, then reconcile known observations in SQL and the independently managed read API. A subscription alone is not delivery evidence. Inspect logs privately. The matching Compose down operation removes the ingestor, not the external networks or their services. See `deploy/external-sql/README.md` for the canonical workflow.

## TLS client configuration

The compatibility profile permits plaintext private transport. Network isolation does not encrypt traffic. The strict MQTT clients require TLS 1.2 or newer, an explicit trusted PEM CA, an explicit port and hostname or IP SAN verification. There is no insecure verification override or plaintext fallback. The broker must independently enforce authentication and scoped ACLs. Optional client certificate and key paths must be supplied together.

For Grid and Inverter use the broker variable `VATIOLENS_MQTT_BROKER`. The ingestor uses `VATIOLENS_MQTT_URL`. Example client settings (fictional endpoint):

```text
VATIOLENS_MQTT_BROKER=ssl://broker.example:8883
VATIOLENS_MQTT_REQUIRE_TLS=yes
VATIOLENS_MQTT_CA_FILE=/run/vatiolens-tls/mqtt-ca.pem
VATIOLENS_MQTT_CERT_FILE=
VATIOLENS_MQTT_KEY_FILE=
```

For generic Edge OCI deployments combine the base Compose file, the appropriate TLS overlay and the optional spool overlay. The TLS overlays force strict MQTT and mount a dedicated existing host directory read-only. Set `GRID_TLS_PATH` or `INVERTER_TLS_PATH` as appropriate. Do not use the historical Docker compatibility profiles as TLS targets.

{{listing:grid-tls}}

{{listing:inverter-tls}}

For native services use readable absolute paths outside protected homes. For CRUX rootless OCI set `TLS_HOST_DIR` in the protected configuration. The actual mapped runtime identity must be able to traverse and read the client directory. Do not make private keys world-readable, mount issuing CA private keys or mount server keys in clients.

## Strict external SQL overlay

{{listing:external-sql-tls}}

Set `INGESTOR_TLS_PATH` to an existing dedicated client directory. Configure the SSL broker URL and MQTT CA paths inside the mounted directory. Set the writer URL to a single explicit host and port with `sslmode=verify-full` and an absolute CA path. Strict mode rejects duplicate or unknown options and external transport overrides. The PostgreSQL driver performs verification. Server-side encrypted-only policy and TLS minimum version must be configured and validated separately. Strict SQL client-certificate configuration is not provided by this block.

Example URL components, not live credentials:

```text
postgresql://writer:REPLACE_ME@db.example:5432/vatiolens?sslmode=verify-full&sslrootcert=%2Frun%2Fvatiolens-tls%2Fsql-ca.pem&connect_timeout=5
```

Use the base and TLS overlay together when validating the new isolated project:

```sh
docker compose --env-file .env -p vatiolens-external \
  -f compose.yaml -f compose.tls.yaml config --quiet
```

Use the identical file selection when starting or stopping that project. Neither overlay configures server certificates, listeners or ACLs. Grafana, PostgREST and operational SQL clients are not migrated by this candidate. See `docs/transport-tls.md` for strict policy and compatibility limits.

## Identity and trust boundaries

| Identity | Scope |
|---|---|
| Grid publisher | Own source topics only |
| Inverter publisher | Own source topics only |
| Ingestor MQTT user | Required subscriptions only |
| SQL writer | Ingestion grants only |
| API authenticator | Restricted reader role selection |
| Grafana login | Selected telemetry columns |
| Web backend | Trusted HS256 signing authority |
| Browser user | Separate Basic credential |

Use distinct identities and unique client IDs. Topic ACLs do not prevent all shared-listener session displacement. The reference broker must remain separate from the dedicated TLS candidate until the migration gates pass. Keep secrets, private logs, certificate keys and dumps outside published source and reports. Docker administrators can inspect environment secrets. Restrict host and network administration as well as file permissions.

The Web backend shares signing authority; it is not a token-only least-privilege client. Keep SQL and API off public host ports. The reference Web profile binds to loopback; use an authenticated SSH tunnel or trusted local connection. Basic authentication over untrusted HTTP is unsafe. Native HTTPS and upstream CA options are documented in `docs/web-ui.md`. A reverse proxy is a separate deployment design, not an accepted reference configuration: terminate TLS with a verified certificate, restrict upstream reachability, protect authorization headers and prevent direct bypass. Validate access control, forwarded headers, caching, logging and failure handling before exposure. No public exposure is authorized by this appendix.

## Rotation, handover and acceptance

For CA rotation install overlapping old and new trust first. Rotate the server identity, reconnect clients under observation, then remove the retired trust only after confirming migration. Preserve a rollback bundle. Replace individual PEM files atomically within the mounted directory; certificate and key together require a versioned directory and supervised restart. The ingestor reads MQTT settings at process start; publishers read trust on connection. Existing sessions are not forcibly disconnected. Verify database driver rotation separately.

A broker URL change changes the edge spool namespace. Do not edit the namespace marker, reuse it for another broker or delete pending records. Drain and reconcile the old queue, stop the old writer, preserve its spool and rollback state, and create a fresh qualified namespace. Measure any acquisition gap. The isolated dual-broker handover is a specific reviewed exception, not authorization for competing subscribers on the same broker. See `docs/transport-migration.md`.

For Web credential compromise use a fresh JWT key; restoring an old key can revalidate still-unexpired tokens. Keep encrypted off-host recovery separate from live restoration acceptance. Never include secret values in reports.

Before accepting an isolated deployment, verify hostname and CA rejection, encrypted connections, runtime file permissions, scoped topic grants, SQL writer and reader grants, loopback bindings and source freshness. Negative probes belong to isolated infrastructure. Record revision, image identities and results without secrets. Isolated real service TLS integration, rotation and dual-broker handover have passed within limits; reference TLS cutover, actual candidate broker authentication, certificate-to-user policy, remaining credential rotation, public proxy hardening and independent recovery remain open. See `docs/security.md` and `docs/current-status.md`. This appendix does not authorize changes to the running reference installation.

# Operations and recovery appendix

## Monitor the complete delivery path

Establish an operational baseline for each source and record the selected revision, runtime identities, image IDs, schema and UTC observation window. Check collector status, queue state, MQTT subscription, committed SQL rows and the authenticated read path independently. Running containers and successful broker acknowledgements do not establish end-to-end freshness.

| Check | Reference interpretation |
|---|---|
| Grid freshness | At most 30 seconds |
| Inverter freshness | At most 120 seconds |
| Future timestamps | Reject clocks more than 5 seconds ahead |
| Continuity | Recent internal gaps are warnings, not loss counts |
| Disk headroom | Check actual data and backup filesystems |
| Read path | Verify authenticated API and Web separately |

Use the canonical monitor documentation in `deploy/timescaledb/lifecycle/monitoring.md`. The original monitor uses administrative Docker access. The restricted Apache profile uses a dedicated SQL identity for the check only, with schema versions 1 to 3. It reads source identities and timestamps but not payloads, energy values or rejected messages. Its read-only default is supplemented by grants and negative authorization tests. Backup creation remains administrative. Docker authority is root-equivalent; this is not a host sandbox.

{{listing:monitor-role}}

This SQL file is a transaction body used by the identity installer, not a standalone command to run manually. The password placeholder is supplied privately by that installer. Optional OSS aggregate grants are maintained separately. See the canonical monitor security instructions before creating the role.

The restricted role procedure is `deploy/timescaledb/lifecycle/monitor-security.md`. Use `deploy/timescaledb/lifecycle/monitor_identity.py` for explicit provisioning and authenticated container-local SQL checks; it expects an owned, regular private password file with mode 0600. The optional column grants are defined in:

`deploy/timescaledb/lifecycle/monitor_oss_grants.sql`

These grants are shared by identity provisioning and later OSS initialization. They are not a general reader role. Community job visibility is outside this restricted profile. Review actual grants and credential custody before enabling unattended checks.

## Scheduled checks and backup ticks

The supervised Ubuntu reference integration uses separate root-managed systemd services and timers. Code is installed under a root-owned state directory, not executed from an editable checkout. The installer is first-time only and refuses an existing state directory, role or unit. Consult `deploy/timescaledb/lifecycle/operations.md` for the full activation procedure; do not repeat installation on an existing host.

Inspect an existing installation without starting or stopping anything:

```sh
systemctl list-timers 'vatiolens-ops-*' --all
systemctl status vatiolens-ops-check.service
systemctl status vatiolens-ops-backup.service
sudo journalctl -u vatiolens-ops-check.service -n 50
sudo journalctl -u vatiolens-ops-backup.service -n 50
```

The check timer runs one minute after activation and after each completed check. The backup timer starts after five minutes and ticks hourly after completion. A verified recent bundle skips creation until its age reaches 24 hours. A corrupt newest bundle fails closed. The reference check requires a successful backup tick within two hours and a recent published bundle. The reference minimum free-space floor is 8 GiB; measure actual snapshot size and growth separately. Timer cadence is not a guaranteed recovery point.

The root-private state directory is `/var/lib/vatiolens-ops`. Completed bundles reside in its `backups` subdirectory. Protect diagnostic logs and rotate them separately. Verify that independent backup software actually includes this directory through a reviewed read-only export. Do not copy the live database volume as a substitute for a logical backup.

Optional Uptime Kuma push reports generic UP or DOWN, not telemetry. Configure a private token through the documented hidden prompt; do not put it in commands or reports. Use verified HTTPS by default. Allow missed heartbeats to alert independently. Real notification delivery tests require coordination and restoration of the normal check timer. A heartbeat is not a restore drill.

## Create and verify recovery material

Two logical backup paths are provided. The simple dedicated SQL Compose helper creates a custom-format dump and checks its table of contents before publication.

{{listing:sql-backup-helper}}

Run that helper only from the intended dedicated deployment with its protected environment, project and Docker identity. The lifecycle backup adds a consistent exported snapshot, exact row fingerprints and a manifest. Use an existing private output directory owned by the authorized operator. Example for the dedicated database, adapting the container name and path:

```sh
python3 deploy/timescaledb/lifecycle/backup.py \
  --container svc-timescaledb --output /PRIVATE/backups
```

Use `--sudo` only with an existing authorized noninteractive Docker access method. Never grant blanket passwordless sudo. Schedule snapshots off peak; long snapshots can retain WAL and old row versions. Copy only completed bundles to independent encrypted storage. Verify a copied bundle without Docker:

```sh
python3 deploy/timescaledb/lifecycle/backup.py \
  --verify-bundle /PRIVATE/copied-bundle
```

A manifest is not a signature. Keep protected recovery material separate from public documentation and validate the copied data on the independent destination.

| Recovery item | Required treatment |
|---|---|
| SQL dump and manifest | Verify and retain independent copies |
| Database roles | Preserve definitions and memberships separately |
| Compose and image IDs | Record exact deployment revision |
| MQTT and SQL credentials | Encrypted private escrow |
| Web and API signing material | Encrypted escrow and rotation plan |
| TLS keys and trust | Separate protected recovery material |
| Edge queues | Preserve namespace and pending state |
| Legacy storage | Separate compatible backup plan |

A logical dump includes object ownership and ACLs but not cluster role passwords. Do not export secrets or raw telemetry in public evidence.

## Isolated restoration rehearsal

Prepare a new networkless database using compatible PostgreSQL and TimescaleDB versions and the selected image identity. Verify bundle integrity before use. Create required roles as NOLOGIN placeholders for an isolated rehearsal; reconstruct production login policy separately. Create the extension before restoring. The canonical order is:

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;
SELECT timescaledb_pre_restore();
```

Run the custom-format restore with a single process and `--exit-on-error` against the new isolated database only. After successful restoration invoke:

```sql
SELECT timescaledb_post_restore();
```

Compare migration state, row counts, full fingerprints and restricted reader access. Review role ownership, grants and actual login credentials before connecting any restored system to a network. If restoration fails, retain private evidence and investigate; do not expose the partial database. See `deploy/timescaledb/lifecycle/recovery.md` for the exact workflow and edition limits.

A bounded NAS logical restore and separate encrypted secret recovery passed within their documented scope. Neither proves full host recovery, live cutover, independent-media recovery nor certified RPO/RTO. Measure achieved recovery point and elapsed recovery time during each rehearsal and document the outstanding dependencies.

## Queue recovery and retention

Stop only the intended collector before inspecting its durable queue. Obtain a fresh terminal summary, reconcile pending and uncertain records and compare committed SQL observations. A broker PUBACK is not proof of SQL commit. Preserve original message identities, payload hashes, queue namespace and old runtime state. Never edit an active queue, change its namespace marker or discard pending data to make a health check pass. Do not run competing collectors during rollback. Record acquisition gaps and distinguish replay from new samples.

Apache-only SQL is the reference edition. Raw observations are retained by default. The optional Community policies and Apache rollups have separate qualification boundaries. Apache refreshes a completed Madrid calendar day transactionally; subdaily buckets are UTC. A sealed day fails closed on refresh, but ordinary insertion does not reject late observations. Archives export full rows for a single source table and day; two exports are not an atomic two-table snapshot. Archive verification does not authorize deletion.

Consult `deploy/timescaledb/lifecycle/retention.md` before planning any lifecycle change. Do not apply Community policies to Apache or refresh aggregates across expired raw history. No automatic raw expiry, backup pruning or production rollup scheduling is authorized by this appendix. Keep full resolution while capacity permits. Any expiry requires an independently verified archive, late-write reconciliation, recoverability and explicit operator approval.

## Historical import and lifecycle reference

For a reference migration from InfluxDB 2, follow `deploy/timescaledb/history.md`. Export retained physical sources with a fixed cutoff and a hashed manifest, reconcile overlaps and catch up late arrivals before cutover. This is not a cross-engine transactional snapshot. Imported rows have distinct provenance and an explicitly tagged field snapshot, not original MQTT bytes. Keep synthetic and unrelated sources outside the reference import. Never replace live SQL with an older dump to roll back a dashboard change.

Start lifecycle planning with `deploy/timescaledb/lifecycle/README.md` and the current retention and recovery instructions. The Community lifecycle candidate requires explicit edition and license acceptance; its sizing and policy experiments are not an enabled Apache-only retention policy. The later Apache rollup implementation has separate qualification boundaries. Measure actual storage, verify the selected edition and keep raw expiry disabled unless a separate accepted retention and recovery procedure authorizes it.

## Incident isolation and maintenance

| Symptom | First boundary to investigate |
|---|---|
| Both sources stale | Broker, subscriber and database health |
| Grid only stale | Native service and passive serial path |
| Inverter only stale | OCI exit reason and bounded retry state |
| MQTT fresh, SQL stale | Ingestor and database transaction path |
| SQL fresh, API stale | Role, token, query range and API logs |
| API fresh, Web stale | Backend connectivity and freshness logic |
| Backup failure | Capacity, permissions and newest bundle |

Preserve evidence before intervention. Do not inject traffic into the passive bus or repeatedly restart a failing collector. For maintenance, record before and after identities and common-window observations. Preserve previous image, configuration and private recovery material. Stop only the newly added Compose project when rolling back an addition. Do not remove persistent volumes. Additive SQL migrations require their own rollback plan. Keep legacy history isolated; do not restart legacy ingestion merely to test SQL health.

Accept a change only after verifying fresh observations, queue reconciliation, SQL persistence and the authenticated read path. Document actual backup and restore checks, notification delivery and reboot behavior independently. The reference scheduled monitoring and logical recovery checks passed within limits; full host disaster recovery, general reboot acceptance, production expiry and complete alert delivery remain separate gates. See `docs/operations.md` and `docs/current-status.md` for the current boundaries.

# Deployment topology selection

Use the Reference Manual topology diagrams together with the configuration appendices above. Select a layout before provisioning identities or storage. The following is a planning checklist, not evidence that every combination has been installed.

| Layout | Start with | Additional acceptance |
|---|---|---|
| Single host | Standalone SQL, Edge, Web | Device access, shared failure domain, full install |
| Distributed Edge | Edge and standalone or external SQL | Network, clock, spool and transport recovery |
| Existing services | External SQL and security | Grants, ACL, TLS, migrations and ownership |
| Isolated site | Local server and Edge | Offline artifacts, time, power and restore |
| Industrial / PV | Per-source design | Compatibility, scale, semantics and isolation |

## Design and verification sequence

1. Record each measurement point, protocol and qualified acquisition mode. Do not connect a second active collector to an existing endpoint without an accepted coexistence procedure.
2. Assign separate source identities, MQTT credentials and queue directories. Choose queue capacity from measured rates and the intended outage window; verify the available disk reserve.
3. Choose the broker and SQL ownership model. Provision restricted writer and reader roles, apply the documented migrations, and establish the transport trust boundary. Do not expose private listeners as a shortcut.
4. Configure PostgREST and Web independently where required; add Grafana only if needed. Verify authenticated reads and reject unauthorized access. Do not equate an HTTP response with fresh telemetry.
5. Verify the complete observation path, including stale data, reconnect, replay, SQL reconciliation and read-side quality. Record the deployed versions and test results.
6. Rehearse recovery in isolation before accepting the installation. Keep backups outside the failure domain, preserve credentials securely and measure recovery time rather than promising a fixed RPO or RTO.

For remote sites, also test the absence of upstream connectivity with local name resolution, clock, images and certificates already provisioned. For industrial or PV designs, measure load and storage at the intended source count, validate aggregation semantics independently and retain a separate safety/control system. The existing qualification ledger does not establish these scenarios as production-ready.

# Optional grid energy analysis

The optional extension is installed independently of the core migration ledger. Follow the versioned energy-cache deployment guide. Grafana requires only schema USAGE and SELECT on the clean and live views. The host timer runs every five minutes and uses a two-minute live cutoff lag. Monitor snapshot freshness, pending days, service results, acquisition coverage and resource use. To pause, disable the timer, remove the enabled marker and stop the refresh service; invalidation remains active. Coordinate retention and cache rebuilds. Preserve raw telemetry and verify backups. The supplied worker uses privileged Docker access and requires an explicitly reviewed host configuration.
