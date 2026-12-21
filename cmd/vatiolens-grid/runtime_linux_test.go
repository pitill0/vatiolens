//go:build linux

package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"testing"
	"time"
	"vatiolens/internal/aggregate"
	"vatiolens/internal/modbus"
	"vatiolens/internal/publisher/durable"
	"vatiolens/internal/publisher/segment"
	"vatiolens/internal/publisher/spool"
)

func TestRuntimeEquivalent(t *testing.T) {
	const source = "grid-meter-01"
	engine, _ := aggregate.New(time.Second, 500*time.Millisecond, source)
	reference, _ := aggregate.New(time.Second, 500*time.Millisecond, source)
	base := time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)
	var want, got [][]byte
	appendWindows := func(ws []aggregate.Window) {
		for _, w := range ws {
			raw, e := json.Marshal(w)
			if e != nil {
				t.Fatal(e)
			}
			p, e := payload(raw, source)
			if e != nil {
				t.Fatal(e)
			}
			want = append(want, p)
		}
	}
	acquire := func(ctx context.Context, emit func(liveSample) error) error {
		for i := 0; i < 30; i++ {
			s := liveSample{modbus.Sample{Elapsed: float64(i) / 10, Power: float32(i-15) / 7}, base.Add(time.Duration(i) * 100 * time.Millisecond), 1, "unverified"}
			raw, e := json.Marshal(s)
			if e != nil {
				return e
			}
			var a aggregate.Sample
			if e = json.Unmarshal(raw, &a); e != nil {
				return e
			}
			ws, e := reference.Add(a)
			if e != nil {
				return e
			}
			appendWindows(ws)
			if e = emit(s); e != nil {
				return e
			}
		}
		appendWindows(reference.Finish())
		return nil
	}
	err := runPipeline(context.Background(), engine, source, 120, time.Second, acquire, func(p []byte) error { got = append(got, p); return nil }, func() {})
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != len(want) || len(got) != 3 {
		t.Fatal(len(got), len(want))
	}
	for i := range got {
		if !bytes.Equal(got[i], want[i]) {
			t.Fatalf("window %d differs\n%s\n%s", i, got[i], want[i])
		}
	}
}

// The production grid callback must continue aggregating when MQTT is offline.
func TestRuntimeDurableOffline(t *testing.T) {
	const source = "grid-meter-01"
	engine, _ := aggregate.New(time.Second, 500*time.Millisecond, source)
	base := time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)
	dir := t.TempDir()
	if e := os.Chmod(dir, 0700); e != nil {
		t.Fatal(e)
	}
	c := durable.Config{Dir: dir, Limits: spool.Limits{MaxRecords: 120, MaxBytes: 1 << 20, ReserveBytes: 4096}}
	acquire := func(ctx context.Context, emit func(liveSample) error) error {
		for i := 0; i < 30; i++ {
			if e := emit(liveSample{modbus.Sample{Elapsed: float64(i) / 10, Power: 10}, base.Add(time.Duration(i) * 100 * time.Millisecond), 1, "unverified"}); e != nil {
				return e
			}
		}
		return nil
	}
	err := runPipelineConfigured(context.Background(), engine, source, 120, time.Millisecond, acquire, func([]byte) error { return errors.New("offline") }, func() {}, c, "test-scope")
	if err != nil {
		t.Fatal(err)
	}
	s, e := spool.Open(dir, "test-scope", c.Limits)
	if e != nil {
		t.Fatal(e)
	}
	defer s.Close()
	if s.State().Pending != 3 {
		t.Fatal(s.State())
	}
	s.Seal()
	var n int
	stats, e := s.Drain(context.Background(), func(p []byte) error {
		var v envelope
		if e := json.Unmarshal(p, &v); e != nil || v.Source != source || v.MessageID == "" {
			t.Fatal("invalid envelope", e)
		}
		n++
		return nil
	}, time.Millisecond)
	if e != nil || stats.Acked != 3 || n != 3 {
		t.Fatal(stats, e, n)
	}
}

func TestRuntimeSegmentOffline(t *testing.T) {
	const source = "grid-meter-01"
	engine, _ := aggregate.New(time.Second, 500*time.Millisecond, source)
	base := time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)
	dir := t.TempDir()
	if e := os.Chmod(dir, 0700); e != nil {
		t.Fatal(e)
	}
	c := durable.Config{Dir: dir, Format: "segment", Limits: spool.Limits{MaxRecords: 120, MaxBytes: 1 << 20, ReserveBytes: 4096}}
	acquire := func(ctx context.Context, emit func(liveSample) error) error {
		for i := 0; i < 30; i++ {
			if e := emit(liveSample{modbus.Sample{Elapsed: float64(i) / 10, Power: 10}, base.Add(time.Duration(i) * 100 * time.Millisecond), 1, "unverified"}); e != nil {
				return e
			}
		}
		return nil
	}
	err := runPipelineConfigured(context.Background(), engine, source, 120, time.Millisecond, acquire, func([]byte) error { return errors.New("offline") }, func() {}, c, "test-scope")
	if err != nil {
		t.Fatal(err)
	}
	s, e := segment.Open(dir, "test-scope", c.Limits)
	if e != nil {
		t.Fatal(e)
	}
	defer s.Close()
	if s.State().Pending != 3 {
		t.Fatal(s.State())
	}
	s.Seal()
	var n int
	stats, e := s.Drain(context.Background(), func(p []byte) error {
		var v envelope
		if e := json.Unmarshal(p, &v); e != nil || v.Source != source || v.MessageID == "" {
			t.Fatal("invalid envelope", e)
		}
		n++
		return nil
	}, time.Millisecond)
	if e != nil || stats.Acked != 3 || n != 3 {
		t.Fatal(stats, e, n)
	}
}
