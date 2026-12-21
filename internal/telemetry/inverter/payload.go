// Package inverter defines the storage-independent inverter telemetry contract.
package inverter

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"time"
)

var fields = []string{"pv1_w", "pv2_w", "battery_w", "battery_soc_pct", "battery_v", "battery_a", "battery_temp_c", "grid_w", "load_w", "inverter_w", "grid_v", "grid_hz", "pv_daily_kwh", "load_daily_kwh", "battery_charge_daily_kwh", "battery_discharge_daily_kwh", "grid_bought_daily_kwh", "grid_sold_daily_kwh"}
var sourceID = regexp.MustCompile(`^demo-[A-Za-z0-9][A-Za-z0-9_-]{0,57}$`)

type snapshot struct {
	Timestamp   time.Time             `json:"timestamp_utc"`
	Correlation string                `json:"correlation"`
	Sign        string                `json:"sign_convention"`
	Decision    struct{ Mode string } `json:"decision"`
	Values      map[string]float64    `json:"values"`
}
type payload struct {
	Version     int                `json:"schema_version"`
	Source      string             `json:"source_id"`
	Timestamp   time.Time          `json:"timestamp_utc"`
	Mode        string             `json:"acquisition_mode"`
	Correlation string             `json:"correlation"`
	Quality     string             `json:"quality"`
	Sign        string             `json:"sign_convention"`
	Values      map[string]float64 `json:"values"`
}

// ReplayPayload never promotes candidate correlation to verified production data.
func ReplayPayload(line []byte, source string) ([]byte, error) {
	var s snapshot
	if err := json.Unmarshal(line, &s); err != nil {
		return nil, err
	}
	if !sourceID.MatchString(source) || s.Timestamp.Year() < 2020 || s.Correlation != "candidate-only" || s.Sign != "unverified" || s.Decision.Mode != "cooperative-candidate" || len(s.Values) != len(fields) {
		return nil, fmt.Errorf("invalid inverter replay snapshot")
	}
	for _, k := range fields {
		v, ok := s.Values[k]
		if !ok || math.IsNaN(v) || math.IsInf(v, 0) {
			return nil, fmt.Errorf("invalid field %s", k)
		}
	}
	// JSON null must not silently become zero.
	var raw struct {
		Values map[string]json.RawMessage `json:"values"`
	}
	if err := json.Unmarshal(line, &raw); err != nil {
		return nil, err
	}
	for _, k := range fields {
		if string(raw.Values[k]) == "null" {
			return nil, fmt.Errorf("null field %s", k)
		}
	}
	p := payload{1, source, s.Timestamp.UTC(), "cooperative-replay", s.Correlation, "experimental", s.Sign, s.Values}
	b, err := json.Marshal(p)
	if err != nil {
		return nil, err
	}
	sum := sha256.Sum256(b)
	return json.Marshal(struct {
		payload
		ID string `json:"message_id"`
	}{p, hex.EncodeToString(sum[:])})
}

var liveSourceID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)

// LivePayload preserves uncertainty; completeness does not establish ownership.
func LivePayload(source string, at time.Time, mode, correlation string, values map[string]float64) ([]byte, error) {
	if !liveSourceID.MatchString(source) || at.Year() < 2020 || mode != "cooperative-candidate" || correlation != "candidate-only" || len(values) != len(fields) {
		return nil, fmt.Errorf("invalid live snapshot")
	}
	for _, k := range fields {
		v, ok := values[k]
		if !ok || math.IsNaN(v) || math.IsInf(v, 0) {
			return nil, fmt.Errorf("invalid field %s", k)
		}
	}
	p := payload{1, source, at.UTC(), "cooperative-live", correlation, "experimental", "unverified", values}
	b, e := json.Marshal(p)
	if e != nil {
		return nil, e
	}
	sum := sha256.Sum256(b)
	return json.Marshal(struct {
		payload
		ID string `json:"message_id"`
	}{p, hex.EncodeToString(sum[:])})
}
