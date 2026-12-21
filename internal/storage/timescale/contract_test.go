package timescale

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func fixture(kind string) map[string]any {
	p := map[string]any{"source_id": "sql-probe", "message_id": strings.Repeat("a", 64), "schema_version": 1, "timestamp_utc": "2026-12-06T16:00:00.123456789Z"}
	if kind == "grid" {
		for _, f := range gridFields {
			switch f.kind {
			case 'f':
				p[f.name] = 1.25
			case 'i':
				p[f.name] = 2
			case 's':
				p[f.name] = "unverified"
			}
		}
		p["window_start_elapsed_s"] = 1
		p["window_end_elapsed_s"] = 2
		p["coverage_fraction"] = 0.8
		p["power_mean_w"] = -300.25
		p["power_min_w"] = nil
	} else {
		values := map[string]any{}
		for _, f := range inverterFields {
			if f.kind == 'f' {
				values[f.name] = -12.25
			} else {
				p[f.name] = "candidate-only"
			}
		}
		p["values"] = values
		p["quality"] = "experimental"
		p["sign_convention"] = "unverified"
		p["acquisition_mode"] = "cooperative-live"
	}
	return p
}
func raw(t *testing.T, p map[string]any) []byte {
	t.Helper()
	b, e := json.Marshal(p)
	if e != nil {
		t.Fatal(e)
	}
	return b
}
func topic(kind string) string { return "vatiolens/v1/sql-probe/" + kind + "/telemetry" }
func TestContracts(t *testing.T) {
	for _, kind := range []string{"grid", "inverter"} {
		t.Run(kind, func(t *testing.T) {
			p := fixture(kind)
			b := raw(t, p)
			r, e := Decode(topic(kind), b)
			if e != nil {
				t.Fatal(e)
			}
			if r.Timestamp != p["timestamp_utc"] || r.ObservedAt.Nanosecond() != 123456000 || r.ObservedNS%int64(time.Second) != 123456789 || r.Hash != Hash(b) || r.Payload != string(b) || r.Source != "sql-probe" || r.Table != kind+"_telemetry" {
				t.Fatalf("unexpected envelope %#v", r)
			}
			if kind == "grid" {
				if len(r.Fields) != 14 || r.Fields["power_mean_w"] != float64(-300.25) || r.Fields["power_min_w"] != nil {
					t.Fatal(r.Fields)
				}
			} else {
				if len(r.Fields) != 22 || r.Fields["battery_w"] != float64(-12.25) || r.Fields["correlation"] != "candidate-only" {
					t.Fatal(r.Fields)
				}
			}
		})
	}
}
func TestInvalidGrid(t *testing.T) {
	tests := []struct {
		name   string
		change func(map[string]any)
	}{
		{"missing", func(p map[string]any) { delete(p, "power_mean_w") }},
		{"source", func(p map[string]any) { p["source_id"] = "other" }},
		{"schema", func(p map[string]any) { p["schema_version"] = 2 }},
		{"id", func(p map[string]any) { p["message_id"] = "123" }},
		{"timestamp", func(p map[string]any) { p["timestamp_utc"] = "2026-12-06T16:00:00" }},
		{"timestamp_precision", func(p map[string]any) { p["timestamp_utc"] = "2026-12-06T16:00:00.1234567891Z" }},
		{"coverage", func(p map[string]any) { p["coverage_fraction"] = 1.1 }},
		{"bool", func(p map[string]any) { p["power_mean_w"] = true }},
		{"quoted", func(p map[string]any) { p["power_mean_w"] = "12" }},
		{"count", func(p map[string]any) { p["sample_count"] = 1.5 }},
		{"null", func(p map[string]any) { p["coverage_s"] = nil }},
		{"negative", func(p map[string]any) { p["negative_energy_estimate_wh"] = -1 }},
		{"window", func(p map[string]any) { p["window_end_elapsed_s"] = 1 }},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			p := fixture("grid")
			tt.change(p)
			if _, e := Decode(topic("grid"), raw(t, p)); e == nil {
				t.Fatal("accepted invalid data")
			}
		})
	}
}
func TestInvalidEnvelope(t *testing.T) {
	p := fixture("inverter")
	p["values"].(map[string]any)["battery_w"] = nil
	if _, e := Decode(topic("inverter"), raw(t, p)); e == nil {
		t.Fatal("accepted null inverter field")
	}
	for _, b := range [][]byte{[]byte(`{"source_id":"one","source_id":"two"}`), []byte(`{"unknown":{"x":1,"x":2}}`), []byte(`{"x":"\u0000"}`), []byte(`{"x":1e9999}`), []byte(`null`), []byte(`[]`), []byte(`{} {}`), []byte(strings.Repeat("a", MaxPayload+1))} {
		if _, e := Decode(topic("grid"), b); e == nil {
			t.Fatalf("accepted invalid payload %.50s", b)
		}
	}
	if _, e := Decode("vatiolens/v1/sql-probe/status", raw(t, fixture("grid"))); e == nil {
		t.Fatal("accepted status topic")
	}
}
func TestDifferentNanoseconds(t *testing.T) {
	p := fixture("grid")
	r, e := Decode(topic("grid"), raw(t, p))
	if e != nil {
		t.Fatal(e)
	}
	p["timestamp_utc"] = "2026-12-06T16:00:00.123456790Z"
	p["message_id"] = strings.Repeat("b", 64)
	s, e := Decode(topic("grid"), raw(t, p))
	if e != nil {
		t.Fatal(e)
	}
	if !r.ObservedAt.Equal(s.ObservedAt) || s.ObservedNS-r.ObservedNS != 1 || r.ID == s.ID {
		t.Fatal("lost exact timestamp or identity")
	}
}
