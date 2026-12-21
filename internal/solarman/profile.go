package solarman

import "fmt"

// DecodeEnergy selects only observed single-word measurements. Signs are native
// register signs, not physically verified flow directions. No configuration writes.
func DecodeEnergy(reg map[uint16]uint16) (map[string]float64, error) {
	type field struct {
		name          string
		address       uint16
		signed        bool
		scale, offset float64
	}
	fields := []field{
		{"pv1_w", 186, false, 1, 0}, {"pv2_w", 187, false, 1, 0}, {"battery_w", 190, true, 1, 0}, {"battery_soc_pct", 184, false, 1, 0}, {"battery_v", 183, false, .01, 0}, {"battery_a", 191, true, .01, 0}, {"battery_temp_c", 182, false, .1, 1000}, {"grid_w", 169, true, 1, 0}, {"load_w", 178, false, 1, 0}, {"inverter_w", 175, true, 1, 0}, {"grid_v", 150, false, .1, 0}, {"grid_hz", 79, false, .01, 0}, {"pv_daily_kwh", 108, false, .1, 0}, {"load_daily_kwh", 84, false, .1, 0}, {"battery_charge_daily_kwh", 70, false, .1, 0}, {"battery_discharge_daily_kwh", 71, false, .1, 0}, {"grid_bought_daily_kwh", 76, false, .1, 0}, {"grid_sold_daily_kwh", 77, false, .1, 0}}
	out := make(map[string]float64, len(fields))
	for _, f := range fields {
		v, ok := reg[f.address]
		if !ok {
			return nil, fmt.Errorf("missing register %d", f.address)
		}
		n := float64(v)
		if f.signed {
			n = float64(int16(v))
		}
		out[f.name] = (n - f.offset) * f.scale
	}
	return out, nil
}
