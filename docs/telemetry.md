# Telemetry contract v1

Topics: `vatiolens/v1/<source>/grid/telemetry` and `vatiolens/v1/<source>/inverter/telemetry`. The common JSON envelope carries `schema_version` (1), `source_id`, `message_id` (64 lowercase hex characters) and `timestamp_utc` (RFC3339, up to 9 fractional digits). Grid fields are top-level; inverter measurements are nested in `values`, with provenance labels in the envelope. Source IDs must match the topic. SQL keeps the original timestamp, integer nanoseconds, JSONB and original payload hash alongside typed columns. API exposes nanoseconds as text.

## Grid fields

| Field | Type | Meaning |
|---|---|---|
| `power_mean_w` | number or NULL | Window mean |
| `power_min_w` | number or NULL | Window minimum |
| `power_max_w` | number or NULL | Window maximum |
| `power_last_w` | number or NULL | Last sample in window |
| `positive_energy_estimate_wh` | number | Positive signed component estimate |
| `negative_energy_estimate_wh` | number | Magnitude of negative signed component estimate |
| `coverage_s` | number | Covered integration duration |
| `coverage_fraction` | number | Covered fraction (0–1) |
| `window_start_elapsed_s` | number | Session-relative window start |
| `window_end_elapsed_s` | number | Session-relative window end |
| `sample_count` | integer | Number of observations |
| `discontinuities` | integer | Detected discontinuities |
| `quality` | text | Source quality label |
| `sign_convention` | text | Source sign label; unverified |

## Inverter fields

| Field | Type | Meaning |
|---|---|---|
| `battery_a` | number | Battery current (A) |
| `battery_charge_daily_kwh` | number | Daily battery charge counter (kWh) |
| `battery_discharge_daily_kwh` | number | Daily battery discharge counter (kWh) |
| `battery_soc_pct` | number | Battery state of charge (%) |
| `battery_temp_c` | number | Battery temperature (°C) |
| `battery_v` | number | Battery voltage (V) |
| `battery_w` | number | Raw signed battery power (W) |
| `grid_bought_daily_kwh` | number | Daily grid import counter (kWh) |
| `grid_hz` | number | Grid frequency (Hz) |
| `grid_sold_daily_kwh` | number | Daily grid export counter (kWh) |
| `grid_v` | number | Grid voltage (V) |
| `grid_w` | number | Inverter-reported grid power (W) |
| `inverter_w` | number | Inverter-reported output power (W) |
| `load_daily_kwh` | number | Daily load energy counter (kWh) |
| `load_w` | number | Inverter-reported load power (W) |
| `pv1_w` | number | PV input 1 power (W) |
| `pv2_w` | number | PV input 2 power (W) |
| `pv_daily_kwh` | number | Daily PV energy counter (kWh) |
| `quality` | text | Source quality label |
| `correlation` | text | Source correlation label; candidate-only |
| `sign_convention` | text | Source sign label; unverified |
| `acquisition_mode` | text | Source acquisition mode |

InfluxDB comparisons count 16 grid and 24 inverter fields, including identity/schema metadata. The typed lists above contain 14 and 22 respectively. Missing grid power is not zero. Daily counters are device observations, not reconstructed integrals. Do not equate signed power to physical direction until verified. See [SQL migration](../deploy/timescaledb/migrations/001.sql), [parser](../internal/storage/timescale/contract.go) and [API](api.md).

The [candidate energy semantics](web-energy.md) use the reference sign hypothesis only for opt-in presentation; the stored labels above remain unchanged. No direction certification or reconstruction of missing data follows.
