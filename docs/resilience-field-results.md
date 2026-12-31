# Resilience field qualification — December 2026

## Decision

Retain the 120-second fresh-cycle cooldown and structured recovery
observability (M2, `a92129f`). The 90-second experiment (`a73ffc3`) was
not promoted. The operational alert policy (`c7a0068`) was deployed separately.
No change to the cooperative observation or transmission rules was made.

## Observed field results

These are sequential, non-randomized windows, not controlled causal tests.
Gaps are differences between successive SQL observation timestamps, strictly
above 120 seconds for the inverter. Window lengths are not interchangeable.

| Window (UTC start) | Hours | Grid rows | Inverter rows | Inverter gaps >120 s | Maximum gap (s) | Gaps/hour |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reference, 2026-12-28 15:23:08 | 24 | 86400 | 2676 | 21 | 300.03 | 0.875 |
| M2, 2026-12-29 18:17:11 | 24 | 86400 | 2702 | 14 | 300.03 | 0.583 |
| 90 s experiment, 2026-12-30 21:08:56 | 12 | 43200 | 1322 | 12 | 271.19 | 1.000 |

Grid gaps above 10 seconds: zero in each exported window. The 90-second
experiment reduced the two observed fresh-cycle first-offer times to 173.87
and 172.68 seconds, versus 202.66 and 202.72 seconds in M2. A first-offer
return is not a durable queue admission, MQTT acknowledgement or SQL commit.
The shorter wait is demonstrated; an overall acquisition improvement is not.
No direct observation of the external SOLARMAN client establishes safety.

One experimental episode subsequently had two 120-second backoffs on
`external_cycle_unavailable` despite zero transport failures and zero minimum
cooldown for those waits. This confirms the field relevance of the already
known carry-over of the effective delay into subsequent exponential backoff
(R02). Decoupling it remains future research, not a release requirement.
The episode contained successful samples between failures; episode duration
must not be treated as uninterrupted downtime. R01 is closed without
promotion; R03/R04 are deferred. The exact reason for external cycle absence
remains unproven.

The 12-hour window met the pragmatic minimum of two relevant episodes;
longer observation was not required for the conservative rollback decision.
M2 was restored on 2026-12-31, and SQL freshness was subsequently confirmed
during the alert-policy migration. No additional acquisition experiment is
required for this closure.

## Operational alert policy

See [scoped monitoring](../deploy/timescaledb/lifecycle/monitoring.md).
The diagnostic Health v1 contract and thresholds remain unchanged. Core
reports infrastructure failures; Grid trips above 120 seconds of sample age
and clears at 30 seconds or less; Inverter trips above 600 seconds and clears
at 120 seconds or less. Recoverability trips after 900 seconds of continuously
observed degradation. Missing/invalid observations do not produce artificial
UP heartbeats; a successful source query finding no sample is DOWN.
The Push heartbeat timeout is 180 seconds, with no retries or repeat reminders
in the operator's configuration. Shared dependency failures can still result
in multiple missing-heartbeat alerts. Detection is subject to check cadence.

The migration passed 50 local Python tests, isolated import/atomic exchange
and real delivery to all four scopes. Legacy delivery was disabled and the
operator confirmed the old monitor paused, the four monitors green and their
notification channels enabled. No artificial production failure was induced;
actual Telegram delivery of future scoped failures is not independently
established by these ACKs. Core is not an end-to-end WebUI probe.

The private migration orchestrator incorrectly caught normal `SystemExit(0)`
after the successful cutover; this produced a misleading final return code 1.
The tooling correction is independent of the deployed application and does
not require redeployment. The original evidence is retained unmodified.

## Qualification boundaries and publication

ARM64 builds used the same pinned Go builder and Dockerfile on a native ARM64
host. Historical deployed binary source revision was not recovered exactly.
Private capture-dependent tests were skipped when fixtures were not supplied.
Field timestamps have no end-to-end correlation identifier and host clock
checks were sequential. No isolated logging overhead measurement or causal
improvement claim is made. Native building on the production edge was deferred
because cgroup resource limits were unavailable; this is infrastructure work.

The release is source-only: no OCI images, public registry or operational
secrets. Keep raw field logs, private captures, Push URLs and host-specific
configuration outside public source history. The deployed lifecycle code
must match the qualified version byte for byte; documentation may evolve
without redeploying it.
