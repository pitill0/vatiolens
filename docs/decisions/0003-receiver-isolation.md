# ADR 0003: Receiver isolation

> Historical design decision. Implementation and acceptance have evolved; see [current status](../current-status.md). The original decision is retained.

Status: Accepted design intent

## Context

An additional adapter could load or transmit onto the operational bus.

## Decision

Require a validated isolated receiver with TX physically disconnected.

## Consequences

Bench testing is a prerequisite to installation.
