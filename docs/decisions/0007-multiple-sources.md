# ADR 0007: Multiple telemetry sources

> Historical design decision. Implementation and acceptance have evolved; see [current status](../current-status.md). The original decision is retained.

Status: Accepted design intent

## Context

The grid meter cannot expose the full energy balance.

## Decision

Keep source-specific collectors and explicit provenance.

## Consequences

Avoid duplicate measurements and unsupported derived values.
