# Durable edge spool (038D.2b.2a / 038D.2b.2b)

The storage primitive is integrated into the grid `run` and inverter collectors
as an explicit opt-in. The default remains the existing volatile publication
queue. No live installation is enabled by this source change.

## Storage contract

`internal/publisher/spool` is Linux-only and uses only the Go standard library.
Each spool has one dedicated, precreated absolute directory, owned by the
process, mode `0700`. Its parent path must be trusted and stable. Use a persistent
local filesystem with working `flock`, atomic rename and file/directory `fsync`.
Do not use a shared NFS directory, an ephemeral container layer, or multiple
collectors writing to the same spool. Provision directories before enabling the feature; the systemd units provide
a dedicated state directory.

An exclusive advisory lock prevents another cooperating owner. A versioned
SHA-256 scope marker binds the queue to one destination/source identity. The
caller must supply a stable, unambiguous scope including broker URL, telemetry
topic and publisher identity; never include credentials. A mismatch fails closed.
Each record is a 32-byte SHA-256 checksum followed by the original payload
(1–65536 bytes), named by a fixed-width monotonic sequence among pending records.
No JSON parsing, reserialization or message-ID regeneration is performed.

`Offer` writes a private temporary file, fsyncs it, closes it, renames it to its
final name, and fsyncs the directory before returning success. An interrupted
unpublished temporary record is not a committed message; recovery removes only
such private temporary files. Committed records are verified on open and again
before delivery. An invalid or unexpected entry blocks progress and is preserved
for operator investigation. A disk I/O failure poisons the open handle; close,
inspect storage, then reopen. Do not repair by silently deleting pending data.

`Drain` permits only one consumer. The callback receives exact bytes, without
the queue lock held during networking. It must return nil **only after a real
PUBACK**. Failed or uncertain sends retry the head, not later records. Only a
successful callback permits unlink and directory fsync. At-least-once delivery
means replay is possible if the process dies after PUBACK but before durable
deletion. SQL deduplication remains necessary. Broker PUBACK is not a guarantee
of final database commit or broker power-loss durability.

`Seal` stops offers and allows bounded shutdown by passing a cancellable
context to `Drain`. Cancellation leaves remaining committed messages on disk.
The network callback itself must enforce bounded timeouts; context cancellation
cannot interrupt arbitrary callback code. `Close` is allowed only after the
consumer returns. A reopened spool is unsealed and replays its pending records.

## Capacity and failure policy

`Limits` requires a positive record cap (up to 1,000,000), logical byte cap
(including checksums), and a filesystem free-space reserve of at least 4096
bytes. Overflow rejects the newest message with `ErrFull`; no committed record
is evicted. If a smaller limit is configured on reopen, existing data remains
available for replay and new writes are rejected until below the limit.

The free-space estimate rounds the new record to filesystem block size and
allows an extra metadata block; it is not a filesystem quota or a reservation.
Other writers, filesystem metadata, inodes and physical amplification can still
cause I/O errors. One file per message incurs allocation overhead and synchronous
writes; measure latency, throughput, flash wear and free space on the actual edge
storage before enabling. `State` reports pending count and logical bytes;
`Delivery` reports acknowledged removals and retries for a drain invocation.
The integration exposes stage/full/fault drop counts, retries, pending records
and persistence latency in its structured diagnostics.

## Validation and integration boundary

Tests cover FIFO, exact bytes, overflow, reserve, lower limits on reopen,
corruption, identity, lock, permissions, concurrent offers, retry, cancellation,
process exit and SIGKILL. A simulated uncertain send is replayed after reopen.
These are local filesystem/process tests, not power-cut tests, nor a real MQTT
integration test. Successful `fsync` relies on filesystem and storage guarantees.

## Collector integration and operation

Set `VATIOLENS_SPOOL_DIR` to the dedicated absolute directory. Defaults are
86,400 records, 134,217,728 logical bytes and 268,435,456 bytes of estimated
free-space reserve. Override with `VATIOLENS_SPOOL_MAX_RECORDS`,
`VATIOLENS_SPOOL_MAX_BYTES` and `VATIOLENS_SPOOL_RESERVE_BYTES` (decimal bytes).
Limits without a spool directory are rejected; an empty directory setting
keeps the previous behavior. Grid `publish` (stdin), demo and replay remain
unchanged and do not implement this feature. Never assume they persist messages.

Acquisition transfers a bounded copy to a memory channel (120 entries by
default; grid `-queue` controls its capacity). Disk and network work is done
by two separate workers. No synchronous filesystem or network operation is
added to the acquisition callback. `Offer` in this layer means staged, not
committed: an abrupt exit may lose up to the channel capacity plus one in-flight
write, and any sample being constructed. Stage overflow and disk capacity
reject the newest payload; the existing FIFO is preserved. A storage integrity
or I/O failure cancels acquisition, preserves evidence and returns failure.
No physical timing guarantee follows from this design alone.

On shutdown the producer closes staging, waits for pending writes, seals the
spool and allows the existing MQTT retry interval after staging is flushed.
A broker outage with durable backlog is not a delivery failure. A stalled
filesystem call or network callback can outlast the nominal drain timeout;
the service manager's stop timeout is the outer bound. `SPOOL_STATE` every
30 seconds reports new staged/committed counts, pending logical bytes, drops,
PUBACKs, retries and maximum persistence time. `SPOOL_SUMMARY` at shutdown
separates initial backlog, new persisted records, durably removed ACKed records,
and remaining backlog. Drops or uncertain I/O produce an unsuccessful exit.
`SPOOL_STATE pubacks` counts broker acknowledgements before durable deletion;
summary `acked` counts durable removals. Counters reset on process restart.
An ACKed record may still be missing from SQL if broker storage fails before
subscriber delivery; this is not end-to-end exactly-once delivery.

For deployment examples see [edge deployment](../deploy/edge/README.md).
The internal disposable gate (not distributed) feeds synthetic telemetry
into the exact shared publisher worker, stops only its isolated broker, verifies
committed exact bytes and SIGKILLs each publisher process, then reopens both
spools after restarting the broker. It checks full SQL fields, hashes, timestamps,
counts and deduplication/quarantine. It does not open serial hardware or the
physical inverter; actual timing and flash endurance remain field gates. Do
not enable the spool on a production collector before those field gates.

## Segmented alternative (038D.2b.2d / 038D.2b.2e)

The 2026-12-11 bounded ABBA comparison on the OPi Zero3 ext4 SD card
used 120 synthetic 1024-byte payloads per run, individually synced and
synthetically acknowledged. Means of the two runs per format:

| Metric | File FIFO | Closed-batch prototype |
| --- | ---: | ---: |
| Data files | 120 | 4 |
| Modelled data-path sync calls | 360 | 128 |
| Allocated bytes | 491520 | 141312 |
| Mean of per-run p99 offer latency (ms) | 21.759 | 11.2415 |
| Drain records/s | 9.274 | 9.947 |
| Partition-level host bytes written | 12353536 | 2988032 |

All 480 synthetic messages were recovered; the live grid PID, inverter
container and server identities were unchanged. The grid SQL window had
1832 samples and maximum gap 1 s; inverter 59 samples and maximum gap
86.041459 s. The partition counters include other writers, deferred writeback
and journal traffic; the apparent 75.8% reduction is not a measurement of
flash wear or attributable spool write amplification. The closed-batch
prototype was not a concurrent durable queue or a production recovery protocol.

The independent [segment engine](../internal/publisher/segment/segment_linux.go)
is available as an explicit opt-in collector backend; physical acceptance remains separate. Its design adds
an explicit active-file lifecycle and recovery protocol:

- Dedicated private directory, Linux advisory lock, versioned scope marker,
  file ownership and mode checks, and directory-relative no-follow opens.
  The existing per-message spool and its directory format are unchanged.
- At most 32 original payloads per segment. Each frame has magic, length,
  complemented length and SHA-256 over header and payload. The payload is
  never reserialized. Each append is individually file-synced. A new `.open`
  directory entry is synced before appending. Rotation renames it to `.seg`
  and syncs the directory. All recovered segments are closed before new offers.
- A single FIFO drain verifies the frame again before invoking the callback
  outside the mutex. The callback may return nil only after real PUBACK in a
  collector integration. The acknowledged prefix is deliberately volatile; no
  individual persistent ACK checkpoint is written. A segment is removed only
  when closed and every frame has been acknowledged, followed by directory
  sync. An uncertain delivery replays original bytes. An abrupt exit can
  replay up to 32 previously acknowledged frames from the oldest retained
  segment (assuming the filesystem honors sync and only one consumer).
- An active partially filled segment may retain acknowledged records even
  when pending is zero. Rotation at 32 records, capacity pressure, seal or
  graceful close makes it reclaimable. Capacity caps count all retained
  frames and frame bytes, including acknowledged prefixes. `State` separates
  pending from retained counts/bytes; `Delivery.Acked` counts successful
  callbacks, not durable individual deletions. The shared publisher adapter preserves
  this distinction in metrics. Recovery can replay data above newly reduced
  limits, but new offers are rejected until sufficient capacity exists.
- Recovery first verifies all entries and complete frames, including contiguous
  retained segment sequence numbers. A malformed complete frame, a missing
  interior segment, invalid identity or truncated closed segment fails closed.
  Only an incomplete suffix of the last `.open` file with a valid header prefix
  is eligible for recovery. Its exact bytes are copied into a private,
  checksummed `recovery-*.tail` evidence file, atomically published and synced
  before truncation and file sync. An existing identical evidence file can be
  reused. The suffix is not delivered as telemetry. This relies on a working
  filesystem/storage sync contract; physical corruption of a previously synced
  active tail cannot be distinguished reliably from an interrupted append.
  Evidence files remain for operator inspection and consume space outside the
  logical data cap. Reserve checks are estimates, not quotas. Never delete or
  silently repair a corrupt closed segment.
- A storage failure poisons the queue; an offer error after append may be
  uncertain and the record may be replayed after reopen. Network cancellation
  does not cancel arbitrary callbacks or stalled filesystem syscalls. The
  queue must be closed after its consumer returns.

The production-candidate path adds a directory sync at each explicit seal.
For 120 records in four segments, the idealized model is 120 file syncs plus
12 directory syncs (create, seal, reclaim): 132 instead of the prototype's
128, still 63.3% below the file FIFO's modelled 360. Recovery, identity,
metadata, filesystem journal and device effects are additional. Re-measure
with the actual candidate, including concurrent acquisition and broker replay,
before enabling it on the Eastron. Keep the existing Deye spool unchanged.

## Backend selection (038D.2b.2f)

Set `VATIOLENS_SPOOL_FORMAT=segment` with a dedicated `VATIOLENS_SPOOL_DIR`
for the segmented backend. Unset/empty format or `file` with a directory
selects the original file backend. An explicit format without a directory,
or any other value, is rejected. Both formats use the same persistence and
MQTT workers. Their versioned identity markers are incompatible by design;
never point a different format at an existing queue, even if it is empty.
The existing Deye configuration requires no change. A new grid directory is
required for the future segmented deployment.

For segments, `SPOOL_STATE pending/bytes` and `SPOOL_SUMMARY acked` count
unacknowledged frames and successful callbacks, not durable individual
removals. `SPOOL_RETAINED` separately reports retained frames, logical bytes,
segments and recovered tail bytes; a fully acknowledged active segment can
remain until rotation. Existing file-mode log fields are unchanged. The
isolated gate first repeats file-spool crash recovery, then persists 40 grid
frames with the broker down, kills the publisher, restores the broker and
kills again after five real PUBACKs but before the sixth send. Reopening
must replay all 40 frames, including the five duplicates, and leave exactly
52 grid and 12 inverter records in SQL with matching original payloads.
Physical grid deployment, actual storage write attribution and power-loss
qualification remain separate gates.

## Field latency observability (038D.2b.2h)

The 2026-12-11 field qualification and initial pilots accepted both formats.
The bounded concurrent test recovered 65/65 frames per format at 1 Hz with
synthetic acknowledgements. In the subsequent joint soak, the cumulative
persistence maxima reached 1.522 s (grid) and 1.619 s (inverter), exceeding
the 1 s review threshold. At the 17:54 CET review, 4259 grid and 424 inverter
messages were persisted and acknowledged in the latest snapshots, with zero
reported drops or pending records. SQL showed 4287 grid observations with
maximum 1 s spacing and 425 inverter observations with two approximately
120 s gaps. One gap overlaps a Solarman external-cycle recovery. These are
separate, non-atomic observations, not a proof of end-to-end exactly-once.
The cause of the storage pauses and the second inverter gap is unresolved.

`SPOOL_LATENCY` reports disjoint per-window Offer latency buckets every 30 s
and at orderly shutdown, including success, capacity rejection and uncertain
outcomes. The `b_A_B` buckets mean durations greater than A and at most B
microseconds (the first includes zero); `gt_1000000` is the overflow bucket.
The bucket sum equals `attempts`. The per-window maximum and slow count
(>=200 ms) reset at emission, unlike the historical cumulative maximum in
`SPOOL_STATE`, which is unchanged. Up to eight `SPOOL_SLOW` samples per window
record completion UTC, duration and outcome; `slow_omitted` counts additional
slow attempts. No payload, source credentials or destination is logged.
The histogram counts storage Offer attempts, including time waiting for the
store lock and filesystem work; it excludes staging delay and MQTT delivery.
It cannot identify an individual fsync or the physical cause of a pause.
The acquisition callback is unchanged; metrics are bounded in memory and
logging is done outside the metrics lock by the monitor or shutdown path.
Metrics are observational and may be lost on abrupt termination. Field
rollout is separate; the historical REVIEW is not cleared by this change.

## Reference field update (13 December)

Both backends are deployed with latency instrumentation (Grid Segment, Inverter File). [Current status](current-status.md) records the interim histograms, terminal counter reconciliation and controlled Inverter rollout. The maximum measured Offer latencies exceed two seconds for Grid and one second for Inverter. No observed drop/uncertainty in the audited counters; this is not proof of lossless acquisition, flash endurance or exactly-once delivery. New deployments still require their own physical/storage qualification. Preserve old scopes until explicit migration acceptance.
