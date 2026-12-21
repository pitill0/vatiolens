# 038F.1 — Energy semantics and web architecture

Status: reference evidence accepted for candidate interpretation; physical
sign and balance certification remain open. No web service was deployed by
this step. The [telemetry contract](telemetry.md) and [REST API](api.md)
remain unchanged.

## Reference evidence (11 December 2026)

Read-only SQL over the half-open UTC window 2026-12-10 21:20 to
2026-12-11 21:20, reference Eastron and Deye sources only. Five-minute
Grid means are weighted by covered seconds; Inverter means are sample
means. Eligible windows require Grid coverage 240–315 seconds, valid
non-discontinuous Grid observations, distinct Inverter timestamps, at least
two Inverter observations spanning at least 120 seconds, and cooperative-live
candidate-only Inverter provenance. Inverter intervals for counter witnesses
are at most 180 seconds and remain within one Europe/Madrid calendar day.
These are exploratory criteria, not metrological standards.

- Grid: 86,400 observations, 86,396 valid without discontinuities, no missing
  mean power, mean coverage fraction 0.9999829138.
- Inverter: 2,687 experimental, cooperative-live, candidate-only observations.
- 287 of 288 common five-minute windows eligible. Pearson r = 0.999067;
  same-sign MAE 6.816 W, opposite-sign MAE 877.976 W; 117/117 signs agree
  when both absolute powers exceed 50 W.
- Receive delay p95: Grid 2.532 s, Inverter 2.488 s. Latest ages at capture:
  2.620 s and 11.824 s, respectively. Neither is a long-run freshness SLA.

| Counter witness | Positive | Negative | Mixed/small |
|---|---:|---:|---:|
| Grid bought | 27 | 0 | 5 |
| Grid sold | 0 | 7 | 0 |
| Battery charged | 0 | 44 | 1 |
| Battery discharged | 69 | 1 | 1 |

2,681 of 2,686 adjacent Inverter intervals met the temporal criterion; one
eligible interval included a counter decrease. Witness votes use increases
in one counter while the opposite counter is unchanged, with both powers
above the sign threshold for directional votes. Quantization, counter timing,
reset and asynchronous power changes limit interpretation; the contradictory
battery vote is retained. The labels of counters are themselves candidates.

For the provisional balance `PV1 + PV2 + gs*Grid + bs*Battery - Load`, using
Eastron Grid and Inverter sample means:

| gs | bs | Absolute mean residual (W) | p95 absolute residual (W) |
|---:|---:|---:|---:|
| -1 | -1 | 1668.721 | 4614.321 |
| -1 | +1 | 831.847 | 4489.091 |
| +1 | -1 | 2108.981 | 4696.960 |
| +1 | +1 | 85.168 | 168.814 |

All hypotheses used 287 windows. The residual is not measured inverter loss
or an instantaneous conservation test. Common-window correlation is not
independent physical calibration. The best-supported reference hypothesis is
positive grid import, negative export, positive battery discharge and negative
charge. Do not globalize this profile to other installations or change the
stored `sign_convention=unverified` and `correlation=candidate-only` labels.

External private evidence SHA-256 (no household time series in repository):

- `vatiolens-audit-038f1-energy-evidence-r1.ltpbqvcy.txt`: `1a9a5477c0f19f987553115ec61091845c1bc4338938ba6d03d7c6860fb7dec3`
- `vatiolens-038f1-energy-evidence-r1.py`: `c3f6b4975832c49f1ed484c78a7698ec6235d7d7d6582f2347ab90c2632ad2cd`

## Presentation contract

The dependency-free Go package `internal/energy` is a first pure projection
of latest observations, not a wire decoder or HTTP handler. Preserve source
identity, observation time, raw numeric value (nullable) and quality. Keep
freshness (`fresh`, `stale`, `future`, `unavailable`) independent of semantic
interpretation (`candidate`, `unverified`, `unavailable`). A fresh observation
is not necessarily reliable or physically verified. Non-finite values and
missing measurements become unavailable, not zero. Do not display readings
from mismatched source identities as valid data. Preserve raw provenance in
the future API adapter; `observed_ns` remains a string on the wire.

- Grid: Eastron `power_mean_w` is the primary grid value; Inverter `grid_w`
  remains separate for comparison. No silent source substitution.
- PV: sum both PV channels only if both are present; negative channels
  are unverified. Load and SOC are candidate values; SOC outside 0–100 is
  unverified. Raw values may be retained for diagnostics, not used as valid
  directional signals.
- Freshness: use the existing 30 s Grid / 120 s Inverter reference thresholds
  as explicit configuration. Reject future timestamps for live presentation.
- Grid candidate eligibility requires valid quality, zero discontinuities,
  unverified sign label and coverage fraction 0.8–1. Inverter candidate
  eligibility requires experimental/cooperative-live/candidate-only provenance
  and unverified sign. Unexpected provenance must not enable direction.
- Directions are off unless the operator explicitly enables the candidate
  reference profile for the configured source pair. With it enabled and
  usable readings, positive/negative grid map to import/export, battery to
  discharge/charge; absolute power at or below the configured deadband
  maps to idle (a presentation state, not proof of zero flow). Suggested
  initial deadband 50 W. Always label these directions as candidate.
- The pair gate is a temporal and quality check, not a correlation or balance
  certificate. Require eligible Grid, Inverter grid, battery, PV and load,
  and timestamp skew within a configured bound (initial proposal 45 s;
  not validated against instantaneous physics). Individual fresh candidate
  readings may be shown independently, but suppress combined flow animation
  unless the pair gate passes and the operator opted in. Do not animate PV
  or load as certified physical directions. No instantaneous residual or
  reconstructed missing power is exposed by this package.
- No verified-direction state is emitted. A future certification requires
  separate evidence of known import/export and charge/discharge states,
  independent observation and review of transient/counter contradictions.

## Historical implementation design for 038F.2

Use a small Go backend-for-frontend and embedded HTML/CSS/JavaScript/SVG,
packaged as one OCI image; no frontend framework required initially. Keep
PostgREST as the sole web data source; no new DB schema or ingestion path.
Choose configured source IDs on the server. Poll latest data on a bounded
interval (initial proposal 5 s); use a bounded cache and single-flight fetch
or equivalent to avoid upstream fan-out. Use existing history, bucket and
daily endpoints with their documented limits. Show counter last observations
as provisional, not as finalized daily energy. Do not sum sample means as
energy. Expose data age and error states and distinguish stale cached data
from fresh results. No physical device commands.

Keep the JWT signing secret and upstream bearer tokens server-side; provision
separately from client identity. Do not expose PostgREST to the browser or
forward arbitrary URLs, filters or RPCs. Require authenticated same-origin
web access, bounded fixed read routes, timeouts, response size limits, no
credentials in logs or assets, and no caching of authenticated data by public
proxies. Deployment remains gated by production identity, network and TLS
review; no public bind or reverse-proxy change is authorized by this design.

038F.2 implements the backend, UI, history and OCI configuration; 038F.3
qualifies mocked and isolated real API integration, missing/stale/unaligned
states, authorization, browser/responsive behavior, bounded mixed load and
supervised reference deployment. Physical sign verification remains separate
from candidate visualization. Comprehensive documentation stays after the UI
and before release, per [roadmap](../ROADMAP.md).

For the implemented and deployed private Web contract see [Web UI](web-ui.md), [Web qualification](web-qualification.md) and [current status](current-status.md). The exploratory evidence above remains unchanged; physical witness is still pending.
