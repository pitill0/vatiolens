package inverter

import (
	"bufio"
	"bytes"
	"encoding/json"
	"os"
	"testing"
	"time"
)

func TestReplay(t *testing.T) {
	m := map[string]float64{}
	for _, k := range fields {
		m[k] = 1
	}
	m["battery_w"] = -700
	s := map[string]any{"timestamp_utc": "2026-12-04T13:04:10Z", "correlation": "candidate-only", "sign_convention": "unverified", "decision": map[string]string{"Mode": "cooperative-candidate"}, "values": m}
	b, _ := json.Marshal(s)
	p, e := ReplayPayload(b, "demo-inverter-01")
	if e != nil {
		t.Fatal(e)
	}
	q, e := ReplayPayload(b, "demo-inverter-01")
	if e != nil || !bytes.Equal(p, q) {
		t.Fatal("unstable payload")
	}
	if _, e = ReplayPayload(b, "inverter-01"); e == nil {
		t.Fatal("production source accepted")
	}
	delete(m, "pv1_w")
	b, _ = json.Marshal(s)
	if _, e = ReplayPayload(b, "demo-inverter-01"); e == nil {
		t.Fatal("missing field accepted")
	}
}
func TestCapture(t *testing.T) {
	path := os.Getenv("VATIOLENS_INVERTER_REPLAY")
	if path == "" {
		t.Skip("no capture")
	}
	f, e := os.Open(path)
	if e != nil {
		t.Fatal(e)
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	n := 0
	ids := map[string]bool{}
	for sc.Scan() {
		p, e := ReplayPayload(sc.Bytes(), "demo-inverter-035d")
		if e != nil {
			t.Fatal(e)
		}
		var v struct {
			ID     string             `json:"message_id"`
			Values map[string]float64 `json:"values"`
		}
		if e = json.Unmarshal(p, &v); e != nil || len(v.Values) != 18 || ids[v.ID] {
			t.Fatal("invalid output", e)
		}
		ids[v.ID] = true
		n++
	}
	if sc.Err() != nil || n != 57 {
		t.Fatal(n, sc.Err())
	}
	t.Logf("%d snapshots / %d fields", n, n*18)
}

func TestRejectInvalid(t *testing.T) {
	m := map[string]any{}
	for _, k := range fields {
		m[k] = 1
	}
	s := map[string]any{"timestamp_utc": "2026-12-04T13:04:10Z", "correlation": "candidate-only", "sign_convention": "unverified", "decision": map[string]string{"Mode": "cooperative-candidate"}, "values": m}
	m["pv1_w"] = nil
	b, _ := json.Marshal(s)
	if _, e := ReplayPayload(b, "demo-inverter-01"); e == nil {
		t.Fatal("null accepted")
	}
	m["pv1_w"] = 1
	s["correlation"] = "verified"
	b, _ = json.Marshal(s)
	if _, e := ReplayPayload(b, "demo-inverter-01"); e == nil {
		t.Fatal("unsupported correlation accepted")
	}
}

func TestLive(t *testing.T) {
	m := map[string]float64{}
	for _, k := range fields {
		m[k] = 1
	}
	at := time.Date(2026, 12, 4, 0, 0, 0, 1, time.UTC)
	a, e := LivePayload("inverter-01", at, "cooperative-candidate", "candidate-only", m)
	if e != nil {
		t.Fatal(e)
	}
	b, e := LivePayload("inverter-01", at, "cooperative-candidate", "candidate-only", m)
	if e != nil || !bytes.Equal(a, b) {
		t.Fatal("unstable live payload")
	}
	if _, e = LivePayload("inverter-01", at, "cooperative-candidate", "verified", m); e == nil {
		t.Fatal("verified accepted")
	}
}
