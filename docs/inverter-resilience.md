# Inverter observation recovery (038D.2a)

## Reference incident and boundary

Operator incident reports from 9 and 10 December 2026 recorded an exited
collector (exit 1, no OOM, five Podman restarts). The second report included
`external_cycle_unavailable` and `fresh_cycle_unavailable`. The grid process
continued, the broker and SQL ingestor stayed running, and the reported MQTT
summaries had no dropped or unconfirmed observations. Starting the existing
container restored SQL freshness. Kuma/Telegram delivered outage and recovery
notifications. This establishes the availability symptom and recovery path,
not the reason the external logger stopped delivering complete cycles.

The consolidated source returned a typed external-cycle absence error but an
untyped error when a fresh cycle was unavailable during timing recovery.
The outer loop had a three-attempt recovery budget. The new persistent runtime
makes only the following additional states eligible for indefinite renewal:

| State | Action |
|---|---|
| No complete fresh external cycle, recognized observation | Close socket; capped exponential delay; re-observe |
| Fresh cycle absent during timing recovery | Close socket; 120-second minimum cooldown; re-observe |
| TCP dial failure before a session exists | Capped exponential delay; retry dial |
| In-session transport error previously eligible for retry | Existing three-failure budget; bounded delay |
| Validated strict cycle mismatch before initial proof and any transmission, without an initial tail (G0 follow-up below) | Close socket; at most one bounded fresh-socket recovery per completed-session interval |
| Other invalid/ambiguous observation or response, partial observation, timing skip/deadline exhaustion, unknown error | Terminal; no internal retry |

The exponential wait starts at five seconds and is capped at two minutes.
Only a successful completed session resets the delay and transport budget.
An observation failure cannot replenish the in-session transport budget.
Cancellation interrupts waits. These are intervals between closed sessions,
not sampling intervals; session observation time is additional.

## Safety invariants

- A new socket starts a fresh observation, without previous session state.
- The default observation period, three complete cycles, quiet-time guard,
  register list, read-only request function and candidate correlation are
  unchanged. No writes are made during absence or cooldown.
- Timing recovery still has the same in-session skip/deadline bounds. Only
  recognized absence at the existing no-transmission exit receives a typed
  reason and outer cooldown; invalid frames and other protocol errors retain
  their terminal behavior.
- The runtime uses typed errors, not matching diagnostic strings.
- A single collector and a single MQTT worker are retained; no additional
  physical endpoint or source identity is introduced.
- Podman/Compose `on-failure:5` and systemd start limits are unchanged. Do not
  override them with an unrestricted restart loop.

## Acceptance and rollout

Run `go test ./...` and `go vet ./...` with the supported Go toolchain.
The supervisor tests use an injected wait for deterministic long logical
outages; the wire-level test uses real `net.Pipe` sockets and synthetic
Solarman frames. It observes five silent connections with zero requests,
then three new external cycles, two read requests and one valid payload.
The existing timing rollover test checks that only the silent case is typed
as fresh-cycle absence; invalid/unstable/cancelled cases cannot be mistaken
for it. Private capture tests still require the optional external fixtures.

An ARM64 candidate can be built with `CGO_ENABLED=0 GOOS=linux GOARCH=arm64`
using the existing [edge build instructions](../deploy/edge/README.md).
Keep the running reference image and its protected configuration available
for rollback. Stage and verify the replacement before stopping the old
collector; never run two collectors against the physical logger. Use an
immutable image ID, preserve the native grid process and do not change broker
credentials or restart policies during rollout. Record image identity, exact
candidate hash, SQL freshness and alert delivery. Monitor over multiple real
external-cycle interruptions before claiming field resilience. Roll back if
protocol anomalies, unexpected restarts or sustained new losses appear.

No destructive fault injection against the real inverter, production MQTT or
SQL is part of this offline gate. Long-running queue behavior, MQTT/SQL fault
recovery, host reboot and the cause of the logger's missing cycles remain open.

## Field follow-up: initial cycle alignment (038D.2a)

The 10–11 December physical soak recorded six completed recovery episodes,
three terminal `invalid external cycle pattern` errors and three matching
Podman exit-1/restart events. All three errors followed a new `CONNECT_OBSERVE`;
two occurred shortly after a timing-recovery rollover. The old diagnostic did
not record the offending frame's count, so a connection beginning mid-cycle is
an implementation-supported hypothesis, not a confirmed physical cause.

`RunSeries` now recognizes at most one leading suffix of the known cycle on a
fresh socket: `100,30` (consecutive response sequences, including wrap) or `30`.
Every frame still passes the existing full validation. Controls do not advance
the suffix. These responses reserve their sequence numbers and count as observed
traffic, but do not count as complete cycles or contribute timing evidence.
The next response must start the strict `110,100,30` fingerprint. Three complete
new cycles and the unchanged timing/quiet-budget policy remain mandatory before
any request. The suffix must complete within the existing observation deadline;
no extra observation time is added. A lone `100`, incorrect suffix, repeated
suffix, unknown frame or later cycle mismatch still terminates the session.
There is no resynchronization once a full cycle has started or after a request.
The one-shot experimental observer is unchanged.

State-only traces now identify excluded initial tail frames and rejected
patterns, with register count and sequence metadata, never raw values. These
make the next physical soak able to distinguish this alignment hypothesis from
other causes. This earlier change did not turn invalid patterns into retryable errors,
increase restart budgets or establish the cause of the external logger outage.
The wire tests cover alignment, sequence wrap, controls, insufficient proof,
invalid prefixes, corrupt frames and rejection after an acquisition. A separate
physical deployment and extended observation are required for acceptance.


## G0 follow-up: bounded initial-pattern recovery (candidate)

The 11–13 December interim soak recorded four exit-1 events with the same
strict-cycle rejection. State-only traces identified one 30-register response
and three 42-register responses, before any recorded cooperative-candidate
state on the respective sockets. Raw frames and wire transmission counts were
not retained. A 42-register response is not evidence of its starting register
or origin. Delayed responses from a prior connection remain a hypothesis.
All four terminal spool summaries accounted for 3,344 received, persisted and
acknowledged observations, with zero pending, dropped or uncertain records.
This does not certify exactly-once SQL delivery or the missing acquisition slots.

The candidate retains the strict `110,100,30` fingerprint and every existing
frame, CRC, sequence, timing and quiet-budget check. An inspected frame that
fails the strict cycle check before the initial complete-cycle proof and before
any request, without having consumed an initial tail, now returns a typed
initial-pattern rejection. The socket closes
immediately; the frame is never accepted as cycle evidence. The persistent
supervisor permits one new connection after its existing bounded backoff.
The next socket starts entirely from scratch and must establish three valid
cycles before transmitting. A second such rejection before a successful
completed session remains terminal. Absence, dial and transport failures do
not reset the additional recovery budget or replenish the transport budget.
Bad or repeated initial tails, any mismatch after an initial tail, corrupt/partial
frames, timing-recovery mismatches and
post-transmission mismatches remain terminal; the one-shot observer and bounded
nonpersistent supervisor are unchanged. Existing container restart policy is
unchanged, so this is not a global cap across process restarts.

Offline wire and supervisor regressions must pass before a separate controlled
Inverter-only rollout. Preserve the active spool scope and previous image for
rollback. No live logger traffic is generated by the tests. The original Inverter soak was reviewed and ended at the controlled update; Grid continues. Corrected Inverter field stability, historical persistence latency and TLS migration remain open. No new fingerprint or physical root cause is certified.

## 13 December field rollout

The bounded initial-pattern recovery source gate and ARM64 build passed; the correction was deployed alone with unchanged scope and effective environment. Four old terminal summaries plus the last generation reconcile to the historical publisher counts. The old process drained cleanly; initial new acquisition and SQL continuity passed within limits, with an explicit 180.261 s switch gap. No new recovery event was observed at initial acceptance. See [current status](current-status.md) for evidence and separate soak windows. The physical cause of the unknown observation pattern, sustained availability and latency tails remain open. Do not broaden the accepted fingerprint or remove terminal guards.

## Recovery timing diagnostics (v1)

The persistent supervisor additionally reports `RECOVERY_TRACE version=1`
key/value records, without changing its retry policy or legacy messages.
Episode and session counters are local to a process invocation. An episode
starts at the first classified retry and ends on completed-session reset,
terminal failure or interruption. A first successful callback in each recovery
session is reported separately as `first_offer_returned`: it is not proof of
queue admission, persistence, MQTT acknowledgement or SQL storage.

`wait_start` records the calculated backoff, applicable cooldown minimum and
actual selected wait in microseconds; `wait_end` records elapsed monotonic time
and whether the wait completed. `session_start` includes the dial phase;
`session_end` records elapsed time, sample count and error presence. Existing
state traces from the synchronous protocol session identify candidate decisions
and timing rollovers between those boundaries. `at` is UTC wall clock;
`elapsed_us` measures elapsed monotonic time since the episode began. These
records contain no raw payload, endpoint, credentials or arbitrary error text.
The triggering session has no separate session start/end records; `episode_start`
includes `trigger_session_elapsed_us` and `trigger_samples` for context. These
are not the time since the last valid sample. A terminal session outside an open
episode emits `session_terminal` with `episode=0`, `elapsed_us=0`, a fixed reason,
session duration and sample count. Recovery sessions emit one first-offer event
per session. Process termination can leave an episode incomplete.

Counters reset on process restart and have no shared key with cooperative
`session_id`. Correlation is by UTC time intervals within a known process run.
The executable reports cooperative state events only, not `rx`/`tx`; these
identify decisions and reasons but cannot measure each external-cycle phase.

Build and rollout records must associate the exact source revision and tree,
toolchain, build command and executable SHA256 with the deployed image identity.
An absent Go VCS setting is not evidence of a particular historical revision.

## December 2026 field qualification

See [resilience field results](resilience-field-results.md) for the final
recovery decision, operational alert policy and qualification limitations.
