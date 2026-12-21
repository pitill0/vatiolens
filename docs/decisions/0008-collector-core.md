# ADR 0008: Passive collector core

> Historical design decision. Implementation and acceptance have evolved; see [current status](../current-status.md). The original decision is retained.

Status: Accepted design intent

Implement an independent Go collector, initially restricted to the observed slave-1/function-04/offset-12/six-register profile. The upstream eastron-modbus-wiretap revision 8fad18d is a research reference, not a code dependency. No automaster, serial write interface or active polling. Preserve physical TX disconnection. Parse byte content and validate CRC rather than assuming USB read boundaries are RTU boundaries. Unsupported traffic is not interpreted; report discarded bytes and invalid candidates separately. Synthetic tests and offline equivalence against the Python reference precede live acquisition.

Proposed telemetry contract: versioned JSON on `vatiolens/v1/<source_id>/grid/telemetry`, non-retained, with source identity, UTC observation/window timestamps, sample count, unit W, raw signed power and minimum/maximum/mean. Use monotonic time for durations; default window one second, configurable. Raw sign remains unverified; do not label import/export or publish derived energy until verified. Empty windows must not fabricate zero. Separate retained availability/status topic with freshness and last valid observation; broker connectivity is distinct from measurement availability. Reconnection, authentication, bounded buffering, gap policy, aggregation semantics and exact schema require implementation and tests before production. No MQTT or live serial implementation in this iteration.
