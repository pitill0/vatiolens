# Contract-driven development

Collectors publish typed observations; the SQL adapter validates their schema, source and provenance. The following tables are generated from the Go contract with descriptions reconciled against the maintained telemetry documentation. They list typed source fields, not every envelope property.

# Grid fields

{{telemetry:grid}}

# Inverter fields

{{telemetry:inverter}}

# Read-only API surface

The following endpoints are extracted from the SQL API migration and checked against the maintained API table. Authentication and parameter constraints are documented separately in the source API specification. See [Contract-driven development](#contract-driven-development).

{{api}}

# Source architecture and development foundations

## Start with the source revision

VatioLens separates physical acquisition, durable publication, SQL ingestion and read-side presentation. Begin by selecting a revision and reading its README, roadmap, architecture decisions and documented contracts. The Reference Manual explains the evidence behind the design. The Administrator Guide explains deployment responsibilities. Neither replaces the implementation at the selected revision.

Use a clean development checkout and record the commit before changing source. Inspect tracked module manifests for language versions and dependencies. Keep local configuration, credentials and field recordings outside the tracked source. Do not copy production settings into development fixtures.

## Navigate the tracked source

The following inventory is derived from the tracked source at the editorial baseline. Paths are shown with spaces around directory separators for readability. It lists Go module manifests and Go files declaring executable entry points. It is not a list of supported public APIs or deployment commands.

### Go module manifests

- go.mod

### Go executable entry points

- cmd / vatiolens-grid / main.go
- cmd / vatiolens-ingestor / main.go
- cmd / vatiolens-inverter / main.go
- cmd / vatiolens-web / main.go

Follow imports from an entry point to locate implementation packages. Inspect the tests alongside the code, then consult the relevant data or configuration contract. A package name alone does not establish a stable extension interface. The inventory is a revision-specific navigation aid; regenerate or review it when the source layout changes.

## Understand the responsibility boundaries

- **Grid acquisition:** observe and decode an existing meter conversation without introducing a second active bus master.
- **Inverter acquisition:** use bounded cooperative requests and preserve coexistence with existing clients.
- **Publication and spooling:** retain observation identity during buffering and retry. Keep network and storage work out of the physical acquisition callback.
- **SQL ingestion:** validate incoming observations, reconcile duplicates and persist through the appropriate transaction boundary.
- **Read services:** expose restricted queries and distinguish availability, freshness and quality from physical interpretation.
- **Presentation:** consume the documented read contracts. Do not manufacture observations, fill gaps with measured zeroes or infer verified physical direction from signed numbers alone.

The shared Go transport policy and the SQL ingestor are implementation responsibilities documented in the Reference Manual. The Web layer uses authenticated PostgREST reads in the reference deployment. Grafana uses a restricted SQL datasource. These boundaries are useful for locating a change; they do not imply that every boundary has a public plug-in interface.

{{diagram:observation-lifecycle}}

## Prepare a bounded development environment

Select the Go toolchain declared by the relevant module and the dependencies recorded at the selected revision. Inspect the versioned build and CI definitions for supported targets before choosing native or container execution. Record tool versions, architecture and image identities when reproducing an experiment. A successful cross-build is not physical-device acceptance.

Start with offline tests and synthetic fixtures. For a transport or persistence change, use isolated broker and database instances with separate credentials, topics and storage. Do not connect test processes to the production broker, database, meter or inverter. Hardware testing requires an approved device-specific procedure and separate evidence.

## Work from contracts and evidence

Before modifying a component, identify its input and output contracts, ownership of observation identity and timestamp, failure behavior and relevant tests. Preserve compatibility unless an explicitly reviewed contract change requires otherwise. Do not silently change the meaning of a field, unit or sign convention. Keep raw observations distinct from derived views.

Document the hypothesis, baseline, test inputs, expected outcome and observed result. Distinguish a source-level test, laboratory result and field observation. Record limitations and failed cases as well as successes. A green build does not qualify a production deployment.

## Documentation as part of development

The repository includes a documentation checker, manual builder and builder tests under the tools directory. The manuals directory holds the toolchain verification script. Use the versioned manual build procedure and its locked image when changing documentation. Keep external protocol references in the reference register and distinguish upstream claims from measured evidence.

These development foundations lead into the acquisition and extension workflow in the next chapter.

# Acquisition, adapters and extensibility

## Choose the acquisition model first

A new device integration starts with its physical communication model, not its manufacturer name. The reference Grid receiver observes an existing meter conversation. The Inverter client instead issues bounded cooperative requests. These two paths have different interference risks and require separate evidence. Do not treat the second as a passive listener or assume that a working decoder authorizes active communication.

The reference deployment observes the Grid at a nominal one-second cadence and the Inverter at a nominal thirty-second cadence. These are reference settings, not requirements for every adapter. Measure device behavior and document the expected cadence and timeout behavior before changing them.

## Extend passive Grid acquisition

Start by identifying the existing Grid entry point from the source inventory and following its imports to the receive and decode logic. Establish the device profile and expected frame structure from applicable protocol documentation and authorized captures. Keep the receiver passive. Do not add a competing bus master or transmit diagnostic requests from the receiver.

Test decoding with offline inputs before attaching hardware. Include complete exchanges, truncated frames, unrelated traffic and invalid integrity checks where applicable. A rejected frame must not become a valid observation with guessed values. Preserve the distinction between an unavailable field and a measured zero.

Physical acceptance requires more than a successful parser test. Verify receiver loading, coexistence with the original equipment and measurement interpretation with an independent witness. An unchanged software configuration does not establish electrical compatibility with another installation.

## Extend cooperative Inverter acquisition

Follow the Inverter entry point to its device-specific request, response and observation construction logic. Preserve bounded request behavior and coexistence with existing clients. Define the allowed operations, response matching, failure handling and retry limits for each device profile before field testing. VatioLens is a monitoring platform, not a physical control interface.

Exercise unexpected responses, timeouts, partial exchanges and recovery using isolated fixtures. A plausible frame that cannot be correlated with the expected exchange is not sufficient evidence for a valid measurement. Do not weaken response validation merely to avoid collector exits. Record acquisition gaps and distinguish process restarts from uninterrupted measurement.

The Reference Manual records strict initial-pattern failures in the original Inverter process and a subsequent bounded recovery correction. The observed failure reason is known; the physical origin of those rejected frames was not established. Treat that case as a reminder to distinguish decoding evidence from physical explanations.

## Preserve observation semantics

Keep acquisition timestamps, source identity, schema, quality and provenance consistent with the relevant contract. Inverter correlation and acquisition mode also carry meaning. Review field units, scaling, sign and missing-value handling against the device documentation and existing tests. Do not silently reinterpret established fields to fit a new device.

A signed value alone does not establish verified import or export. Independent physical evidence is required before promoting a direction mapping. Transport success does not establish measurement accuracy. Preserve raw observations separately from derived calculations and presentation labels.

## Keep acquisition independent from delivery

The shared publication path separates the physical observation callback from storage and network work. Pass bounded observation copies through the existing handoff. Preserve identity across retries rather than constructing a new observation each time delivery is attempted. A memory handoff is not a durable commit; a broker acknowledgement is not an SQL commit.

Review queue limits, failure reporting and recovery semantics before integrating another source. Never introduce an unbounded queue or block the physical acquisition callback on remote delivery. Do not promise recovery of measurements that were never acquired. Use the existing transport and persistence contracts rather than inventing a parallel publication path for each vendor.

## A contribution workflow for new device profiles

1. Identify the protocol, device revision, acquisition model and permitted operations. Record the evidence and its limitations.
2. Locate the applicable implementation and tests using the tracked source inventory. Decide whether the change belongs in an existing decoder or requires a new acquisition implementation.
3. Prepare sanitized captures or synthetic fixtures. Document expected values, units, invalid input behavior and provenance. Keep private recordings outside the public repository.
4. Exercise decoding and transport separately in an isolated environment. Verify identity preservation and failure handling before connecting physical equipment.
5. Perform an approved, bounded device-specific field test. Compare observations with an independent witness and record interference, gaps and unresolved semantics.
6. Update contracts, documentation and tests in the same reviewed change. Report the exact device and software revision tested, rather than claiming support for an entire manufacturer.

## Extension boundaries and acceptance

The current source inventory identifies executable entry points, not a stable plug-in API. Follow implementation dependencies and tests before selecting a seam for a new adapter. Where no appropriate interface exists, propose a reviewed source change with compatibility and migration implications. This guide does not prescribe an unimplemented adapter registry or dynamic loading mechanism.

A decoder fixture establishes behavior for its input. An isolated integration test establishes behavior for its configured transport and storage. A field test establishes bounded evidence for the tested physical configuration. None alone establishes universal compatibility. Manufacturer independence remains an architectural objective, with support qualified per device and profile.

The following chapter develops the data and read contracts that acquisition extensions must preserve.

# Data contracts, persistence and read APIs

## Start from the versioned contracts

A contract change is not merely a change to a Go structure. Trace the producer, serialized envelope, topic validation, SQL schema and reader projections at the selected revision. Use the existing documentation gate to cross-check the field and endpoint inventory. Consult the corresponding implementation and tests before adding fields or changing types, units, quality labels or optionality. This chapter describes established invariants rather than introducing another field dictionary or endpoint naming convention.

The Grid and Inverter contracts retain distinct source semantics. Preserve source identity, schema, observation time, quality and provenance. Inverter correlation and acquisition mode must retain their meaning. A missing measurement must not become a zero. Do not assign a physical direction solely from a signed number or treat a successfully parsed observation as a verified measurement.

## Transport and confirmation boundaries

The v1 MQTT topic structure distinguishes source and measurement family. Telemetry uses QoS 1 without retention. Status and Last Will are connectivity signals rather than proof of measurement freshness. Preserve the original serialized payload during retries. Do not assign new identities to the same observation on retransmission.

Four boundaries matter to a contributor:

- Staging accepts an observation into bounded memory. It is not a disk commit.
- Persistence commits a payload under the queue's filesystem assumptions. It is not broker delivery.
- Publisher acknowledgement confirms broker acceptance. It is not an SQL receipt.
- Subscriber acknowledgement follows an SQL transaction, which may have recorded quarantine rather than a valid measurement.

The subscriber relies on a persistent MQTT session and the broker's configured recovery limits. The design is at least once across specific boundaries. It does not provide end-to-end exactly-once delivery. Test uncertain acknowledgement and replay without assuming that a zero pending count proves complete SQL history.

## Maintain durable queue compatibility

The File queue stores checksummed records using file sync, rename and directory sync. The Segment queue stores individually synced frames and rotates segments containing at most 32 payloads. Its acknowledgement prefix is volatile. Reopening can replay previously acknowledged frames from the oldest retained segment. A fully acknowledged active segment can retain bytes with no pending messages.

Preserve the queue format and destination identity checks. Treat corrupt committed records as evidence, not disposable data. Keep incomplete active-tail recovery distinct from closed-segment corruption. Maintain the record, byte and free-space bounds, and reject new payloads when limits are reached rather than evicting committed observations. Test a format or destination change with an isolated queue before proposing a migration. The reference uses Segment for Grid and File for Inverter; that is not a universal deployment requirement.

## Preserve SQL identity and conflict semantics

The SQL-primary store uses PostgreSQL 17 and TimescaleDB. Separate Grid and Inverter hypertables use observation-time chunks. SQL retains typed measurements, exact source timestamp text, integer nanoseconds, JSONB content, native payload hash and receive time. JSONB does not preserve the original serialization byte for byte.

The row identity consists of observation timestamp, source ID and message ID. Replaying the same identity and original hash is idempotent. Conflicting content under the same identity enters quarantine instead of overwriting the existing observation. Invalid inputs also enter a bounded quarantine path. Preserve the transaction boundary before subscriber acknowledgement. Test valid insertion, exact replay, conflicting replay, invalid input and transaction failure independently. The runtime writer does not need general update or delete privileges.

## Evolve schemas and preserve historical provenance

Review schema changes against both producers and readers. Verify existing rows, new inserts, replay and role grants in an isolated database. An additive field still requires explicit missing-value semantics and compatibility tests. A destructive change needs a separate migration and recovery decision. Do not assume a code rollback can undo a database migration.

Imported InfluxDB history is not native MQTT capture. Imported rows preserve original identities and typed values, but their field-snapshot representation and hash do not reproduce the original wire bytes. Their recorded origin differs from native MQTT rows. API v1 does not expose that origin as a general provenance field. Use SQL-side inspection when it matters. Do not silently promote a conflicting imported identity into a native observation.

Raw data retention is the default. The lifecycle rollups and archive mechanisms have separate contracts and qualification limits. Do not introduce automatic expiry through an unrelated schema change. The default Apache profile does not require the Community edition features. Production rollup scheduling and raw expiry remain outside the established acceptance scope at the Reference Manual cutoff.

## Respect the bounded read contract

The private versioned PostgREST schema provides four read views and three RPCs: latest and history per source, bucket reads for each source and Inverter daily counters. Use the versioned API documentation for exact names, parameters and response fields. Do not infer the contract from a dashboard screenshot.

The API uses a restricted reader role, no anonymous role and short-lived JWTs. Its read methods are GET and HEAD. History is capped at 1,000 rows per response. Bucket widths are 60, 300, 900 and 3,600 seconds. The range is at most seven days, subject to a 1,000-bucket guard. Daily requests have an exclusive end date and a maximum 31-day span. Keep nanosecond values as decimal text where the contract requires it; JavaScript numbers cannot represent all such integers exactly.

## Keep aggregation semantics explicit

Grid API bucket means use coverage weighting. Inverter bucket means are ordinary sample means. Grid lifecycle rollups retain their own sample weights and are not interchangeable with API buckets under irregular coverage. Directional energy estimates are attributed by observation timestamp rather than split over bucket boundaries. Inverter daily reads return the last observed counters, not a sum of every reading or a guaranteed final daily total.

Test half-open UTC intervals, missing buckets, quality exclusions and boundary timestamps. Grid lifecycle daily buckets use the Madrid calendar. The REST daily RPC exposes Inverter counters, not a Grid daily RPC. Include short and long daylight-saving days in local-date tests. Preserve missing data instead of filling gaps with zero. Keep incompatible provenance groups distinct. Do not treat coverage as proof of physical accuracy.

## Integrate readers without widening authority

Grafana uses a restricted SQL datasource. The Web backend uses fixed PostgREST requests and no direct SQL connection. Keep its signing authority server-side and separate from browser credentials. Do not expose arbitrary upstream requests or widen reader grants to simplify a presentation change.

The Web latest cache lasts five seconds and freshness is recomputed for each response. Historical and daily caches last 60 seconds. A failed source must not silently reuse expired success. The history windows use completed UTC buckets: one hour at one-minute resolution, 24 hours at five-minute resolution and seven days at fifteen-minute resolution. Daily history uses the Madrid date contract. Test both independent source failure and partial history before changing visualization behavior.

## Contract change acceptance

A review should include the affected producer and consumer contracts, compatibility decisions, fixture evidence and the exact tested source revision. Verify serialization, identity preservation, replay, quarantine, schema migration and read-only access where affected. Exercise missing values, time boundaries, coverage and quality. Reconcile expected observations against persisted rows rather than counting acknowledgements alone. Use isolated services and sanitized or synthetic inputs. Physical semantics require their own field acceptance.

The following chapter explains how to verify changes to these contracts.

# Testing, CI, reproducibility and contribution

## Establish a bounded test claim

Start with a clean checkout and record the source revision, target architecture, dependency versions and test environment. State the expected invariant and the evidence that would falsify it. A passing test establishes a result under its declared conditions, not the universal absence of defects. Keep unit tests, integration tests, field observations and operational acceptance distinct. An unavailable dependency is a blocked test, not a pass.

## Run the source and documentation checks

Use the Go module and the versioned workflows identified at this revision. From the module directory, the standard Go command below runs package tests with the selected toolchain. It is not a substitute for workflow-specific integration requirements. Inspect tests and their dependencies before running them; use an isolated environment without production credentials or network access to deployed devices.

```sh
go test ./...
```

The documentation checks below are used by the locked documentation build. Run them from the repository root in the documented toolchain, not an arbitrary host environment. The full manual build also checks layout and artifact integrity.

```sh
python3 tools/check_documentation.py
python3 -m unittest discover -s tools -p test_build_manuals.py
```

## Acquisition fixtures and physical validation

Use synthetic or explicitly approved sanitized frames. Keep expected decoded values independent of the decoder being tested. Exercise valid and invalid frames, truncation, checksums, signed values, scale factors and unknown fields. For passive Grid acquisition, test unrelated traffic and framing recovery without introducing requests on the live bus. For cooperative Inverter acquisition, test delayed, duplicate and unrelated responses, timeouts and bounded recovery. Never infer physical direction from successful decoding alone. Validate register meaning, scaling and direction against independent observations before accepting a device profile.

## Test persistence and replay at each boundary

Use temporary queue directories and isolated broker and database instances. Exercise a full queue, interrupted publication, uncertain acknowledgement, process restart, incomplete active tails and corrupted committed records where applicable. Keep payload identity stable during replay. Test SQL insertion, exact replay, conflicting content, quarantine and transaction failure. Reconcile expected identities and hashes with durable records. A successful broker acknowledgement or empty queue is not proof of complete history.

For readers, test missing buckets, excluded quality, stale data and source failures separately. Include time boundaries and daylight-saving transitions where the calendar contract requires them. Check that unavailable data is not rendered as zero. Preserve the difference between weighted Grid means and Inverter sample means.

## Verify security boundaries

Test authorized operations and rejection of unauthorized ones using disposable identities. For transport changes, include invalid trust roots, mismatched server identity and expired credentials. Verify the configured topic policy and session isolation separately. For SQL and read services, check actual privileges and denied writes, not just role names. Keep secret values out of logs and fixtures. Do not weaken verification to make a test pass. Never perform fault injection or credential rotation on an operational deployment as part of routine contribution testing.

## Continuous integration and portability

The following inventory is generated from tracked workflow paths in the source revision used for this chapter. It establishes file presence, not successful execution or identical coverage across runners.

- .gitea/​workflows/​documentation.yml

Read the workflow definitions for the actual commands, runner labels, dependencies and architecture matrix. Compare local results with the appropriate CI job and retain the revision and job result. Distinguish cross-compilation from execution on the target architecture. A passing host build does not qualify every device or operating system. Record skipped checks and environmental failures explicitly. Do not assume a cached OCI image can be reconstructed or pulled by a cold runner merely because a pinned local build succeeds.

## Reproduce experiments and artifacts

Record the input fixture or sanitized evidence identifier, baseline, candidate tree, configuration assumptions, toolchain and exact invocation. Keep reports and output checksums together. For an experiment, describe the expected result, observed result and remaining uncertainty. Preserve negative results and distinguish a retry from an independent reproduction. Compare generated artifacts only under matching inputs and toolchains. The locked documentation pipeline has demonstrated matching local and CI artifacts at its documented revision; cold runner and indefinite image reconstruction remain separate qualifications.

## Prepare a contribution for review

Keep changes small enough to isolate their effects. Identify the affected contracts and update their documentation and fixtures together. Review compatibility and rollback implications before changing stored formats or schemas. Provide the relevant test results and state what was not tested. Keep source changes separate from operational changes. A reviewer should be able to reproduce the evidence without access to the reference installation.

Before sharing reports, remove credentials, private host details, device identifiers and sensitive household traces. Use synthetic fixtures or approved sanitized extracts. Do not treat a documentation allowlist as a general secret scanner. Preserve original evidence privately under the operator's policy and record the transformation applied to publishable material.

A GO decision is scoped to the stated checks and evidence. A failed gate requires diagnosis and correction before consolidation. A passing editorial build does not qualify a production deployment. The next chapter brings these practices together in concrete developer workflows.

# Developer workflows and content closure

## Start a contribution

Identify the revision and the intended change. Read the corresponding contract and locate the implementation using the source inventory in this guide. Work on a separate branch in an isolated environment. Record the baseline and define the expected result before changing code. Keep unrelated refactoring out of the contribution.

## Add a device profile

1. Identify the acquisition model and document the device, firmware and protocol assumptions. Do not assume that a register map applies to another firmware revision.
2. Obtain authorized fixtures and independently established expected values. Test decoding, units, scaling, direction, timeouts and invalid input.
3. Preserve observation identity, quality and provenance. Reuse the existing delivery boundary rather than creating an unrelated persistence path.
4. Exercise replay and downstream contract checks with isolated services. Validate physical interpretation separately in an approved field experiment.
5. Document supported conditions, unresolved fields and negative results. Do not claim universal device compatibility or a public plugin interface.

## Change a telemetry or storage contract

Identify producers, consumers and stored history affected by the change. Compare the old and new representations, including missing values and units. Define compatibility with existing observations and queued payloads. Treat a change in meaning as a contract change even if the serialized type is unchanged.

For SQL changes, rehearse migration on an isolated compatible database. Verify grants, identity reconciliation, exact replay and conflicting content. Preserve raw provenance and document the rollback boundary. Do not assume that reverting an executable reverses a database migration. For read APIs, test freshness, coverage, quality exclusions and time boundaries. Update the versioned contracts and dependent readers together.

## Investigate a defect

Record the smallest reproducible case, expected and actual behavior, revision and environment. Preserve the failing evidence before attempting a fix. Locate the first failing boundary and construct a regression test where practical. Separate an environmental blocker from a demonstrated implementation defect. Change one hypothesis at a time and repeat the original failing check before running broader regression checks.

## Prepare a reviewable contribution

- State the purpose, affected contracts and explicit non-goals.
- Include the baseline, candidate revision or tree, test invocation and outcome.
- Provide sanitized fixtures and reproducible evidence where appropriate.
- Record skipped checks, negative results and residual uncertainty.
- Review compatibility, migration and rollback implications.
- Update documentation and verify the relevant CI results for the reviewed revision.
- Keep operational rollout and field acceptance separate from source review.

A reviewer should be able to identify what was demonstrated and what remains open. Do not consolidate a failed gate by weakening its acceptance criteria. Report a suspected security issue through an appropriate private maintainer channel rather than publishing sensitive evidence.

## Technical glossary

- **Fixture:** controlled input and expected behavior used for a repeatable test.
- **Observation identity:** stable identity used to reconcile the same observation across boundaries.
- **Provenance:** information about the origin and transformation of a record.
- **Idempotency:** repeated processing of the same input without unintended additional effects.
- **Quarantine:** isolation of rejected or conflicting records for investigation.
- **Spool:** local queue for observations awaiting delivery.
- **Coverage:** eligible intervals relative to expected intervals.
- **Contract:** documented behavior and representation shared by components.
- **Candidate tree:** exact Git tree proposed for acceptance.
- **Qualification:** evidence-based acceptance for a defined environment and scope.

## Where to go next

Use the Reference Manual for architectural decisions, experiments and evidence limitations. Use the User Guide to understand the meaning of displayed energy observations. Use the Administrator Guide for deployment boundaries, maintenance and recovery. Consult the versioned source and contracts for exact interfaces at the selected revision.

This completes the Developer Guide content draft. Cross-manual consistency, reference verification, visual review, accessibility and final editorial acceptance remain separate activities. Independent deployment qualification and operational migration acceptance are not established by this editorial build.

Contribute changes that preserve the distinction between what was observed, what was inferred and what remains unknown.

# Optional grid energy analysis

The qualified SQL is reused by the background refresh worker. Historical publication uses revision checks and consistent snapshots; live publication uses cutoff ordering. The refresh scheduler bounds work to one historical day and one live profile per tick, with best-effort fairness and SQL timeouts. Dashboard queries read presentation views without raw fallback. Validate late data, concurrent writes, source and timezone isolation, DST, rollback and acquisition continuity when changing these contracts. Reference performance measurements are scoped to the tested deployment.
