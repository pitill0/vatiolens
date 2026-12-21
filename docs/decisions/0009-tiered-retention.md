# ADR 0009: Tiered retention and energy-preserving downsampling

- Status: Accepted planning model; implementation evolved under ADR 0015; production expiry pending
- Date: 2026-12-03

## Context

The grid collector publishes one window per second. At continuous operation this is 7,776,000 points per 90 days. Audit 031F observed 6,569,984 allocated bytes for 12,288 points, dominated by WAL; it cannot establish steady-state compressed storage. Long-term history must remain local, portable and bounded at high resolution.

## Decision

| Tier | Resolution | Retention |
|---|---|---|
| Raw grid telemetry | 1 second | 90 days |
| Detailed history | 1 minute | 1 year |
| Long-term history | 15 minutes | 5 years |
| Daily energy balance | Calendar day | Indefinite |

Use explicit source identity, schema version and deterministic interval keys. Aggregate directional energy by summation, extrema by min/max, sample means by sample-count weighting, and coverage by summation of non-overlapping covered intervals. Preserve counts, quality, gaps and discontinuities; do not convert absent data to zero. Do not infer import/export from unverified sign conventions or calculate complete household balance from grid exchange alone. Use UTC for subdaily intervals and an explicit configured timezone for calendar days, including 23/25-hour days. Define late-data reconciliation, idempotent writes and backfill checkpoints; verify completeness before raw expiration. Alert on lag that threatens retention. Preserve export and restore capability. Indefinite daily retention grows slowly but is not strictly bounded.

## Consequences and acceptance gates

- Existing raw bucket retention remains unchanged. No aggregation task or new bucket is deployed by this decision.
- Measure actual storage after normal compaction at 24 h, 7 d and 30 d; track source-specific schema and cadence, disk headroom and backup overhead.
- Validate conservation, missing intervals, restart/backfill, duplicate delivery, late arrivals, DST boundaries and restore before enabling the policy.
- Document query resolution and coverage in dashboards; keep native source measurements distinct from derived balances.

[ADR 0015](0015-lifecycle-editions.md) supersedes mandatory fixed raw expiry: Apache is default, optional Community lifecycle is explicit, and no automatic production raw deletion is authorized.
