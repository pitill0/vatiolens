# Executive summary

Status as of 13 December 2026. Historical experiments below are retained with their original scope; the current reference is SQL-primary, with durable edge publication and a private Web frontend. The dedicated MQTT TLS candidate is prepared but not deployed. This interim technical report is not the final four-document publication.

VatioLens is a local-first energy observability project that collects, processes, transports and visualizes electrical telemetry without requiring a vendor-hosted acquisition service. The reference installation observes the existing Modbus RTU exchange between a hybrid inverter and a grid meter rather than introducing a second master. A physically receive-only tap feeds a small Linux edge computer; a native Go collector publishes aggregated measurements to a self-hosted MQTT and analytics stack.

By 3 December 2026, the reference installation has demonstrated passive functional reception, repeatable offline decoding, live ARM64 acquisition, signed power aggregation, MQTT publication, database persistence and a working Grafana dashboard. A single-process collector has replaced the initial experimental multi-process supervisor and is running as an unprivileged CRUX service. Native package build and an OCI image build have been demonstrated; an isolated AMD64 standalone Compose deployment has passed installation, persistence and recreation tests. A deterministic synthetic engine has passed realtime and historical ingestion tests.

An early grid end-to-end experiment acquired 2,686 measurements in five minutes and produced 300 windows. All 300 were acknowledged by MQTT and all 4,800 stored field values were independently reconciled against the source aggregates and their message identifiers. This is a functional experimental milestone, not a certification of electrical safety, metering accuracy, long-term availability or WAN independence.

The 6 December reference acceptance extends this work to a separate cooperative inverter collector, independent TimescaleDB ingestion and authenticated read-only PostgREST. A real logical SQL backup was restored in isolation. Both storage paths remained fresh at those sampled gates. The 8 December cutover made SQL primary; later durable spool deployment, bounded performance, NAS restore, private Web and TLS preparation extended the system. The 13 December Inverter correction passed initial field acceptance; the independent Grid and Inverter soaks continue. These are bounded results, not a production safety or availability certification.

# Motivation and scope

Energy monitoring should remain under the operator's control. Vendor telemetry services may introduce external dependencies, opaque data retention and limits on access to high-resolution measurements. VatioLens explores an alternative in which acquisition, transport, storage and presentation are independently replaceable and operate on local infrastructure.

The initial objective is to observe grid exchange at the installed meter. Solar generation, battery state and total household load are separate quantities and cannot be inferred uniquely from that measurement. The project is monitoring-only: active inverter control, register writes, protection functions and billing-grade metrology are outside the current scope.

Design principles established in the architectural decision records (ADRs 0001–0008) are local-first operation, passive acquisition, receiver isolation, MQTT interoperability, portable deployment, documentation as code, support for multiple sources and an independent collector implementation.

# Reference installation and hardware

| Component | Role |
|---|---|
| Deye SUN-5K-SG03LP1-EU | Existing inverter and Modbus master |
| Eastron SDM230-Modbus | Existing grid meter and Modbus slave |
| Waveshare USB TO RS485/422 | Separate receive pair used for the tap |
| Orange Pi Zero 3 | PoE-powered ARM64 edge node; CRUX-ARM |
| Local server | Shared Mosquitto, Go ingestor, dedicated TimescaleDB, Grafana SQL, PostgREST and private Web |
| Legacy path | Telegraf and InfluxDB retained for archive and rollback |

## Receiver selection and topology

An initial CP2104/MAX485ESA candidate measured approximately 122 ohms between A and B on the bench. Isolation and physical transmit inhibition were not established; it was not selected for the operational tap. The Waveshare receiver uses its separate RA/RB pair, with TA/TB disconnected. Experiment 007 reports an approximately 80 cm twisted-pair tap on the existing approximately 10 m inverter–meter link. PE was left unconnected in the recorded arrangement. The receiver is USB-connected through an FT232R interface.

Unpowered RA/RB resistance was approximately 9.41 kohm; no 120 ohm termination was detected on that pair. These DC measurements do not establish powered input impedance, common-mode behavior or isolation certification. Functional bench reception was omitted. The reference wiring is an experimental record, not general installation instructions. Electrical work near mains requires qualified handling and verification against the exact hardware documentation. Never inject test traffic into an operational control bus.

## Acquisition boundary

The collector opens the serial device read-only and requests exclusive tty access. The existing inverter remains the only intended master. The physical disconnection of the transmit pair is an independent protective measure; software read-only operation alone is not a substitute. The measured profile is 9600 baud, 8N1. USB delivery timestamps describe userspace reception rather than individual on-wire frame boundaries.

# Protocol investigation and implementation

## Observed register profile

The first two raw captures observed one repeated request: `01 04 00 0c 00 06 b0 0b`. It addresses slave 1, function 04 (read input registers), six registers starting at offset 12. The expected response contains twelve data bytes. A complete observed request/response pair is 25 bytes (8-byte request and 17-byte response).

| Offset | Interpretation in this project |
|---|---|
| 0x000C | Active power, signed W, big-endian float32 |
| 0x000E | Raw float32; zero in initial captures; uninterpreted |
| 0x0010 | Raw float32; zero in initial captures; uninterpreted |

Only registers actually requested by the existing master can be recovered. The physical meaning of positive and negative power is not yet verified by a controlled comparison with the inverter.

## Initial experimental results

| Metric | Capture 007 | Capture 009 |
|---|---:|---:|
| Duration (s) | 30 | 600 |
| Bytes received | 6,702 | 134,227 |
| USB chunks | 831 | 16,590 |
| Complete transactions | 268 | 5,369 |
| Valid frames | 536 | 10,738 |
| Leading discarded bytes | 2 | 2 |
| Minimum power (W) | 9.342 | -43.222 |
| Maximum power (W) | 98.298 | 169.020 |
| Arithmetic mean (W) | 57.825 | 60.483 |
| Approximate response rate (Hz) | 8.945 | 8.949 |

The edge clock was incorrect during 007 (1970). Relative timing remains useful; the clock was corrected before 009. Together these experiments provide 5,637 complete transactions for regression. The absence of invalid candidates in these captures does not prove that no errors ever occurred on the bus.

## Choice of collector implementation

Experiment 010 reviewed `eastron-modbus-wiretap` at revision `8fad18d`. The reviewed source supports active transmission and an optional automaster, uses a different meter profile, and contains timing assumptions unsuitable for USB-delivered chunks. The project selected an independent Go implementation rather than adopting it. No upstream source was copied according to the research log. MBMD was considered as an active acquisition tool, not as the passive collector.

The fixed-profile decoder validates CRCs, response length and finite floating-point values; it scans for the known request, preserves partial transactions across reads and recovers after noise or corruption. Tests cover known CRCs, all split positions, recovery, nonfinite values, noise, partial input and multiple transactions. The implementation is intentionally not a general-purpose Modbus analyzer.

## Live acquisition

Experiment 012 added Linux serial acquisition with reconnect on open/read failure or ten seconds of inactivity, a one-second retry delay, a new decoder per connection and session-relative offsets. UTC and monotonic elapsed timestamps accompany observations. SIGINT and SIGTERM stop acquisition. Pseudoterminal tests exercised fragmentation, reconnect and termination; a separate 60-second ARM64 field run produced 537 measurements.

\newpage

# System architecture

The acquisition and server layers have independent lifecycles. The original grid-only operational path was:

\begin{center}
\begin{tikzpicture}[font=\sffamily\small, every node/.style={align=center}, box/.style={draw=VLGold,rounded corners=3pt,minimum height=9mm,fill=VLSolar!9,inner sep=5pt}, >=stealth]
\node[box] (inv) at (-3,0) {Deye inverter};
\node[box] (meter) at (3,0) {Eastron meter};
\draw[<->,thick,VLInk] (inv) -- node[above]{Modbus RTU} (meter);
\node[box] (rx) at (0,-1.4) {RX-only observer};
\draw[->,VLGold,thick] (0,0) -- (rx);
\node[box,text width=8cm] (edge) at (0,-2.8) {Linux edge collector\\Decode $\rightarrow$ aggregate $\rightarrow$ bounded MQTT queue};
\draw[->,VLGold,thick] (rx) -- (edge);
\node[box,text width=10cm] (server) at (0,-4.5) {Mosquitto $\rightarrow$ Telegraf $\rightarrow$ InfluxDB 2 $\rightarrow$ Grafana};
\draw[->,VLGold,thick] (edge) -- node[right]{MQTT QoS 1} (server);
\end{tikzpicture}

\small\textit{Figure: Historical grid-only data path; the observer does not act as a Modbus master.}
\end{center}

The edge layer processes the original high-frequency samples but publishes one aggregate per second by default. Storage and visualization do not need direct access to the serial bus. The subsequently implemented inverter source uses a separate cooperative network acquisition path and explicit provenance; the figure above records the earlier grid-only architecture.

## Runtime evolution

The initial implementation exposed independent `replay`, `live`, `aggregate` and `publish` commands. A temporary Python supervisor managed three Go processes in a pipeline. Experiment 024 validated service start, shutdown and queue draining, but this was unnecessarily complex for the target CRUX environment.

Experiment 027 introduced `run`, combining acquisition, aggregation and asynchronous publication in one Go process. The independent diagnostic commands remain available. A synthetic equivalence test compared the integrated and piped paths for 30 samples and three windows; real capture replays and PTY tests passed. Experiment 028 validated the integrated runtime on ARM64 using CRUX `start-stop-daemon`, with an unprivileged user and serial-access group. A controlled stop produced 149 measurements, 17 aggregate windows and 17 broker acknowledgements, with no reported drops, retries or unconfirmed messages. The service was restarted and left running. Boot after a physical reboot has not yet been demonstrated.

# Measurement and aggregation model

The default window duration is one second. Every decoded sample contributes to the sample count, arithmetic mean, minimum, maximum and last value of its window. Energy is estimated using linear interpolation between consecutive samples, with integration on monotonic elapsed time. The integration interval is split at window boundaries and at a zero crossing. Positive and negative energy estimates are nonnegative magnitudes, retained separately:

$$E_+ = \frac{1}{3600}\int_{\mathcal C}\max(P(t),0)\,dt,\qquad E_- = \frac{1}{3600}\int_{\mathcal C}\max(-P(t),0)\,dt.$$

Power is expressed in watts, time in seconds and energy in watt-hours. The covered set $\mathcal C$ excludes intervals across acquisition sessions and gaps exceeding the configurable threshold (500 ms by default). Equal timestamps add no integrated energy. There is no extrapolation beyond observed samples. Entirely empty uncovered windows are omitted. Startup, shutdown and insufficiently covered windows are marked partial. Arithmetic sample means are not time-weighted means.

UTC window-end timestamps are projected from the first observed UTC timestamp and monotonic elapsed time; wall-clock corrections during a run are not reflected. Coverage is the integrated duration divided by the nominal window duration. The absence of a stored window is not a zero-power measurement. Output is driven by later samples or stream closure, not by an independent heartbeat during silence.

| Contract element | Meaning |
|---|---|
| `schema_version`, `source_id` | Version and source identity |
| `timestamp_utc` | Projected UTC window-end time |
| `window_start_elapsed_s`, `window_end_elapsed_s` | Monotonic boundaries |
| `sample_count`, `power_mean_w`, `power_min_w`, `power_max_w`, `power_last_w` | Sample statistics |
| `positive_energy_estimate_wh`, `negative_energy_estimate_wh` | Estimated directional magnitudes |
| `coverage_s`, `coverage_fraction`, `quality`, `discontinuities` | Coverage and diagnostics |
| `sign_convention` | Currently unverified |
| `message_id` | SHA-256 of serialized aggregate, added at publication |

These estimates do not replace the meter's cumulative energy counters. The current measurements cannot establish the complete energy balance of the installation.

# Transport, persistence and visualization

## MQTT

Experiment 014 integrated Eclipse Paho MQTT Go v1.5.1 using MQTT 3.1.1. Telemetry is published with QoS 1, without retention, to `vatiolens/v1/<source>/grid/telemetry`. A retained status topic and Last Will indicate publisher connectivity, not acquisition health. Each retry preserves the same payload and identifier.

The nonblocking queue holds 120 waiting windows by default plus one in flight. It preserves the oldest queued windows and counts newer arrivals discarded when full. Network acknowledgements run in a separate worker. On shutdown a retry budget permits draining, but in-flight network operations may extend the total shutdown duration. The original queue was volatile; the current reference uses the bounded Segment (Grid) and File (Inverter) durable queues described below. PUBACK establishes broker acceptance, not database durability; QoS 1 allows duplicate delivery. The current LAN broker permits anonymous access for experimental use; this is not a production security recommendation.

## Historical InfluxDB persistence

The original reference server reused existing Mosquitto, InfluxDB 2 and Grafana services. Telegraf 1.38.2 consumes MQTT using `json_v2`, a persistent client session and explicit field typing. The dedicated bucket `vatiolens` has a 90-day retention period. The measurement is `grid_telemetry`, with `source_id` as a tag, the original timestamp at nanosecond precision and 16 fields including the message identifier. The identifier is a field, not a high-cardinality tag.

Separate authorizations restrict Telegraf to bucket writes and Grafana to reads. A synthetic duplicate probe (016) verified that identical measurement, tag and timestamp identity yields one logical point. This does not establish exactly-once delivery or distinguish different messages that collide on the same point identity.

Experiment 025 integrated Telegraf into the existing Docker Compose configuration, pinned the validated image digest and restored recent ingestion after recreation. The before/after counts of 29 recent points establish recovery, not lossless migration. InfluxDB backup restoration remains pending; the later dedicated SQL restore is a separate experiment.

## Visualization

The Grafana 13.0.9 dashboard exposes last recorded, mean, minimum and maximum power; power history; separate energy estimates; window coverage; sample counts; discontinuities; number of recorded windows and age of the last recorded sample. The initial display used a fixed experimental time range; the deployed file was subsequently updated for a relative live range. A stale historical value must not be interpreted as current power.

The experiment 017 dashboard image is omitted from the publication-oriented working tree because it depicts real field telemetry. The historical image remains part of the private experimental record. The observations below describe that historical experiment, not the current dashboard layout.

The power panels describe the selected interval, not necessarily the current state. The energy panels sum the recorded directional estimates; they do not represent total household consumption. Window coverage measures integration within recorded windows, while the recorded-window count and sample age help identify missing or stale telemetry. In the historical five-minute experiment, 300 windows were recorded, with zero reported discontinuities and approximately 209 Wh of positive energy. The physical sign convention remains unverified.

Experiments 019–023 uncovered two deployment lessons: the Grafana process runs with UID 472 and GID 0 in the reference image, requiring correct ownership of the protected datasource file; dashboards in Grafana 13 are stored in Unified Storage rather than reliably represented by the old dashboard SQL table. The dashboard was found in the resource and resource_history tables and subsequently displayed successfully in the operator's UI. Missing provisioning directories for plugins and alerting were also corrected. Application-level checks are preferable to reliance on internal database schemas.

# End-to-end experimental validation

Experiment 017 ran for 300 seconds on 3 December 2026. Its power regime was substantially higher than previous captures. The following values were recalculated from the uploaded raw JSONL and aggregate JSONL evidence.

| Metric | Result |
|---|---:|
| Complete transactions | 2,686 |
| Bytes received | 67,152 |
| Discarded / pending bytes | 2 / 0 |
| Aggregate windows | 300 |
| MQTT acknowledgements | 300 |
| Stored field values | 4,800 |
| Raw sample mean (W) | 2,509.997 |
| Minimum / maximum (W) | 2,443.993 / 2,660.095 |
| Positive energy estimate (Wh) | 209.057428 |
| Negative energy estimate (Wh) | 0 |
| Integrated time (s) | 299.840062 |
| Coverage (%) | 99.946687 |
| Complete / partial windows | 298 / 2 |

A fresh reconciliation of the annotated InfluxDB CSV against the aggregate JSONL used the original UTC timestamp and field name as keys. All 4,500 original field values matched exactly after numeric parsing; all 300 stored message identifiers matched SHA-256 of the corresponding original serialized aggregate line. No duplicate timestamp/field keys appeared in the export. This verifies the recorded dataset, not the behavior under every possible outage.

## Operational performance and continuity

Audits 031A--031C on 3 December 2026 assessed the continuously running native collector and its shared server infrastructure without stopping any service. The initial unprivileged service-status check returned a false negative; privileged inspection confirmed the original PID 10024 was still running. No restart was necessary. The process ran under UID 1001 and GID 14, with no effective capabilities and a read-only serial descriptor.

| Edge collector metric | Observed value |
|---|---:|
| Runtime at inspection | Approximately 2 h 16 min |
| Accumulated CPU time | 96 s |
| Mean CPU use (one-core basis) | Approximately 1.18% |
| Resident memory | 10.92 MiB |
| Peak resident memory | 11.89 MiB |
| Threads / open descriptors | 10 / 7 |
| CPU temperature | 44 degrees C |
| Native log size | 490 bytes |

Chrony reported normal leap status and an estimated system-time offset of approximately 11.9 microseconds at the initial inspection. The reference server also reported synchronized NTP. These observations do not establish clock accuracy against an independent reference or automatic synchronization after reboot.

The extended persistence query covered 15:41:53--17:41:53 UTC. It returned the following results for the grid source:

| Two-hour persistence metric | Result |
|---|---:|
| Nominal interval (s) | 7,200 |
| Stored windows | 7,199 |
| Valid windows | 7,199 |
| Integrated time (s) | 7,199 |
| Samples | 64,429 |
| Samples per covered second | 8.9497 |
| Interval coverage | 99.9861% |
| Reported discontinuities | 0 |
| Timestamp gaps above 1.5 s | None returned |

The one-second difference from nominal duration is consistent with query boundaries and publication latency; it does not demonstrate a missing internal window. Coverage describes the integrated intervals, not a proof of exactly-once delivery. A separate 15-minute query recorded 899 windows, 8,043 samples and zero discontinuities; the latest stored measurement was approximately 0.96 seconds old at query time. MQTT reported the publisher online. The earlier quality query failed because it attempted to aggregate a time column; the corrected query counted numeric indicators grouped by quality.

| Shared server service | CPU snapshot | Memory (MiB) |
|---|---:|---:|
| Mosquitto | 0.07% | 5.58 |
| Telegraf | 0.40% | 49.52 |
| InfluxDB 2 | 0.20% | 95.07 |
| Grafana | 0.94% | 188.40 |

These Docker figures are instantaneous measurements of shared services, not incremental VatioLens costs. The native collector's CPU average uses a different observation interval. The server had 81 GiB available disk space and about 6.4 GiB available memory; despite high allocated swap, four successive one-second samples showed no active swap transfers. InfluxDB and Grafana health checks succeeded. The shared InfluxDB data directory occupied 71 MiB, which cannot be attributed solely to VatioLens or used to estimate its retention cost.

At one window per second, the theoretical volume is 86,400 windows per day and 7,776,000 over 90 days. At that early audit long-term storage sizing, downsampling, recovery after outages, log rotation and reboot verification remained open. Later SQL lifecycle and outage evidence is summarized in the current acceptance chapter. No disruptive reboot was performed in this audit.

## Storage footprint and retention strategy

Audit 031F (3 December 2026, 17:53 UTC) isolated the VatioLens bucket's engine directories. It counted 12,288 grid windows, with 12,285.365 seconds of integrated coverage. The first and last stored timestamps span approximately 4 h 28 min, including earlier experimental runs; this is not a continuous acquisition interval. The newest point was 1.24 seconds old.

| Storage component | Allocated bytes | Apparent bytes |
|---|---:|---:|
| WAL | 6,344,704 | 6,327,840 |
| Data and indexes | 225,280 | 33,596,249 |
| Total | 6,569,984 | 39,924,089 |

The eight series files each had an apparent size of 4 MiB; sparse allocation accounts for much of the difference. The sole observed TSM file was 33,681 bytes. The WAL accounted for 96.57% of allocated storage. The snapshot ratio was 534.67 allocated bytes per stored window, not a steady-state compression measurement. Files and database counts were collected sequentially while ingestion continued. Global metadata, backups and temporary compaction space are excluded.

At one window per second the expected volume is 86,400 points per day, with 16 fields per point in the current schema. The following sensitivity analysis assumes continuous acquisition by one equivalent source and constant physical bytes per point. The first three scenarios are assumptions; 535 is the rounded snapshot ratio, not an upper bound or a forecast of mature TSM storage.

| Duration | 50 B/point | 100 B/point | 200 B/point | 535 B/point |
|---|---:|---:|---:|---:|
| 30 days (GiB) | 0.12 | 0.24 | 0.48 | 1.29 |
| 90 days (GiB) | 0.36 | 0.72 | 1.45 | 3.87 |
| 1 year (GiB) | 1.47 | 2.94 | 5.87 | 15.71 |
| 5 years (GiB) | 7.34 | 14.69 | 29.37 | 78.57 |
| 10 years (GiB) | 14.69 | 29.37 | 58.74 | 157.13 |

Repeat the same non-disruptive measurement after 24 hours, seven days and thirty days, tracking WAL, TSM, indexes, allocated bytes and point counts separately. Do not force compaction. Estimate the marginal cost after observing normal compaction and allow additional disk headroom for transient files, backups and other sources.

The original planning model (ADR 0009) proposed high-resolution data for 90 days, minute aggregates for one year, 15-minute aggregates for five years and daily energy balances indefinitely. ADR 0015 supersedes mandatory expiry: Apache SQL is the default, optional Community lifecycle is explicit, and no automatic production raw expiry is authorized. SQL rollups, archives and logical recovery are implemented with bounded isolated acceptance; this historical Influx sizing is not a forecast of the SQL path. With 365-day years, the first three tiers contain up to 8,476,800 nominal points per equivalent source, plus 365 daily points per year. Different aggregate schemas and source cadences require independent storage estimates.

Energy sums must preserve directional magnitudes, extrema must be retained, and sample means must be weighted by sample counts. Coverage and missing periods must remain explicit. A daily balance is not a substitute for missing observations; local calendar-day boundaries must handle daylight-saving changes. Aggregates must be idempotent and recoverable before source data expires. Physical import/export labels and complete household energy balances require validated sign conventions and additional telemetry sources.

# Deployment and distribution

Three distribution modes were initially intended to share the same collector binary: native CRUX service, collector-only OCI container connected to an external broker, and a standalone multi-container Compose stack. The first is operational in the reference installation. The second has passed image construction and CLI execution under rootless Podman (029). The third passed experimental AMD64 acceptance in 032A and 032B; public release readiness and full ARM64 server deployment remain open; native ARM64 edge/OCI and Web functional tests passed in later gates.

The CRUX snapshot port uses vendored Go dependencies, builds a static binary offline after preparation, and installs the binary, service, configuration and documentation. The build function passed on AMD64; the actual `pkgmk` package lifecycle, footprint, signature and release source archive remain unvalidated. The OCI candidate uses a multistage Go build and scratch runtime with a non-root numeric user. Real serial access and USB reconnect inside the container remain untested. No public release has been authorized.

## Standalone acceptance

On 3 December 2026, audits 032A and 032B validated isolated Docker Compose deployment on AMD64. All four services started, the 90-day bucket and scoped read/write authorizations were verified, and Grafana provisioned 13 panels and returned a real datasource query. The original 16-field probe survived recreation of all four containers. Bootstrap reexecution preserved credentials, authorizations and volumes; a new MQTT probe passed. Production container identities and start times were unchanged. At that early gate MQTT was anonymous on the isolated loopback development endpoint. Later standalone authentication and SQL logical restores passed; legacy Influx restore and full server ARM64 acceptance remain open.

# Synthetic energy engine and ingestion experiments

The Go demo command models a lossless household energy balance with four seeded scenarios, bounded battery capacity and power, and one-second intervals. Synthetic source IDs use the demo prefix. The model's import/export convention is not evidence of physical meter polarity. Tests and race detection passed on AMD64; static AMD64 execution on Ubuntu and ARM64 cross-compilation were demonstrated. Native ARM64 demo execution was later accepted in the separate 038B.3b offline runtime gate.

| Experiment | Method | Verified windows | Outcome |
|---|---|---:|---|
| 033C | Unpaced MQTT QoS 1 | 1,180 / 86,400 | FAIL |
| 033D | MQTT blocks of 400 with retries | 3,200 fully verified before abort | FAIL |
| 033E | MQTT at 1 Hz | 120 / 120 | PASS |
| 033E | InfluxDB API, 5,000-point batches | 86,400 / 86,400 | PASS |

In 033C all 86,400 messages received PUBACK but only 1,180 windows were recovered; no recovered window was incorrect. Mosquitto logged outgoing message discards for the Telegraf client. In 033D the first eight blocks required 2,620 retransmissions; block nine failed with 60 windows still missing at the final check. Pending delivery and actual loss were not separately quantified in 033D. PUBACK is not a storage acknowledgement.

In 033E the realtime path reconciled 1,920 fields. Historical import used 18 API writes and reconciled all 1,382,400 fields across 24 hourly queries. Write-phase elapsed time was 2.98 seconds (about 28,993 points/s), excluding generation and reconciliation; this is a single experimental observation, not a sustained throughput guarantee. Production container identities were unchanged. No queue settings were changed.

At experiment 033 the selected approach was offline JSONL generation, paced MQTT for realtime demonstration, and direct scoped InfluxDB writes for historical laboratory imports. The historical importer is an experimental audit script, not an integrated or supported Go CLI. At that early gate the demo dashboard/source selector and durable production outage recovery were open. Later SQL demo assets and bounded durable publication/recovery tests superseded those limitations; the reference field soak remains open. See research entry 033 for details.

\newpage

# Integrated observability and independent SQL API

The reference edge runs a native grid process and a separate rootless OCI inverter publisher. The latter uses bounded cooperative acquisition, not passive serial reception. Inverter quality is experimental, correlation candidate-only and physical sign unverified. The integrated Grafana dashboard exposes raw powers and daily counters using Europe/Madrid boundaries. The 036D-R1 gate recorded 35 dashboard API checks and four metadata checks passing.

The 037A standalone acceptance verified authenticated MQTT, role-specific ACLs, repeat bootstrap and dual ingestion. The reference broker remains a separate shared deployment. During 037A.4 the inverter publisher exited with status 1; manual recovery restored telemetry and `on-failure:5` was persisted without restarting the running processes. Later field evidence identified four strict initial-pattern exits, all automatically restarted by Podman; the bounded correction was deployed on 13 December. The external frame origin and corrected soak remain open.

## Independent storage and API (parallel migration phase)

\begin{center}
\begin{tikzpicture}[font=\sffamily\small, every node/.style={align=center}, box/.style={draw=VLGold,rounded corners=3pt,minimum height=8mm,fill=VLSolar!9,inner sep=5pt}, >=stealth]
\node[box] (g) at (-3,0) {Eastron RX-only};
\node[box] (i) at (3,0) {Deye cooperative};
\node[box] (m) at (0,-1.3) {MQTT broker};
\node[box] (t) at (-3,-2.6) {Telegraf};
\node[box] (s) at (3,-2.6) {Go SQL ingestor};
\node[box] (f) at (-3,-3.9) {InfluxDB 2};
\node[box] (d) at (3,-3.9) {TimescaleDB};
\node[box] (v) at (-3,-5.2) {Grafana};
\node[box] (a) at (3,-5.2) {PostgREST / JWT};
\draw[->,VLGold] (g)--(m); \draw[->,VLGold] (i)--(m);
\draw[->,VLGold] (m)--(t); \draw[->,VLGold] (m)--(s);
\draw[->,VLGold] (t)--(f); \draw[->,VLGold] (s)--(d);
\draw[->,VLGold] (f)--(v); \draw[->,VLGold] (d)--(a);
\end{tikzpicture}
\end{center}

The dedicated PostgreSQL 17.12 / TimescaleDB OSS 2.32.2 deployment avoids modifying a shared PostgreSQL instance. Separate hypertables retain typed values, original nanoseconds and JSONB. MQTT QoS 1 acknowledgement follows SQL commit; bounded failures and deduplication do not imply lossless delivery. PostgREST 14.17 exposes versioned views and bounded GET RPCs, with short-lived JWTs and no public port. Daily counters are the last observed values, not guaranteed final totals.

| Acceptance metric | 037B.1 | 037B.2-R1 |
|---|---:|---:|
| Matching grid points | 61 | 175 |
| Matching inverter points | 2 | 6 |
| Compared fields | 1,024 | 2,944 |
| Value mismatches | 0 | 0 |
| Restored SQL rows | Not exercised | 3,557 |

The final API gate rejected POST, PATCH, PUT and DELETE with HTTP 405 for both sources on a restored isolated database, verified SQL privileges independently and confirmed unchanged data. Point-query latencies in production were 5.0 and 2.6 ms; these are not sustained-load benchmarks. Final source ages were 1.60 and 14.51 seconds. Production write probes were deliberately skipped. The earlier failed PATCH test is retained as historical evidence, not reported as a successful gate.

On 8 December 2026, 038A.1 reconciled all 35 dashboard targets in a common ten-minute observation interval, validated their execution through Grafana, and passed visual acceptance. The historical import reconciled 436,968 grid and 3,961 inverter records; 266,100 missing records were inserted, and an isolated and production repeat inserted zero. Imported field snapshots retain original timestamps and identifiers, but are not original MQTT messages. The 038A.2 reference cutover passed, making TimescaleDB the primary storage target and preserving the legacy path as an opt-in archive/rollback profile. 038B provided a portable SQL stack with bounded AMD64 and ARM64 acceptance. The complete source-driven document suite remains future work.

\newpage

# Current architecture and acceptance (13 December 2026)

The native Grid and rootless OCI Inverter publish to the existing shared MQTT
broker. Grid uses a segmented spool and Inverter a file spool. The Go ingestor
commits original payloads to dedicated TimescaleDB; Grafana reads SQL and
PostgREST supplies an authenticated read-only API for VatioLens Web. The
Web service runs privately on loopback with an SSH tunnel, embedded assets,
Overview, History and Diagnostics. InfluxDB/Telegraf are not required for
normal reference ingestion. The selected dedicated TLS broker is an offline
candidate, not the live broker.

\begin{center}
\begin{tikzpicture}[font=\sffamily\small, every node/.style={align=center}, box/.style={draw=VLGold,rounded corners=3pt,fill=VLSolar!9,inner sep=5pt,minimum height=8mm}, >=stealth]
\node[box] (g) at (-3,0) {Grid RX-only\\Segment spool};
\node[box] (i) at (3,0) {Inverter cooperative\\File spool};
\node[box] (m) at (0,-1.3) {Shared MQTT (current)};
\node[box] (s) at (0,-2.5) {Go ingestor};
\node[box] (d) at (0,-3.7) {TimescaleDB};
\node[box] (v) at (-3,-4.9) {Grafana SQL};
\node[box] (a) at (3,-4.9) {PostgREST};
\node[box] (w) at (3,-6.1) {Private Web};
\draw[->,VLGold] (g)--(m); \draw[->,VLGold] (i)--(m);
\draw[->,VLGold] (m)--(s); \draw[->,VLGold] (s)--(d);
\draw[->,VLGold] (d)--(v); \draw[->,VLGold] (d)--(a); \draw[->,VLGold] (a)--(w);
\end{tikzpicture}
\end{center}

## Evidence beyond the original report

| Gate | Bounded result |
|---|---|
| SQL portability | Native ARM64 offline edge execution; AMD64 isolated SQL stack and rootless OCI |
| Lifecycle | Apache default; optional Community; isolated rollups, archives and logical restore; installed OPS timers |
| NAS recovery | 718,149 exact rows restored in isolation; no full host DR |
| TLS handover | 32 exact SQL rows, zero rejected, two brokers and both spool formats; orderly restarts only |
| Performance | 16,600 exact rows in original lab; independent 4,000-row resource supplement; 600 s sustained profile |
| Web | Real integration 1,464 exact rows, browser and ARM64 functional gates; private field deployment |
| Energy semantics | 287 eligible five-minute common windows, correlation 0.999067; candidate signs only |
| Recovery | PKI 30 files and two CA signing checks; Web 2 secrets; primary SQL and candidate MQTT 3 credentials each |
| Interim field soak | Grid 144,780/144,780 nominal; Inverter 4,556/4,826 nominal; zero SQL rejects |
| Inverter correction | Controlled rollout and SQL acceptance; 180.261 s acquisition gap; new soak pending |

The interim field window spans 40 h 13 min. Grid maximum SQL gap was 1 s;
Inverter had 110 gaps above 65 s and a 300.014 s maximum. The observed spool
histograms had p99 upper buckets of 25 ms and 50 ms respectively, but maximum
Offer latencies of 2.689 s and 1.968 s. All four old Inverter terminal summaries
were drained; the immediate cause was a strict initial observation mismatch,
not a demonstrated spool fault. The correction allows one bounded new-socket
recovery without changing accepted fingerprints or post-transmission guards.
No physical recovery event was seen at initial acceptance.

## Remaining acceptance and release gates

| Area | Remaining work |
|---|---|
| Hardware and semantics | Physical loading, independent direction/balance witness, non-interference and metrology limits |
| Runtime and persistence | Grid final and corrected Inverter soak, historical latency cause, reboot, endurance and crash limits |
| Transport | Actual dedicated broker/SQL TLS staging, queue sizing, identities and ACL/HBA checks, G0 authorization and post-migration soak |
| Operations | Full host DR, independent media, remaining credential scope, scheduled certificate monitoring and safe expiry |
| Web | Shared JWT authority, internal HTTP, egress, OCI rotation and public-exposure NO-GO; private profile acceptance pending |
| Portability | Full clean-host and ARM64 server acceptance, WAN-disconnection witness |
| Documentation and release | Source reconciliation and initial CI artifact parity passed; locked CI also passed; full guide content, license and history review remain |

No release or production TLS cutover is authorized. The authoritative current
status and evidence hashes are in repository `docs/current-status.md`, with
historical details in `docs/validation.md`, `docs/field-acceptance.md`,
`docs/dedicated-transport-checkpoint.md` and `docs/performance.md`. Final
Reference Manual, User Guide, Administrator Guide and Developer Guide will be
built from the reconciled sources; pending evidence must not be presented as
completed.

# Evidence and references

Internal evidence: research logs 007, 009, 010, 012, 013, 014 and 027; audit reports 011–031F, 032A–032B, 033A–033E, 036D-R1, 037A.2-R3, 037A.4, 037B.1 and 037B.2-R1; capture and replay datasets 007/009; real telemetry and InfluxDB export 017. Raw field evidence stays outside Git. Repository documentation is the source of the report; PDF generation uses Pandoc, XeLaTeX and the existing documentation CI workflow. On 13 December 2026 the interim report was generated and uploaded by Gitea (job 510), and the four qualification manuals and manifest matched the isolated local builds byte for byte. The immutable-image CI gate subsequently passed for jobs 524 and 525, with byte-identical four-manual CI/local artifacts.

Later evidence is indexed in `docs/current-status.md`; private field logs are not bundled.

Reference links retained from the repository (exact hardware revisions and current external documentation have not been independently revalidated for this revision):

- Eastron: [SDM230 Modbus protocol](https://eastroneurope.com/images/uploads/products/protocol/Correct_SDM230_Protocol.pdf).
- Waveshare: [USB TO RS485/422](https://www.waveshare.com/wiki/USB_TO_RS485/422).
- [eastron-modbus-wiretap](https://github.com/LubosD/eastron-modbus-wiretap), reviewed revision `8fad18d`.
- [MBMD](https://github.com/volkszaehler/mbmd), active acquisition reference.
- [Home Assistant Solarman integration](https://github.com/StephanJoubert/home_assistant_solarman), candidate for a separate investigation.

# Persistent grid energy analysis

The optional analytical extension uses rebuildable daily aggregates, selective invalidation and bounded background refresh. Historical backfill matched the qualified reference. Cache-only panel SQL took 68–85 ms in the reference deployment, compared with about 60.5 seconds for the original direct monthly query; these are different workloads. Bounded concurrent ingestion and production observations detected no additional missing windows or discontinuities. These observations do not establish universal performance or physical continuity guarantees. Energy estimates are not certified billing measurements. Historical partial-day boundaries and automatic bootstrap integration are outside the current scope.
