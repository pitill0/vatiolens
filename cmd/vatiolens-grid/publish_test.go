package main

import (
	"bytes"
	"encoding/json"
	"testing"
)

func TestPayload(t *testing.T) {
	p := []byte(`{"schema_version":1,"source_id":"grid-meter-01","window_start_elapsed_s":0,"window_end_elapsed_s":1,"timestamp_utc":"2026-12-03T11:00:00Z","sample_count":9,"sign_convention":"unverified","coverage_fraction":1}`)
	a, e := payload(p, "grid-meter-01")
	if e != nil {
		t.Fatal(e)
	}
	b, e := payload(p, "grid-meter-01")
	if e != nil || !bytes.Equal(a, b) {
		t.Fatal("unstable ID", e)
	}
	var v envelope
	if e = json.Unmarshal(a, &v); e != nil || len(v.MessageID) != 64 || v.Count != 9 {
		t.Fatal(v, e)
	}
	if _, e = payload(p, "other"); e == nil {
		t.Fatal("wrong source accepted")
	}
	if _, e = payload([]byte(`{}`), "grid-meter-01"); e == nil {
		t.Fatal("invalid accepted")
	}
}

func TestPublishRequiresBroker(t *testing.T) {
	for _, args := range [][]string{nil, {"--broker="}} {
		err := publishRun(args)
		if err == nil || err.Error() != "--broker is required" {
			t.Fatalf("expected missing broker error, got %v", err)
		}
	}
}
