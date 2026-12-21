# ADR 0002: Passive acquisition

> Historical design decision. Implementation and acceptance have evolved; see [current status](../current-status.md). The original decision is retained.

Status: Accepted design intent

## Context

The inverter already controls the meter bus.

## Decision

Use passive request/response observation; no second master.

## Consequences

Only observed registers are available.
