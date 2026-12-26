# Executive summary

VatioLens is a self-hosted, local-first energy observability platform intended for open-source release. License selection and publication remain pending. It began with a practical question: can a household energy installation be observed using the information already exchanged by its equipment, without replacing the existing controller or depending on a vendor cloud? The reference implementation now combines a passive grid-meter observer, a separate cooperative inverter collector, durable message publication, a time-series database, a read-only API and a browser interface.

The central contribution is not another energy dashboard. It is an independently operated path from observations to interpretable data, with explicit provenance, measurable failure boundaries and reproducible engineering evidence. Acquisition, transport, storage and presentation can evolve independently. The operator controls the infrastructure and the lifecycle of the observations.

The reference installation uses an Eastron SDM230-Modbus meter and a Deye SUN-5K-SG03LP1-EU inverter. The grid path listens to an existing serial conversation; the inverter path uses a separate network protocol and remains experimental. The system can retain already acquired messages during certain transport outages. It cannot recover measurements it never acquired, and a broker acknowledgement alone does not establish a database commit.

VatioLens is a monitoring platform, not an inverter controller, electrical protection device or certified billing meter. This manual distinguishes demonstrated behavior from design intent. It is an evolving technical reference: extended field qualification, controlled physical sign validation and supervised migration to dedicated TLS transport are still open at the evidence cutoff of 13 December 2026.

# Motivation and scope

## Owning the observation path

An energy installation can outlive the software and services originally supplied with it. Local acquisition and storage make it possible to investigate a problem, retain historical observations and choose presentation tools independently of an external service. Local-first describes this architectural objective, not a blanket claim that every installation is already proven to work without WAN connectivity. Initial provisioning and dependency retrieval may require Internet access; a controlled disconnected-runtime test remains an explicit requirement.

Home Assistant, Solarman, manufacturer applications and VatioLens address overlapping but distinct needs. In a connected home, VatioLens can complement an existing automation or monitoring stack by providing a dedicated acquisition and evidence path. For a remote or intermittently connected installation, a self-hosted monitoring stack may also be an alternative to cloud-dependent presentation. Off-grid installations, remote infrastructure, industrial self-consumption and photovoltaic farms are potential application scenarios. Unattended operation, industrial scale and multi-site deployment are not qualified by the reference evidence. VatioLens does not attempt to replace general home automation or inverter control.

## What the measurements mean

Power describes the rate of energy transfer and is measured in watts. Energy is the accumulation of power over time; one watt-hour is the energy associated with one watt sustained for an hour. Grid exchange, PV production, consumption and battery exchange are separate physical quantities. A measurement at the grid boundary cannot, by itself, identify all the internal flows of a house.

The grid observer preserves the signed active power reported by the observed meter profile. Inverter observations provide additional quantities from a different acquisition path. A direction convention must be established before a positive or negative number is labeled import, export, charging or discharging. VatioLens preserves source measurements and makes the candidate directional profile explicit in its presentation layer. A missing measurement is not a measured zero.

## Engineering principles

| Principle | Consequence |
|---|---|
| Local-first | Separate the operational data path from vendor-cloud availability. |
| Non-interference | Observe the existing meter conversation rather than introduce a second master. |
| Explicit provenance | Retain source, timestamps and quality instead of hiding missing or ambiguous values. |
| Replaceable components | Separate acquisition, message transport, storage and presentation. |
| Bounded resilience | Define queue capacity, acknowledgement and recovery boundaries. |
| Documentation as code | Build technical documents from versioned sources and verify contracts. |

These principles are recorded in the architecture decision records. They explain why a successful demo or a functioning dashboard is not the final acceptance criterion.

# Research method

## From observation to a qualified claim

The project records numbered experiments rather than treating the final architecture as inevitable. Each investigation identifies the equipment and conditions, the method, the observed result, its limits and the next question. Historical records are retained even when a design is superseded. The current-status ledger reconciles those records against later evidence.

Three distinctions guide the interpretation of results:

- A design decision specifies intended behavior; it does not demonstrate that behavior in the field.
- An isolated test exercises a controlled failure or data path and establishes a bounded result for that configuration.
- Field evidence describes a particular installation, time interval and running generation. It is not automatically transferable to another hardware revision, topology or workload.

The source tree contains synthetic fixtures, replay tools, contract tests and summaries. Original raw captures are held separately from Git. Their recorded SHA-256 identifiers permit integrity checking when the original evidence is available, but a hash is neither proof of measurement accuracy nor a substitute for access to the underlying data.

Negative findings matter. An unsuitable receiver, a rejected protocol assumption or an incomplete timing test is part of the evidence explaining the resulting design. No missing experiment should be silently converted into a successful test.

# Hardware investigation

## Existing installation

The starting point was an operational inverter and grid meter connected over an approximately ten-metre serial bus. An Orange Pi Zero 3, powered via PoE, became the Linux edge computer. The observer had to coexist with the original equipment and avoid introducing a second Modbus master.

| Equipment | Role in the investigation |
|---|---|
| Deye SUN-5K-SG03LP1-EU | Existing inverter and meter-bus master |
| Eastron SDM230-Modbus | Existing grid meter and slave |
| Orange Pi Zero 3 | ARM64 acquisition node |
| CP2104 / MAX485ESA | Initial receiver candidate, not selected |
| Waveshare USB TO RS485/422 | Receiver used in the reference tap |

## Why the first adapter was not selected

The initial MAX485-based adapter measured approximately 122 ohms between A and B on the bench. This is consistent with a possible termination resistor, but does not prove the internal circuit. Adding a receiver to an existing bus may change its electrical loading. More importantly, neither isolation nor a physical transmit inhibit had been established for the initial candidate. The project therefore did not select it for the operational tap.

The later Waveshare adapter provided a separate receive pair. The recorded reference topology uses only that pair; its transmit terminals are disconnected. The approximately 80 cm twisted-pair tap and the USB FT232R interface were documented in experiment 007. The observed unpowered resistance across the receive pair was 9.41 kohm. No 120 ohm termination was detected on that pair.

These observations support the choice of a candidate and the functional reception result, not a claim of certified isolation or powered input impedance. The original functional bench test was omitted. Common-mode behavior, powered and unpowered loading and termination settings still require qualification for the exact hardware. Electrical work around mains requires qualified handling. This is an experimental topology description, not a wiring instruction; never inject test traffic into an operational control bus.

## Two independent barriers to transmission

The grid collector opens its serial descriptor read-only and requests exclusive tty access. Independently of that software behavior, the receive-only topology disconnects the transmit path. Software permissions alone cannot substitute for physical inhibition. The architecture leaves the original inverter as the intended master and the meter as the respondent.

This restriction applies to the grid serial bus. The later cooperative inverter network collector is a different acquisition mechanism; it is not receive-only at the network layer. Its protocol and safeguards will be discussed separately.

# Passive Modbus acquisition

## Discovering the actual profile

The first captures were made at 9600 baud, 8N1. Rather than assuming the entire meter register map was observable, the investigation examined what the existing inverter actually requested. Experiments 007 and 009 repeatedly observed the same eight-byte request:

```text
01 04 00 0c 00 06 b0 0b
```

This addresses slave 1, function 04 (read input registers), with six registers starting at offset 12. The expected response contains twelve data bytes. A complete observed transaction consists of an eight-byte request and a seventeen-byte response. Three big-endian float32 values are available in that response.

| Register offset | Interpretation |
|---|---|
| 0x000C | Signed active power, in W |
| 0x000E | Raw float32, zero in initial captures; uninterpreted |
| 0x0010 | Raw float32, zero in initial captures; uninterpreted |

Only the first quantity was identified as active power against the meter profile. Zero-valued unknown registers are not evidence of additional zero-valued physical measurements.

## Initial capture results

| Metric | Experiment 007 | Experiment 009 |
|---|---:|---:|
| Duration (s) | 30 | 600 |
| Bytes received | 6,702 | 134,227 |
| USB chunks | 831 | 16,590 |
| Complete transactions | 268 | 5,369 |
| CRC-valid frames | 536 | 10,738 |
| Leading discarded bytes | 2 | 2 |
| Minimum active power (W) | 9.342 | -43.222 |
| Maximum active power (W) | 98.298 | 169.020 |
| Arithmetic mean (W) | 57.825 | 60.483 |
| Approximate response rate (Hz) | 8.94 | 8.949 |

The captures provided 5,637 complete transactions for regression. The longer experiment established that the same request profile persisted over its ten-minute observation window and that both signs of active power occurred. The response rate is derived from USB read-completion timestamps, not a direct measurement of serial frame timing. The wall clock was wrong during experiment 007 and corrected before experiment 009; relative monotonic timing remains useful. The sign of a value was observed, but its physical direction was not established by these captures.

## Why an independent decoder

Experiment 010 reviewed the existing eastron-modbus-wiretap project at revision `8fad18d`. Its active transmission and optional automaster capability, SDM630 profile and timing assumptions did not match the deliberately narrow SDM230 observer. The findings were source inspection findings, not runtime failures of that project. MBMD was also considered as an active acquisition tool, rather than the passive collector required here.

The decision was to implement an independent Go decoder for the observed fixed transaction. It validates response CRC, length and finite floating-point values, retains partial transactions across reads and resynchronizes after corrupt or unrelated bytes. Tests cover fragmentation, partial input, multiple transactions and recovery. No general-purpose Modbus analyzer or automatic discovery of all meter registers is claimed.

## Live acquisition and aggregation

Experiment 012 moved from replay to Linux serial acquisition. The live path uses a fresh decoder per connection and reconnects on open or read failure or inactivity. Pseudoterminal tests exercised fragmentation, reconnect and termination; a separate 60-second ARM64 field run produced 537 measurements.

The aggregation design, recorded in experiment 013, uses one-second windows by default. It records sample count, arithmetic mean, minimum, maximum and last value. Energy estimation integrates linearly interpolated signed power on monotonic elapsed time, splitting intervals at zero crossings and window boundaries. Positive and negative energy estimates remain separate nonnegative magnitudes in Wh. No energy is invented across session changes or gaps above the configured threshold (500 ms by default in the original experiment). Sample means are not time-weighted; coverage and partial-window quality therefore matter when interpreting them.

The original separate command pipeline evolved into an integrated native Go process in experiment 027, simplifying lifecycle management on the edge. Diagnostic commands remain useful for independent replay and investigation. Subsequent chapters will explain the asynchronous publication and durable queue architecture, which were added after the initial acquisition experiments.

# Cooperative inverter acquisition

## Why a second observation path was needed

The meter at the grid boundary reveals net exchange, but not how energy moves between the PV array, battery and household loads. The inverter already exposes additional measurements through its local Solarman logger. The objective was to acquire these observations without replacing the existing Home Assistant integration, forcing it through a proxy or requiring changes to its configuration. This differs fundamentally from the physical RX-only meter tap: the cooperative network collector sends read requests, so coexistence must be demonstrated rather than assumed.

## From captured transactions to an independent core

The 034B capture contained 30 read transactions over ten cycles, covering three holding-register ranges: 3--112, 150--249 and 250--279. The recovered profile informed an independent Go implementation in experiment 035, restricted to Modbus function 03 (read holding registers). The decoder validates the Solarman envelope length and checksum, device identity, echoed low sequence byte, slave, function, byte count and embedded Modbus CRC. The high response sequence byte is not required to equal its request counterpart. Bounded stream parsing handles fragmented and coalesced frames; unknown control frames do not become measurements.

The initial profile selects 18 single-word measurements. Signed words use two's-complement conversion. Ambiguous statuses, multiword counters and configuration writes were deliberately excluded. Correct decoding of a word is not proof of the physical meaning of its sign. The offline extractor used for the known capture is not a general TCP reassembler.

## Why direct polling was rejected

The logger broadcasts responses to multiple TCP clients. Direct concurrent polling failed once with an identity/type mismatch (035C); a later single cycle succeeded. Silent observation in 035C3 received 30 response frames and three control frames without sending application bytes. This demonstrated that a TCP connection is not an exclusive request/response channel. An eight-bit sequence number and a response length are fingerprints, not unique proof of ownership. Even a matching checksum only demonstrates frame integrity, not the originating client.

The adopted policy is consequently conservative: observe first, recognize the known external 110/100/30-register response pattern, estimate the available quiet interval, and issue two bounded function-03 reads only when the policy permits. The two selected ranges are 3--109 and 150--191. They are read ranges, not a discovery mechanism for arbitrary firmware. Control frames are observed, not answered. Randomized sequence selection avoids recently observed values; deadlines, finite frame budgets and rejection of ambiguous observations limit activity. No writes or configuration commands are part of the implemented measurement profile.

## Measuring coexistence

The initial extended test (035C6) completed 19 acquisition cycles before a delayed response invalidated the timing assumption. Replay in 035C7 exercised 60 external cycles, producing 55 opportunities and three skips, with recovery bounded by three skipped cycles and 100 seconds per incident. Replay decisions are not additional physical acquisitions. The subsequent 035C8 test on 4 December 2026 provided stronger live evidence.

| Observation in 035C8 | Result |
|---|---:|
| Observation duration | 30 min |
| Candidate snapshots | 57 |
| Own requests independently correlated | 114 |
| External requests independently correlated | 177 |
| Decoded values matched | 1,026 |
| Own request latency (min / mean / max) | 255 / 458 / 1,529 ms |
| Minimum measured margin to next external request | 23.35 s |

The independent capture examination verified checksums and CRCs and found no overlapping outstanding requests between the two captured clients. The minimum margin excludes the final snapshot, for which the next external request was not captured in the observation interval. Sequence wrap was observed. The original Home Assistant connection remained established and subsequent reads succeeded. Empty collected container logs do not prove that no errors occurred elsewhere.

The live test supports the specific installation and observed nominal 30-second client pattern, not arbitrary concurrent clients or all logger firmware. Runtime snapshots retain `correlation=candidate-only` and `quality=experimental`. No algorithm based on these fields can promote a candidate into a verified physical measurement simply because a session completed successfully.

## Runtime evolution and bounded recovery

The isolated 035D replay reconciled all 57 MQTT payloads byte for byte and subsequently 57 stored snapshots. This established a transport and storage contract separate from live correlation. In 035E, a 600-second native ARM64 test and a separate rootless OCI test each recorded 18 snapshots, 324 values and 18 broker acknowledgements without reported drops or retries. Grid and Home Assistant continuity were sampled, not continuously packet-correlated. The reference deployment now uses the native Grid and rootless OCI Inverter collectors on the edge node; they are independent processes, not duplicate readers of the inverter logger.

Field incidents exposed an availability trade-off: loss of complete external observation cycles and strict pattern rejections could terminate a session even when stored messages were drained. The later supervisor permits renewed observation after recognized absence, with bounded delay between closed sockets; it does not treat all protocol errors as retryable. The initial-cycle alignment change accepts only a validated leading suffix of the known cycle and excludes it from proof. Three complete new cycles remain necessary before requests.

The 11--13 December follow-up recorded four terminal initial-pattern rejections, one involving a 30-register response and three involving 42-register responses. Their physical origin is unknown. A response count alone cannot identify its register range or prove that it belongs to a previous session. The correction deployed on 13 December retains the strict fingerprint and permits at most one fresh-socket recovery for a validated initial mismatch before proof or any transmission, provided no initial tail has been consumed. The second rejection before a successful completed session remains terminal. Corrupt or partial frames, bad tails and later mismatches retain terminal behavior. The restart policy is separate and unchanged. The new field soak is still open; the correction is not a certification of permanent coexistence.

# Reference architecture

The present reference architecture separates native Grid and OCI Inverter acquisition, their durable edge queues, the shared MQTT broker, the Go SQL ingestor and dedicated TimescaleDB. Grafana reads SQL; PostgREST serves the private read-only Web backend. The historical InfluxDB and Telegraf path is retained for archive and rollback, not required by the SQL-primary path. The dedicated TLS-only MQTT broker is a prepared candidate, not deployed in this architecture.

{{architecture}}

## Separation of responsibilities

The reference path has four independent responsibilities: acquire source-specific observations, transport them with explicit acknowledgement boundaries, persist and expose them, and interpret them for a reader. The Grid and Inverter do not share a decoder, cadence or quality state. A one-second Grid aggregate and a nominal 30-second Inverter snapshot are not simultaneous samples. Each source retains its own identity and acquisition timestamp. The Go subscriber maps versioned MQTT messages to the dedicated PostgreSQL 17 / TimescaleDB instance and acknowledges after SQL commit. Grafana reads SQL, while the Web backend consumes the read-only PostgREST contract. The browser has neither direct SQL access nor access to the API signing key.

The independence of these stages prevents a presentation decision from silently altering acquisition data. It also makes failures distinguishable: an observation may be unavailable because it was not acquired, queued but not yet delivered, rejected by storage, or simply stale in presentation. These states require different investigation and recovery. Later chapters describe the persistence and security boundaries in detail.

## Deployment topology and use-case boundaries

The SQL-primary pipeline is independent of a permanent cloud service during normal local operation. Deployment topology changes placement and trust boundaries, not the observation contract. VatioLens is intended to complement Home Assistant and manufacturer portals, or to serve as an autonomous telemetry platform when those systems are unnecessary. It is not a control system, revenue meter, safety controller or universally compatible equipment interface.

### Single-host installation

The standalone SQL profile provides the central services; collectors and Web require separate configuration. Local serial access and the accepted Inverter endpoint must be available to the chosen runtime. A single host simplifies administration but concentrates storage, power and service failures. A complete clean-host installation and recovery have not been independently accepted.

{{diagram:topology-standalone}}

### Distributed Edge

The dated reference uses native ARM64 Grid with a Segment queue and rootless OCI Inverter with a File queue. The shared plaintext broker and dedicated SQL server are the recorded reference, not the proposed TLS migration. Separate source identities, clocks and queues preserve the acquisition boundaries. Initial field evidence does not establish universal device support, sustained availability or complete electrical acceptance.

{{diagram:topology-distributed}}

### Existing infrastructure

An external broker and SQL service can be integrated using the ingestor-only profile. The API and Web are configured separately, and Grafana is optional. Database extensions, migrations, grants, certificate names and broker ACLs must be accepted by their respective operators. Strict TLS overlays are available; migration of the reference transport remains a separate gate.

{{diagram:topology-external}}

### Isolated or remote sites

A site can be designed to keep acquisition, transport, storage and presentation on a local network. Pre-stage verified artifacts, dependencies and trust material; provide local clock synchronization, power and recovery storage. Local operation does not imply that installation, updates or certificate renewal work offline without preparation. Validate disconnected startup, acquisition, queue limits and restoration before claiming offline acceptance.

{{diagram:topology-isolated}}

### Industrial self-consumption and photovoltaic plants

A multi-source design could separate acquisition by metering point or PV sector and centralize telemetry. Every source requires an accepted interface, unique identity, explicit measurement semantics and bounded queue capacity. The current Web energy model must not be interpreted as a qualified plant-wide aggregation or multi-tenant isolation contract. Capacity, physical compatibility, fault domains and operational ownership must be evaluated for the intended installation. This is a proposed architecture, not an industrial deployment claim.

{{diagram:topology-industrial}}

# Energy semantics and evidence

## Establishing direction without rewriting observations

Signed native values are retained with `sign_convention=unverified`. The project investigates a reference-specific interpretation rather than defining a universal Deye or Eastron sign convention. In particular, Eastron Grid remains the primary grid value. The Inverter grid value is useful for comparison but cannot silently substitute for a missing Eastron observation. The inverter may derive its grid value from the same meter, so agreement is not independent physical calibration.

The 038F.1 evaluation used a half-open 24-hour UTC SQL window ending at 21:20 on 11 December 2026. Grid five-minute means were weighted by covered seconds; Inverter means were sample means. Eligibility required 240--315 seconds of Grid coverage, valid non-discontinuous Grid data, and at least two distinct Inverter observations spanning at least 120 seconds with candidate-only cooperative-live provenance. These exploratory criteria align windows for comparison; they are not metrological standards or proof of instantaneous synchronization.

| Evidence | Observed result |
|---|---:|
| Grid observations | 86,400 |
| Valid non-discontinuous Grid observations | 86,396 |
| Experimental Inverter observations | 2,687 |
| Eligible common five-minute windows | 287 / 288 |
| Pearson correlation of grid power | 0.999067 |
| Same-sign mean absolute error | 6.816 W |
| Opposite-sign mean absolute error | 877.976 W |
| Sign agreement above 50 W on both sources | 117 / 117 |

The counter witnesses also support positive grid import and negative export, and positive battery discharge and negative charge. Of the discharge witnesses, 69 voted positive and one negative, with one mixed/small interval; the contradictory vote is retained. Counter quantization, timing, decreases and asynchronous power changes restrict their evidentiary value. Daily counters use the Europe/Madrid calendar boundary; a final available sample is not necessarily a completed daily total.

## Evaluating the candidate balance

The exploratory residual is PV1 + PV2 + gs times Grid + bs times Battery minus Load. Grid comes from Eastron, the remaining quantities from Inverter sample means. Four sign hypotheses were evaluated on the same 287 windows.

| Grid multiplier | Battery multiplier | Mean absolute residual (W) | p95 absolute residual (W) |
|---:|---:|---:|---:|
| -1 | -1 | 1,668.721 | 4,614.321 |
| -1 | +1 | 831.847 | 4,489.091 |
| +1 | -1 | 2,108.981 | 4,696.960 |
| +1 | +1 | 85.168 | 168.814 |

The last hypothesis is best supported by this evidence. The remaining residual is not measured inverter loss: asynchronous sampling, averaging, measurement uncertainty and the unknown exact load boundary all limit interpretation. The calculation does not establish instantaneous conservation or a calibrated energy balance. No missing power is reconstructed from it.

## From evidence to a presentation contract

The energy projection preserves the raw nullable numeric value, source identity, observation time and quality. Freshness and semantic interpretation are separate dimensions. A fresh value can still be unverified; a stale value does not become zero. The reference thresholds are 30 seconds for Grid and 120 seconds for Inverter; future observations are not eligible for live presentation. Both PV channels must be present to display their sum. Negative PV channels and state-of-charge values outside 0--100 percent remain unverified.

Direction labels require explicit operator opt-in for the configured source pair. The Grid quality gate requires valid, non-discontinuous data with coverage between 0.8 and 1 and the unverified sign label. Inverter eligibility requires the experimental cooperative-live candidate provenance. With the reference profile enabled, the direction hypotheses above may be presented as candidates, using an explicit 50 W initial deadband for the idle presentation state. Idle is not proof of zero physical flow.

Combined flow animation additionally requires eligible Grid, Inverter grid, battery, PV and load observations and timestamp skew within the configured initial 45-second bound. Individual eligible readings may still be shown independently. The temporal gate does not certify physical correlation. No verified-direction state is emitted. Known physical import/export and charge/discharge observations, independent witnesses and review of contradictions remain separate acceptance work. These constraints will inform the User Guide, but they are properties of the engineering contract rather than instructions for operating the interface.

# Message transport and durability

## Decoupling acquisition from delivery

The MQTT decision (ADR 0004) separates the lifetime of a physical observer from that of a database or dashboard. A blocked SQL query must not block serial decoding. Experiment 014 established an independent publication stage using MQTT 3.1.1 and the Eclipse Paho Go client (v1.5.1). The v1 topics distinguish the source and measurement family; telemetry uses QoS 1 without retention. A retained publisher status and Last Will convey connectivity, not freshness or physical validity. An online publisher can have stale measurements; a failed graceful shutdown can leave stale status.

The original stdin publisher used a bounded volatile queue of 120 waiting windows plus an in-flight message. It retried the same serialized payload rather than creating new identities. The oldest waiting observations were preserved on overflow; the newest were rejected. This design isolated the network operation but did not survive process loss. Subsequent integrated collectors retain asynchronous publication and add an optional durable storage stage. The standalone stdin publisher remains volatile. The reference deployment explicitly enables separate persistent queues for both live collectors.

## Three different confirmation boundaries

The transport contract distinguishes an observation staged in memory, a message committed to edge storage, a broker acknowledgement and an SQL transaction. They are not interchangeable. The acquisition callback hands a bounded copy to a memory channel; separate persistence and delivery workers perform filesystem and network work. The memory handoff is not a disk commit. An abrupt exit can lose staged observations (up to the channel capacity plus one in-flight write and any sample being constructed). No design can replay a physical observation that was never acquired.

| Boundary | What success establishes | What it does not establish |
|---|---|---|
| Staged | Accepted into bounded memory | Durable storage |
| Persisted | Original payload committed under filesystem sync assumptions | Broker or SQL delivery |
| Publisher PUBACK | Broker acknowledged the publication | SQL commit or broker power-loss survival |
| Subscriber acknowledgement | Ingestor completed its SQL transaction, including quarantine if applicable | A valid measurement in every case |

The sender retries the head of the queue with its original bytes when delivery fails or is uncertain. A process exit between PUBACK and persistent removal can cause redelivery. The subscriber uses QoS 1 with a persistent session and acknowledges after SQL commit. Its recovery depends on the broker retaining the session and queued messages within its configured limits. This is an at-least-once design across specific boundaries, not an end-to-end exactly-once protocol. The sender does not wait for an application-level SQL receipt.

{{diagram:delivery-boundaries}}

## Durable queue formats

The original Linux file FIFO uses a dedicated private directory, exclusive advisory lock and versioned identity marker. A record contains the original payload and its SHA-256 checksum. Publication into the queue uses a private temporary file, file sync, atomic rename and directory sync. The queue checks the original bytes at recovery and delivery. Unexpected entries and corrupt committed records block progress and are retained for investigation; an I/O failure poisons the open handle. The identity binds the broker URL, topic and publisher identity, without credentials. A different destination or format cannot silently inherit a queue, even when it appears empty.

One file per message creates allocation and sync overhead. On the reference edge node's SD card, 038D.2b.2d compared a file FIFO and a closed-batch prototype with an ABBA sequence of four 120-message runs, using 1024-byte synthetic payloads and synthetic acknowledgements. The objective was to reduce filesystem work without weakening the per-message persistence boundary.

| Metric (mean of two runs per format) | File FIFO | Closed-batch prototype |
|---|---:|---:|
| Data files | 120 | 4 |
| Modelled data-path sync calls | 360 | 128 |
| Allocated bytes | 491,520 | 141,312 |
| Mean of per-run p99 offer latency (ms) | 21.759 | 11.2415 |
| Drain records per second | 9.274 | 9.947 |
| Partition-level host bytes written | 12,353,536 | 2,988,032 |

All 480 synthetic messages were recovered. The partition counters include other writers, deferred writeback and journalling; the measured difference cannot be attributed entirely to the queue and is not a flash-endurance measurement. The prototype was not yet a concurrent recoverable queue. The subsequent segment engine therefore defines a separate on-disk format and recovery protocol instead of deploying the prototype unchanged.

Each segment contains at most 32 original payloads in individually synced frames, with magic, length, complemented length and a checksum covering header and payload. The active file is created and its directory entry synced before appends. Rotation closes the segment with a rename and directory sync. On reopening, recovered segments are closed before new offers; an incomplete active tail can be recovered under the defined protocol, whereas a corrupt closed segment must not be silently repaired. An acknowledgement advances a volatile prefix. Only an entirely acknowledged closed segment can be removed and its removal synced. The oldest retained segment can replay up to 32 previously acknowledged frames after an abrupt exit, under the single-consumer and filesystem assumptions. A fully acknowledged active segment can remain on disk with zero pending messages. Retained bytes and pending bytes are deliberately different measurements.

The candidate's explicit seal adds sync operations to the prototype model: 132 instead of 128 for the same idealized four-segment workload, still below the file FIFO's 360. Neither calculation describes actual physical write amplification. The reference now uses Segment for Grid and File for Inverter. This is a deployment decision supported by bounded experiments, not a universal recommendation for every storage device or acquisition cadence.

## Failure, capacity and observability

Both queues bound records, logical bytes and estimated free-space reserve. They reject new payloads rather than evict committed records; reserve checks are not a quota and do not account for all metadata, inodes or competing writes. Limits and actual payload size determine the outage envelope. At nominal one Grid message per second and one Inverter message per 30 seconds, the two collectors generate 89,280 messages per day. The default 86,400-record cap per queue is only a theoretical 24-hour Grid ceiling: the 128 MiB logical-byte cap, existing retained records and storage headroom can shorten it. Separate capacities apply at the broker and on the edge; the durations are not simply additive guarantees.

The disposable real MQTT/SQL gate for the segment integration retained file-mode regression coverage. It committed 40 Grid frames while the broker was stopped, killed the publisher, restored the broker, then killed the publisher again after five real PUBACKs and before the sixth send. Reopening replayed all 40 frames, including the five previously acknowledged ones. The final contract was exactly 52 Grid and 12 Inverter rows, with original payload comparison. No physical meter or inverter was involved. This test demonstrates process-crash replay and database deduplication in its isolated environment, not survival of sudden power removal from the SD card or broker.

Field pilots exposed long-tail persistence times despite low nominal rates. The new bounded per-window histograms distinguish storage Offer attempts, drops and uncertainty from stage delay and network delivery. The earlier cumulative maximum remains available but cannot describe the distribution. At the 13 December interim cutoff, Grid's upper p95/p99 buckets were 25/25 ms with a 2,688.716 ms maximum; Inverter's were 25/50 ms with a 1,968.415 ms maximum. Coincident slow events motivate investigation of shared I/O or scheduling but establish neither cause. No nonzero drop or uncertainty counters were observed in the audited snapshots; edge and SQL window boundaries differ. Latency review, extended soak and flash endurance remain open. The next evaluation chapter will revisit field evidence without treating these counters as an exact cross-stage ledger.

# Storage evolution and data engineering

## From InfluxDB to a SQL-primary architecture

The original server path used MQTT, Telegraf, InfluxDB 2 and Grafana. It provided a functioning time-series view and allowed the acquisition experiments to proceed independently of later storage decisions. The move to SQL was not a finding that InfluxDB was incapable of storing telemetry. The project sought a dedicated, independently deployable store with a typed ingestion contract, explicit identity and conflict handling, relational queries and a narrow read API. The existing shared PostgreSQL 14 server was not selected: coupling extension upgrades, recovery and resources to unrelated services would weaken portability and operational independence.

ADR 0011 therefore introduced a dedicated PostgreSQL 17 / TimescaleDB instance and Go MQTT ingestor, in parallel with the original path. It retained the existing topics and acquisition processes. The subscriber connects to MQTT and a private SQL network; the database has no published SQL port in the reference topology. InfluxDB remained useful as an overlap witness and source of earlier retained history. Parallel ingestion was a migration strategy, not a permanent requirement.

## Native observations and idempotent storage

Separate Grid and Inverter hypertables use one-day observation-time chunks. SQL preserves typed measurement columns, exact source timestamp text, integer nanoseconds, JSONB content, original native payload hash and receive time. JSONB is a semantic representation, not a byte-for-byte copy of the JSON serialization. Grid power columns may be NULL. The stored sign, quality and provenance labels are not normalized by ingestion. Contract validation includes the topic/source relationship and schema; neither a successful parse nor a valid timestamp proves physical truth.

The row identity is the tuple of observation timestamp, source ID and message ID. A duplicate with the same original hash is accepted idempotently; conflicting content under the same identity is quarantined rather than replacing a measurement. Invalid messages also follow the bounded reason/hash quarantine path. The acknowledgement is sent after the transaction commits; a failure before that boundary permits redelivery within the broker's recovery limits. This turns the inevitable duplicate cases into a storage invariant instead of relying on MQTT to deliver each observation once. Quarantine acknowledgement is not measurement acceptance. Database write privileges are restricted to insertion and identity/hash lookup, not general updates or deletes.

## Historical import is not native capture

The SQL-primary cutover required retaining history without inventing original payloads. The history tool froze a bounded InfluxDB export of the two physical sources, in half-open 15-minute batches with a checksum manifest. It excluded the latest asynchronous flush interval, validated source and field identities, and used a protected backup and isolated restore before the production import. Each batch was transactional and a repeat of the same manifest had to insert zero additional rows. Cross-engine numeric reconciliation used absolute and relative tolerances of 1e-10. This was not a distributed snapshot: a final incremental reconciliation was necessary.

Imported rows retain original message IDs, nanoseconds and typed values, but their normalized timestamp text and tagged canonical field-snapshot JSON are not the original MQTT serialization. The schema records `record_origin=influxdb2`; native rows remain `mqtt`. The imported hash belongs to the field snapshot and `received_at` to the import, not to the original MQTT arrival. A subsequent native delivery that conflicts with an imported identity is quarantined; there is no silent promotion. API v1 does not currently expose this origin as a general provenance field. SQL-side inspection is required when the distinction matters.

| Migration gate | Recorded result |
|---|---|
| 037B.1 live overlap | 61 Grid + 2 Inverter points, no mismatches |
| 038A.1 SQL/Flux comparison | 35/35 direct queries, 31 panels |
| 038A.1 history R2 | 440,929 matched; 266,100 missing inserted |
| Repeat history import | Zero additional inserts |
| 038A.2 final catch-up | 6,900 incremental points matched |
| 038A.2 SQL-only runtime | 35/35 Grafana targets, API and native ingestion accepted |

The cutover stopped only the Telegraf service whose active configuration was established to be dedicated to VatioLens, then placed it behind an opt-in profile. The shared broker, InfluxDB and Grafana were not retired. The historical bucket, dashboards and configuration remain available for archive and rollback. Later isolated SQL-only distributions established that neither InfluxDB nor Telegraf is required by the primary deployment. Portability and recovery are separate claims from successful cutover on the reference host.

## Lifecycle and the cost of retaining detail

A one-second Grid source generates 7,776,000 nominal rows in 90 days. The initial sizing sample was WAL-dominated, so extrapolating its allocated bytes per row would not establish steady-state capacity. ADR 0009 proposed raw detail for 90 days, minute history for one year, 15-minute history for five years and indefinite daily estimates. ADR 0015 superseded mandatory expiry: preserve raw data by default and treat those horizons as planning parameters. Actual storage, indexes, WAL, backup headroom and the ability to verify a complete archive matter more than a calendar-based deletion target.

The common lifecycle definitions retain source, schema, quality, sign and record origin, with correlation and acquisition mode for Inverter. Grid rollups retain directional estimates, counts, extrema, coverage and sample weights. Null power has no sample weight. Inverter rollups retain sample statistics, not reconstructed integrals; daily device counters cannot be summed across samples. Subdaily buckets are UTC; daily Grid buckets use the Madrid calendar and account for 23- and 25-hour days. Reported coverage is not automatically corrected for overlaps. Missing intervals stay absent. Aggregation across incompatible provenance groups would erase precisely the information needed to evaluate a result.

| Property | Apache (default) | Community (explicit opt-in) |
|---|---|---|
| Raw contract | Common hypertables | Same |
| Rollups | Ordinary bounded SQL tables | Native continuous aggregates |
| Refresh | Explicit completed-day replacement | Native policy evaluation |
| Columnstore | Not required | Optional optimization |
| Raw expiry | Disabled by default | Disabled by default |

The Community path was evaluated under its distinct TSL terms; it is not a dependency of the default stack. The real-history restore benchmark measured mixed rowstore/columnstore ratios of 3.107:1 for Grid and 2.387:1 for Inverter, rather than extrapolating the higher ratios from repeated synthetic fixtures. These are measurements of the tested datasets and allocation state, not universal compression factors.

The Apache implementation refreshes a completed local day in a repeatable-read transaction with an advisory lock, replacing rather than accumulating rows. Full-row day archives include schema, column list, counts and compressed and uncompressed checksums. Archive exports of different tables are independent snapshots. They supplement, not replace, transaction-consistent logical backups. The isolated lifecycle tests verify late arrivals, repeated restoration and parity. A sealed day blocks refresh, not ordinary ingestion of late messages; a production expiry protocol must reconcile or fence late arrivals. Refreshing a continuous aggregate across expired raw history can lose derived detail. Therefore neither rollup scheduling nor raw expiry is authorized in production; existing API and dashboard history still reads raw tables. Reference backup and monitor scheduling are a separate accepted operational step.

# Read models and visualization

## A bounded API rather than a database proxy

PostgREST exposes a versioned private schema with four read views and three RPCs: latest and history per source, Grid and Inverter bucket functions, and Inverter daily counters. The API accepts GET/HEAD, uses a scoped reader role with short-lived JWTs and has no anonymous role. It preserves nanoseconds as decimal text to avoid JavaScript integer precision loss. History is capped at 1,000 rows per response; bucket RPCs accept 60, 300, 900 or 3,600 seconds, with a maximum seven-day range and a conservative 1,000-bucket guard. Daily RPCs use exclusive local-date end bounds and a maximum 31-day span.

The Grid API bucket means use coverage weighting, whereas the lifecycle rollups retain sample weights for their own defined statistic. These distinct read models must not be compared as if identical under missing or uneven sampling. Directional energy estimates are attributed by observation timestamp rather than split over bucket boundaries. Inverter bucket means are sample means; daily reads return the last observed counters, not guaranteed final totals. The 037B.2 first restored-database gate found a PATCH negative-test failure. The corrected R1 gate restored 3,446 Grid and 111 Inverter rows and rejected four write methods for both sources with HTTP 405, preserving database integrity. The reference runtime checks used read-only requests. Effective SQL grants provide a separate mutation boundary; these tests do not authorize a public API.

## Complementary presentation paths

Grafana reads the SQL store through a restricted datasource for flexible diagnostics and dashboards. The SQL migration checked direct query parity and Grafana targets; the portable SQL profile includes a separate Grid diagnostics dashboard. Grafana is optional, not part of acquisition or persistence. The native Web service adds a purpose-built energy interface over PostgREST without direct SQL access or a frontend runtime dependency. Its embedded HTML, CSS, JavaScript and SVG provide Overview, History and Diagnostics, English/Spanish and light/dark presentation. It performs no physical control.

The Web backend selects fixed upstream requests and retains the signing credential on the server. It caches the two raw latest reads for five seconds and recomputes freshness on every response. Historical and daily caches use 60 seconds; failed sources do not silently substitute readings or reuse an expired success. Refreshes are serialized by key, concurrent handlers capped at 24, upstream connections at four per host, upstream requests at seven seconds and responses at 2 MiB. The browser polls live every five seconds after completion, clears unavailable readings and stops animation on failure or expired snapshots. History uses completed half-open UTC buckets (1h/60s, 24h/300s, 7d/900s), displaying gaps instead of interpolation. Daily history uses the explicit Madrid date contract. Presentation security and physical interpretation are separate from transport correctness.

The bounded 12 December field API gate found 60/60 eligible Grid buckets for one hour, 286/288 for 24 hours and 661/672 for seven days. The corresponding Inverter results were 59/60, 288/288 and 489/672. Grid seven-day presence was 667 buckets; six present buckets were excluded by quality. Missing history and quality exclusions are distinct, and the causes of the historical gaps were not independently reconciled. The Web interface intentionally exposes these limits rather than smoothing them into a visually complete record. The reference deployment remains private and loopback-bound; the security and operational chapters cover the unresolved trust boundaries.

# Security architecture and trust boundaries

## Local ownership is not a security guarantee

Keeping telemetry on equipment controlled by its operator reduces dependency on external services. It does not by itself provide confidentiality, authenticity or availability. Household power traces and equipment identifiers can reveal operational patterns; the system must protect observations, credentials and recovery material as well as running processes. VatioLens is a monitoring platform, not a safety controller. The passive meter receiver and cooperative inverter client have different physical interference risks; neither network authentication nor a valid telemetry envelope proves the accuracy of a physical measurement.

The security model assumes an operator-controlled edge host and server, with separately authorized service identities. A compromised collector can submit plausible but false observations under its own identity. A compromised host administrator or Docker socket can defeat container-level restrictions. The current design does not establish hardware-rooted measurement attestation or an independently certified safety boundary.

| Boundary | Control and purpose | Remaining exposure |
|---|---|---|
| Meter and inverter | Receive-only meter path; bounded cooperative requests | Electrical loading and physical trust |
| Edge to broker | Separate publisher identity and topic scope; TLS candidate | Shared plaintext reference listener |
| Broker to ingestor | Independent subscription and validation | Session displacement; bounded queues |
| Ingestor to SQL | Dedicated writer and validated payload; TLS candidate | Reference plaintext SQL and host trust |
| SQL to read services | Restricted SQL grants and private network | Compromised host and credential leakage |
| Browser to Web | Basic authentication, loopback and SSH profile | Private HTTP, signing authority and egress |
| Backup and recovery | Logical dump verification and encrypted escrow | Independent-media and full-host recovery |

A topic ACL is not a session-isolation policy, a database write grant is not a data-origin proof, and a private bridge is not a firewall against its own administrator. The reference profile must not be presented as already hardened for untrusted networks.

## Explicit transport identity

The shared Go transport implementation supplies a common policy for Grid, Inverter and ingestor MQTT connections. The strict candidate requires an SSL URL with an explicit port, a PEM trust bundle, TLS 1.2 or newer and verification of the DNS name or IP subject alternative name in that URL. A client certificate and private key, if configured, are a pair. It rejects contradictory plaintext/TLS settings rather than downgrading. Native and OCI deployment paths use dedicated certificate locations; only the relevant trust and leaf credentials belong at runtime, never the issuing CA private key.

Strict SQL mode requires a single explicit host, port, user and database. It requires `sslmode=verify-full` and an absolute CA file. The URL policy rejects duplicate, unknown and conflicting transport parameters. The database driver verifies server identity; encrypted-only access and minimum protocol policy require server-side enforcement. SQL client certificates are not part of this candidate. The strict flags are opt-in: compatibility with the deployed plaintext topology does not imply equivalent protection.

The 11 December real TLS lab (038D.1b.2c r1) used isolated, loopback-bound Mosquitto and TimescaleDB images and ephemeral PKI. The Grid CLI and shared Inverter publisher obtained real mTLS PUBACKs; the ingestor used encrypted SQL, and exact telemetry and duplicate replay accounting passed. Eleven negative probes rejected wrong trust or host identity on either transport, missing or foreign MQTT client identity, wrong password, forbidden publication and plaintext/downgrade attempts. This establishes client and server interoperability for the tested configuration, not the physical collectors or the actual reference network.

The subsequent 038D.1b.2d r2 rotation lab exercised overlapping CA bundles, new server identity, retirement of old trust, rollback and forward recovery. The publisher reconnected within the same process; the ingestor was restarted under supervision. Six Grid and six Inverter records were reconciled with zero rejects and duplicate replay checks. Old trust was rejected in the final state. Existing sessions are not automatically forced off when trust files change, and certificate/key replacement is not an atomic two-file operation. A supervised rotation is a staged identity transition, not just copying new PEM files. Uninterrupted physical acquisition was not established.

## Why a dedicated broker was selected

A shared broker with a new encrypted listener looked attractive because it would preserve the existing service and reduce deployment work. The 038D.1b.2l laboratory confirmed mTLS, password and scoped TLS ACL operation while preserving bounded anonymous legacy access. It also exposed legacy read/write access to the telemetry namespace. The next experiment (2m) denied the tested legacy topic reads, writes, wildcards and retained delivery. Nevertheless a legacy client could claim a duplicate MQTT client ID: the broker accepted the connection, returned session-present and displaced the TLS client. Topic confidentiality and session ownership were different security properties.

This negative result changed the architecture rather than merely adding more ACL rules. The 2n two-broker experiment demonstrated independent session spaces: the same client ID remained connected on separate brokers, with cross-broker topic isolation, six exact old queued payloads drained and two new queued payloads recovered. Session state did not transfer. The selected candidate uses an independent TLS-only broker, its own persistence and network, source-specific credentials and no bridge to the shared broker. Existing unrelated services keep their legacy broker. The new design does not establish protection against client impersonation within its own broker; runtime certificate-to-user binding and client policy still need validation.

| Design | Evidence | Disposition |
|---|---|---|
| Shared listener with legacy access | TLS works; legacy telemetry access observed | Rejected as isolation boundary |
| Shared listener with protected ACLs | Topic probes denied; duplicate ID displaced TLS client | Rejected for session isolation |
| Separate brokers | Concurrent same-ID sessions and independent queues | Selected; handover lab passed |

The 2o integral handover initially failed SQL reconciliation after an orderly broker restart. Configuration validation using real persistence storage was identified as a risk. The corrected r1 isolated validation with persistence disabled, a separate storage path and before/after persistence-file checks; four restart witnesses then passed. This supports, but does not independently prove, the suspected upstream configuration-test mechanism. Configuration validation must not touch the live persistence store.

In the corrected experiment two ingestors used independent brokers and encrypted SQL. Both edge spool formats were exercised across outages, including uncertain PUBACK replay, deduplication, forward recovery and rollback guards. The old and new offline queues each reconciled six payloads; the final SQL ledger contained 16 Grid and 16 Inverter records, zero rejected, with zero final pending across four scopes. The other source continued while each source was migrated. These were synthetic payloads and orderly broker restarts with real transport and storage, not a test of electrical acquisition, sudden power loss or a production migration feature.

## Persistence capacity is part of the trust model

An authenticated message that cannot be queued or committed is still missing data. The offline dedicated broker policy (2s) specifies 15-second autosave, up to 100,000 queued messages and 128 MiB queued bytes per client, without offline QoS 0 queuing or configured message expiry. At the nominal combined rate of 31/30 messages per second, the two independent caps give the following conditional bounds for an offline subscriber receiving both streams.

| Accounted bytes/message | Calculated queue duration |
|---|---:|
| 512 or 1,024 | 26.882 h |
| 1,536 | 23.490 h |
| 2,048 | 17.617 h |
| 4,096 | 8.809 h |

The calculation uses the smaller of the message-count and byte-count limits divided by the nominal rate. It does not measure Mosquitto's actual accounting, memory footprint or disk sync timing. A 24-hour objective would require an average accounted message size no greater than approximately 1,503 bytes under these assumptions. Autosave frequency is not a guaranteed crash recovery point. Runtime parse, measured queue occupancy, saturation behavior, memory headroom, monitoring and recovery remain separate gate requirements. Neither publisher PUBACK nor an empty edge queue proves SQL completeness.

## PKI and credential lifecycle

Separate MQTT and SQL CAs were created offline (2k), initially with five leaf certificates and seven distinct keys. A separate broker leaf (2p) extended the runtime set to six. The CA keys remain encrypted and outside runtime mounts. The 13 December escrow test recovered 30 of 30 files byte for byte, used both recovered CAs to sign test leaves, validated all six runtime leaf chains and checked eight independent keys. The certificate monitor passed positive and negative threshold fixtures (90, 30, 7 and 0 days), but periodic integration is not installed. Runtime leaves expire in December 2027 and CAs in December 2031; renewal is an operational dependency.

| Recovery evidence (13 December) | Verified result | Unverified |
|---|---|---|
| PKI encrypted off-host copy | 30/30 files, signing and chains | Live restoration and independent media |
| Web escrow | 2/2 existing secret files | OCI rotation and live restoration |
| SQL credential escrow | 3/3 credentials; actual read-only logins | Monitor/Grafana credentials, password rotation |
| MQTT candidate escrow | 3/3 distinct passwords on two hosts | Actual provisioning and authentication |

A successful encrypted readback establishes recovery of specific material, not recovery of a running installation. Two copies on distinct hosts do not cover simultaneous host loss. Passphrases, private keys, exact site configuration, private evidence and raw telemetry must be excluded from published source and documentation. Encrypted independent-media copies and an isolated restoration exercise are necessary before asserting disaster recovery of credentials.

## Read-side security and the issuer boundary

The SQL ingestor has narrow writer grants; PostgREST uses a dedicated authenticator and a restricted reader role, no anonymous role and a bounded read-only contract. The Web backend has no direct SQL connection, uses fixed upstream routes and holds the HS256 signing key to generate short-lived reader JWTs. Browser credentials are separate Basic authentication credentials. This means the Web backend is a trusted issuer, not a token-only client: possession of the shared symmetric signing key allows token creation. Short expiry limits a stolen token, not a stolen signing key. An independent issuer and narrower service authority would be a different security design.

The bounded reference Web review found loopback-only binding, dedicated access-bridge membership, non-root UID/GID, zero capabilities, NoNewPrivs, read-only configuration, kernel limits, file-secret metadata, route authentication, parameter bounds and security headers in place. SQL catalogue checks covered three roles, four views and four reader functions. Secret files were outside current backup bind roots, not independently excluded from all historical backups. The access bridge still permits egress; HTTP inside the private path is not transport encryption. A strict CSP and successful browser checks do not establish public-service hardening.

The native Web rotation laboratory used the exact qualified AMD64 binary and real isolated PostgREST and TimescaleDB. It exercised Basic credential rotation with restart, role/audience/expiry and write boundaries, API-first and Web-first mismatch, rollback and forward recovery, corrupt backup rejection and missing-secret failure. Rollback to an old JWT key revalidated a still-unexpired old token: availability recovery is not revocation. Suspected compromise requires forward recovery to a fresh independent key rather than restoring the compromised authority. Actual OCI rotation, database password rotation and unattended recovery remain open.

The proposed first-release reference profile is private loopback access through SSH. It is not an approved public reverse-proxy profile. Shared signing authority, internal HTTP and access-bridge egress require explicit residual-risk disposition; direct public exposure is not authorized.

# Operational resilience and recovery

## Observe the service, not just the process

An online process, successful MQTT connection or live HTTP endpoint is insufficient evidence of measurement availability. Health must follow acquisition time, source quality, persistence and SQL freshness independently. The reference thresholds are 30 seconds for Grid and 120 seconds for Inverter. They are operational alarms rather than measurement-accuracy claims. Source-specific failure requires source-specific diagnosis; a common outage can affect both sources downstream even when acquisition continues.

The native Grid service manages lifecycle and is not a crash supervisor. The rootless Inverter OCI profile uses a bounded on-failure restart policy (five retries). The four observed old Inverter exits and the controlled 13 December correction show why restart alone is not a qualification of continuous acquisition. Preserve terminal counters and failure reasons, distinguish process generations and reconcile SQL observations. Do not start a competing collector merely to diagnose a stopped instance. The corrected Inverter has its own new soak; the original Grid observation continues independently.

The reference server has scheduled SQL checks and logical backups. Host systemd services have administrative Docker authority; the check uses a restricted SQL monitor role, not a least-privilege host identity. Root-owned installed code, protected state, isolated execution and fixed paths reduce accidental privilege exposure. A one-minute check cadence and hourly backup tick are monotonic schedules; a new snapshot is due after 24 hours, with checksum validation of the latest bundle at the hourly tick. Corruption fails closed. The 8 GiB minimum free-space floor is not a sizing guarantee. There is no automatic backup pruning, raw expiry or production rollup schedule. Fresh status and successful timers do not certify alert delivery, reboot recovery or restoration.

## Logical backup versus disaster recovery

A live filesystem copy of PostgreSQL data is not a transaction-consistent logical backup. VatioLens preserves logical dumps with manifests and verified checksums, and separately protects credential and configuration state. Recovery requires compatible PostgreSQL/TimescaleDB support, extension restore hooks, roles and migration state. Day archives and rollups address history lifecycle rather than replacing an instance backup. An isolated restore verifies that the dump is usable without risking the running database; it must not be performed over production as an acceptance test.

The 12 December NAS recovery gate used a Duplicati-restored backup with operator attestation of remote-only restoration (not independently instrumented). The source and NFS read-only checks, manifest size and SHA-256, exact TimescaleDB image and isolated clone checks passed. The clone had no network, published ports or bind mounts. The restoration was verified using row fingerprints and restricted reader SQL views. HTTP and JWT validation were not included.

| NAS restore evidence | Observed result |
|---|---:|
| Logical dump size | 130,507,380 bytes |
| Grid records / represented days | 706,068 / 9 |
| Inverter records / represented days | 12,081 / 6 |
| Total restored rows | 718,149 |
| PostgreSQL restore time | 52.021 s |
| Isolated DB drill time | 80.971 s |
| Snapshot age at verification | 54,127 s |
| Reference service identities unchanged | 7/7 |

The isolated drill excludes Duplicati transfer and cleanup. Snapshot age is a property of that backup at the verification instant, not a measured loss window. Neither the 52-second restore nor the 81-second drill is a certified RTO. Full-host recovery would also require operating system and runtime setup, network and configuration recovery, correct secret material, collector and spool recovery, live freshness and read-side acceptance. Off-host escrow is complementary evidence, not proof that the entire system can be restored. The previous InfluxDB history requires its own compatible recovery path.

## A reversible transport transition

The reference installation still uses the shared plaintext MQTT listener and existing plaintext SQL clients. The dedicated TLS design is implemented and qualified in isolated experiments; the offline candidate is not deployed. The corrected Inverter source supersedes the earlier candidate build, so the complete artifact manifest must be refreshed before staging. The revised migration is a series of independently approved gates, not a single irreversible replacement.

| Gate | Engineering objective |
|---|---|
| G0 | Complete field observation and latency review; refresh topology, recovery, storage, clock, firewall and explicit approval |
| G1 | Add dedicated broker and SQL TLS; validate actual endpoints, identity and capacity without changing unrelated clients |
| G2 | Move legacy ingestor SQL to verify-full while preserving its MQTT session; narrow writer HBA only after verification |
| G3 | Start second ingestor on independent broker and establish exact SQL accounting |
| G4 | Drain and reconcile Grid, preserve old namespace, switch and observe both sources |
| G5 | Repeat for Inverter subject to field acceptance; measure acquisition gap |
| G6 | Reconcile old sessions and SQL, retire only legacy VatioLens ingestor after approval; post-migration soak |

Transport address is part of spool identity together with topic and client ID. A change from TCP to SSL requires a new namespace even for the same physical source. Pending or uncertain old records block the forward move; pending new records block rollback. Stop the intended writer, require terminal accounting, retain its state and reconcile committed observations separately from broker acknowledgements. Rollback must preserve new data and original state; neither namespace should be edited or deleted to force a transition. Shared service retirement and broad plaintext SQL denial are outside these gates. The dedicated broker does not migrate other consumers, including operational monitor and backup clients; the monitor remains loopback plaintext SQL and the backup defaults to a container-local socket, with effective backup environment not fully inspected.

## Evidence, authority and release limits

As of 13 December, G0 remains NO-GO. The physical sign witnesses, historical spool latency investigation, updated Inverter soak, actual broker credential binding and persistence probes, certificate scheduling, residual Web security acceptance and independent-media recovery are not completed. No production transport cutover is implied by passing the security laboratories. A separate maintenance authorization and a post-migration observation period are required. No claim is made for power-loss durability, storage endurance, autonomous disaster recovery or certified RPO/RTO. The Administrator Guide will translate the accepted design into installation and maintenance procedures; this Reference Manual records the reasons for the design and the boundaries of its evidence.

# Experimental evaluation

## Evaluation design and reproducibility

The evaluation asks whether the observation path behaves as specified within a declared workload, whether the records reconcile after controlled failures, and which resource or operational limits still prevent a stronger claim. The unit of acceptance is a named test profile, not the application as a whole. A synthetic publisher provides repeatable data without assuming that the physical acquisition rate can be increased. Field observation provides realistic timing and equipment behavior but does not permit the same control over inputs and faults.

The 038D.3 performance battery uses the real Go publication and spool engines, Mosquitto with TLS, the Go ingestor and PostgreSQL with server identity verification. PostgREST is authenticated and bound to loopback. It runs in isolated rootless Podman on an AMD64 host with eight logical CPUs and approximately 31.3 GiB RAM. It does not use a production endpoint. The original run exercises a ten-minute sustained profile and a broker-offline backlog; a separate r1 run supplements resource measurement. Exact source trees, image digests, script hashes and report hashes are retained in the performance ledger. Reproduction requires the historical source and workload, not simply the latest executable.

The measured SQL-verified rate includes reconciliation time. It is not the reciprocal of single-row transaction latency. A successful HTTP request, a reconciled SQL row, a publisher acknowledgement and a physically acquired observation remain separate measurements. Rates must be read with their duration and workload, and process percentiles must not be interpreted as pooled distributions.

## Ingestion and backlog throughput

| Offered profile | Original rows | Verified rows/s | r1 rows/s |
|---|---:|---:|---:|
| Two publishers, 10/s | 200 | 9.917 | 9.904 |
| Four publishers, 20/s | 12,000 | 19.970 | 19.912 |
| Backlog drain, 40/s | 2,000 | 39.553 | 36.567 |
| Eight publishers, 80/s | 2,400 | 77.941 | 78.740 |

The original battery reconciled 16,600 exact records and the r1 battery 4,000, in both cases equally divided between Grid and Inverter and with zero rejected records. Workers finished without pending messages or retries. The original 20/s profile lasted 600 seconds; the original 80/s profile lasted approximately 30 seconds. At the latter rate, the worst individual publisher p95, p99 and maximum send latency were 2.238, 6.022 and 115.303 ms respectively. These results establish successful operation at the offered profiles, not maximum sustainable capacity.

For context, the nominal reference cadence of one Grid observation per second and one Inverter observation every 30 seconds produces approximately 1.033 observations/s. The original 20/s laboratory result is about 19.3 times this nominal rate. This ratio is descriptive, not a capacity or headroom guarantee: physical acquisition, host storage, traffic mix, long-running compaction and concurrent readers can change the limiting resource.

In the original broker-offline phase each source persisted 1,000 observations. Grid used the Segment queue and Inverter the File queue. Both recovered their full ordered sequences through real PUBACKs and exact SQL reconciliation. Total recovery, including SQL verification and configured pacing, took 50.565 s.

| Offline persistence metric | Grid Segment | Inverter File |
|---|---:|---:|
| Elapsed time (s) | 0.825 | 1.241 |
| p95 (ms) | 1.379 | 1.790 |
| p99 (ms) | 1.791 | 2.058 |
| Maximum (ms) | 6.886 | 6.775 |
| Allocated bytes | 679,936 | 4,100,096 |

The allocation difference is substantial, but the payload families differ. This is not a controlled comparison of storage backends or a measurement of SD-card wear. It complements, rather than replaces, the earlier same-workload queue-format experiment.

## Resource measurement and rejected evidence

The initial container resource samples were rejected because they reported impossible CPU values and zero memory or PID counts for active services. The original functional and independently measured ingestor results remain valid. Rather than silently retaining suspect numbers, r1 matches host PIDs and process start times and derives CPU use from process counters. RSS is the sum of sampled process resident sets, which may count shared pages more than once. These numbers are not cgroup memory, total host cost or peak sizing requirements.

| Service | CPU at 80/s (%) | RSS (MiB) | CPU during HTTP (%) |
|---|---:|---:|---:|
| Mosquitto | 1.67 | 9.45 | 0.00 |
| TimescaleDB | 17.92 | 253.05 | 34.02 |
| Go ingestor | 7.01 | 15.77 | 0.00 |
| PostgREST | 0.11 | 58.98 | 12.72 |

CPU percentages are relative to one logical CPU. The 80/s profile provides nine samples per service over approximately 28 seconds; the separate active HTTP profile provides six samples and five intervals. The original ingestor peak RSS during the 600-second profile was 16.43 MiB. The r1 offline persistence phase was too short to produce adequate resource intervals, and I/O and cgroup memory under load remain unqualified. A sampled zero CPU value does not mean a process consumes no resources.

The reference field baseline is a different experiment: three brief read-only samples per component, with unchanged runtime identities. On the four-CPU ARM64 edge, Grid used 1.30% of one CPU and a maximum RSS of 11.68 MiB; Inverter recorded 0.00% sampled CPU and 8.09 MiB maximum RSS. On the reference AMD64 server, the sampled maximum Docker memory values were 4.895 MiB for MQTT, 220.5 MiB for SQL, 10.58 MiB for the ingestor, 15.96 MiB for PostgREST and 207.7 MiB for Grafana. The server had 5.51 GiB available RAM but 99.60% swap occupancy; active swapping was not measured. These observations cannot establish a minimum viable host or a peak memory budget.

## Read-side and mixed-load behavior

The original API test used a dataset of 14,200 rows before the read tests, with 40 requests in each concurrency profile. It exercised latest Grid and Inverter observations, limited Grid history and Grid buckets. The r1 paced profile is a separate measurement using a smaller dataset; it obtained 1,741 successful responses in 20.104 seconds with eight clients and a 50 ms delay per client between requests.

| Concurrent clients | Original requests/s | Original p95 (ms) |
|---|---:|---:|
| 1 | 46.68 | 28.75 |
| 4 | 141.29 | 40.97 |
| 8 | 181.09 | 51.76 |

Ten measurements per SQL query gave p95 values of 5.279 ms for Grid latest, 4.813 ms for Inverter latest, 12.914 ms for Grid daily and 20.669 ms for Inverter daily. The SQL measurements do not measure dashboard rendering. The small API samples do not characterize tail distributions, multi-year queries or mixed-load performance.

The 038F.3 r4 integration laboratory separately exercised the actual Web OCI binary against real authenticated PostgREST while four synthetic publishers offered 20 msg/s. During 60.710 seconds, eight HTTP clients made 2,133 requests (35.134/s), including 427 active live responses. HTTP p50, p95 and maximum were 1.346, 11.495 and 93.561 ms, with caching enabled. The mixed phase reconciled 1,200 records; the complete integration dataset reconciled 1,464 with zero rejects. Web process mean CPU was 1.0215% of one core and peak observed RSS 14,432 KiB. This is a bounded cached mixed-load result, not a maximum throughput or uncached latency claim.

The field API and separate browser checks add real presentation evidence: Overview, automatic refresh, three history ranges, Diagnostics, translation, theme and narrow views were exercised. Strict CSP was preserved by correcting the synthetic test harness rather than loosening application policy. The production browser check did not inject a source outage. Functional visual acceptance is not a usability study or a complete accessibility audit.

## Storage sizing as a model

At nominal cadence the reference workload generates 86,400 Grid and 2,880 Inverter observations per day, or 89,280 in total. The original laboratory recorded 1,596.95 bytes of combined relation allocation per row, including indexes, and r1 recorded 1,660.93. Applied linearly to nominal cadence, these give approximately 142.6--148.3 MB/day or 4.28--4.45 GB over 30 days (decimal units). This illustration assumes no expiry, compression or downsampling. It is not a measured growth curve: the synthetic source mix differs from the field, allocation changes with chunks and indexes, and WAL, database overhead, backups and free-space policy require separate provision.

The field reference database occupied approximately 1.048 GB at the baseline sample. Both edge spools share one filesystem with 13.94 GiB available out of 50.28 GiB total; these figures must not be added as independent capacities. No observed allocation metric establishes the storage device's physical write amplification or endurance.

## Field continuity and the evidence cutoff

The common SQL window from 11 December 17:27 to 13 December 09:40 UTC covers 40 h 13 min. It is an interim observation, before the controlled Inverter update. The nominal counts are based on configured cadence, not a count of physical samples known to exist.

| Metric | Grid | Inverter |
|---|---:|---:|
| Observed / nominal | 144,780 / 144,780 | 4,556 / 4,826 |
| Nominal coverage (%) | 100.00 | 94.41 |
| Maximum gap (s) | 1 | 300.014 |
| Gaps above 65 s | 0 | 110 |
| Receive-delay p95 (s) | 3.640 | 3.594 |

Grid observations were valid, and Inverter observations experimental; no rows were rejected. Four old Inverter processes exited with a strict initial-pattern mismatch and restarted automatically. Their immediate failure reason is known, but the physical origin of the rejected frames remains unproven. A separate bounded recovery correction was deployed at 10:40:13 UTC on 13 December. The 180.261 s acquisition gap during the switch must remain visible; it is not evidence that previously persisted messages were lost. The Grid path was not interrupted, and 313 consecutive Grid records were observed during the switch window.

The edge instrumentation windows differ from the SQL window. Grid recorded 145,079 successful persistence attempts, including 442 at or above 200 ms and 30 above one second. Inverter recorded 4,555, including 20 at or above 200 ms and 11 above one second. Maximum observed latency reached 2,688.716 ms and 1,968.415 ms respectively, despite final pending counts of zero. Coincident slow events motivate investigating shared I/O or scheduling, but do not prove either cause. Do not equate these edge counts with the SQL row totals or interpret nominal shortfall as loss of an acquired observation.

The new Inverter generation had only four SQL observations at initial acceptance, with a maximum gap of 30.000438 s. Its separate 48-hour soak and the continuing Grid soak are not complete at the evidence cutoff. The later results must be incorporated as a new dated evidence record rather than retroactively changing this one.

# Portability and application scenarios

## Portability is a matrix, not a binary property

The project separates a reproducible server profile from hardware-dependent collectors. The reference edge uses native ARM64 Grid and rootless OCI Inverter; the reference server uses AMD64 Docker. The 038B series validated isolated minimal and observability Compose profiles, repeat bootstrap, recreation and 35 Grafana targets, then rootless AMD64 OCI and ARM64 cross-builds. 038B.3b added native/OCI ARM64 offline execution for all three binaries, an external ingestor and both SQL dashboards (51 targets in each of two isolated environments). The offline tests do not establish physical meter behavior on every host.

The later native ARM64 Web test on CRUX-ARM used an isolated rootless VFS store, corrected subordinate ID ranges, a synthetic authenticated API and a functional no-cgroups profile. Runtime user, read-only root, assets, live projection, history, daily counters and query boundaries passed. Actual ARM64 PostgREST integration and cgroup enforcement were not tested. No complete clean-host ARM64 server acceptance is claimed. Cross-compilation, executing a binary on its target, running its OCI image and integrating it with real services are different portability gates.

## Choosing an appropriate application

| Scenario | Potential contribution | Qualification condition |
|---|---|---|
| Connected home | Independent observation alongside existing automation | Verify actual hardware and non-interference |
| Local solar and battery monitoring | Historical context and quality-aware energy flow | Confirm physical signs and source semantics |
| Intermittent WAN | Local storage and independent presentation | Demonstrate controlled disconnected operation |
| Remote installation | Local buffering and later delivery | Size queues, test recovery and unattended restart |
| Research and integration | Replayable contracts and explicit provenance | Retain evidence and validate new source adapters |

These are deployment hypotheses and selection criteria, not additional certified profiles. A remote system needs independent supervision and recovery access. A multi-site installation would need explicit identity, tenant isolation, time synchronization, capacity and network-failure design beyond the current single-reference topology. VatioLens complements automation; it is not a protective controller or an alternative to approved metering for billing.

# Conclusions and remaining research

## What the evidence establishes

The project demonstrates a separately operated monitoring path using an existing meter conversation, a bounded cooperative inverter protocol, durable local publication, SQL-primary ingestion and independent presentation. The passive and cooperative acquisition designs have different risks and must retain their own acceptance criteria. The architecture has evolved through rejected alternatives, replay, controlled failures, real service integration and field observation, rather than through an assumption that all components provide identical guarantees.

The most important result is the separation of evidence boundaries. A CRC-valid frame is not metrology certification; a correlated response is not a universal coexistence guarantee; local persistence is not SQL durability; a successful API response is not a complete energy balance; and a reproducible PDF is not production acceptance. The reference implementation is useful precisely because it exposes those distinctions instead of hiding them.

## Remaining research and release gates

| Area | Next evidence required |
|---|---|
| Physical acquisition | Independent sign and balance witness; receiver loading; broader equipment profiles |
| Continuity | Separate Grid and corrected Inverter soaks; root cause of latency tails; reboot and WAN test |
| Storage | Power-loss behavior, flash endurance, long-run mixed workload and retention acceptance |
| Transport | Runtime credential binding, actual queue capacity, persistence and supervised G0--G6 cutover |
| Security | Residual Web risk disposition, installed expiry checks, OCI secret lifecycle and public access review |
| Recovery | Independent-media recovery and complete host restoration with defined RPO/RTO |
| Portability | Clean-host acceptance and actual ARM64 server integration |
| Distribution | License, private-history review, public toolchain and final publication gates |

The documentation engine is a separately qualified part of the project. Its immutable 458-package toolchain produced four byte-identical manuals, manifests and checksum lists in a local build and Gitea CI for commit 7546e2c. A cold-runner pull and indefinite reconstruction of the builder remain unqualified. That evidence applies to the tested revision and toolchain, not to all later document revisions.

The Reference Manual establishes the technical and experimental narrative. The User Guide will explain interpretation and normal use; the Administrator Guide will translate the qualified profiles into installation, operation and recovery procedures; the Developer Guide will specify the code, interfaces and extension contracts. Later cross-document and visual acceptance must check that these separate audiences receive consistent claims. The current content is an editorial draft, not a release authorization.

# Evidence boundary

The current-status ledger distinguishes implemented, deployed and qualified features. The ongoing field soak, physical validation and supervised transport migration are not certified by this document build. This draft makes no claim of industrial or multi-site qualification.

## Source records and evidence index

The following identifiers refer to versioned records in the repository. Their full history and evidence identifiers are retained in the source documentation.

| Record | Supports |
|---|---|
| ADR 0001--0003, 0008 | Local-first, passive acquisition, receiver isolation and collector choice |
| Requirements and hardware | Design requirements, reference equipment and open electrical gates |
| Research 007 and 009 | Capture setup, observed profile, counts and timing limitations |
| Research 010 | Alternative source review and independent implementation decision |
| Research 012, 013, 027 | Live acquisition, aggregation and native runtime evolution |
| Research 035, 035C8, 035D, 035E and ADR 0010 | Solarman core, coexistence, replay and runtime evidence |
| Inverter resilience and current status | Typed recovery, controlled rollout and open soak |
| Web energy (038F.1), telemetry and architecture | Candidate sign evidence, quality and temporal gates |
| Current status and architecture | Current deployment versus historical experiments |
| Research 014, ADR 0004, edge spool and validation | MQTT, durable formats, replay boundaries and field latency |
| ADR 0011, 0014, history and cutover | SQL storage, migration, parity and preserved legacy path |
| ADR 0009, 0015 and SQL lifecycle records | Retention evolution, edition choice, rollups and archive limits |
| ADR 0012, API, Web UI and Web qualification | Read contracts, presentation architecture and bounded field results |
| Security, transport TLS and migration (038D.1b.2c/d) | Transport identity, negative probes and rotation |
| Dedicated transport checkpoint (038D.1b.2l--q) | Rejected shared listener, separate broker and exact handover |
| Current status (038D.1b.2r--t) | PKI and credential escrow, persistence policy and open gates |
| Field acceptance, Web qualification and operations | Bounded security review, NAS restore, monitoring and recovery |
| Performance (038D.3) | Workload rates, resource method, storage model and evidence custody |
| Validation (038B.1--3b), standalone demo and field acceptance | Portability and native ARM64 boundaries |
| Web qualification (038F.3), field acceptance | Cached mixed-load and browser tests |
| Current status and inverter resilience (038D.2) | Dated field continuity and corrected generation |
| Manuals README and ADR 0013 | Source-driven documentation and locked CI reproducibility |

## Technical references and reading notes

The repository reference register (docs/references.md) identifies the Eastron SDM230 Modbus protocol, Waveshare USB TO RS485/422 documentation, the eastron-modbus-wiretap and MBMD projects, and the Home Assistant Solarman integration. The register identifies candidate references rather than a fully revision-pinned external bibliography. The wiretap and MBMD projects were reviewed as alternatives or background, not asserted to be code dependencies of the passive collector. The exact installed hardware revision and the applicable upstream document revision must be confirmed before treating a vendor statement as experimental evidence.

The protocol observations, implementation decisions and quantitative claims in this manual are attributed to the numbered VatioLens records indexed above. The performance ledger, current-status ledger and individual qualification records preserve evidence filenames and hashes where available. Raw captures, household traces and recovery material remain operator-held; public distribution of evidence must be explicitly reviewed. The 14 December 2026 reference review checked three upstream repository pages. The wiretap targets SDM630 and Deye; the cited Solarman repository is archived. Manufacturer document revisions and historical upstream revisions remain unverified. The reference register records these limits.

The custody inventory matched seven scripts and five original reports against their recorded hashes. Thirty-six reports were not located, and two search errors limit the inventory. Selected energy and field-history metrics were contrasted with recovered reports. Other claims remain attributable to their versioned records unless individually reviewed against primary evidence. Hash equality establishes artifact identity, not independent physical certification. Publication privacy review remains pending.

# Optional grid energy analysis

The optional SQL energy cache separates analytical processing from acquisition. Raw telemetry is authoritative; derived daily rows and live snapshots are rebuildable. Selective invalidation and revision checks reconcile late observations. Aggregates are keyed by source, timezone and day; the dashboard currently uses Europe/Madrid. The scheduler bounds background work, but does not isolate database resources. The extension requires the existing SQL schema and is compatible with the Apache edition in the reference deployment.
