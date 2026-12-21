//go:build linux

package durable

import (
	"bytes"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestLatencyBoundariesAndOutcomes(t *testing.T) {
	var m latencyMetrics
	now := time.Date(2026, 12, 11, 16, 26, 0, 123, time.UTC)
	for _, d := range latencyBounds {
		m.record(now, d, "ok")
		m.record(now, d+time.Nanosecond, "full")
	}
	m.record(now, 2*time.Second, "uncertain")
	w := m.take()
	if w.attempts != 17 || w.ok != 8 || w.full != 8 || w.uncertain != 1 || w.max != 2*time.Second || w.slow != 7 || w.omitted != 0 {
		t.Fatal(w)
	}
	want := [9]uint64{1, 2, 2, 2, 2, 2, 2, 2, 2}
	if w.buckets != want {
		t.Fatal(w.buckets, want)
	}
	if m.take().attempts != 0 {
		t.Fatal("window not reset")
	}
}

func TestLatencyBoundedSlowEvents(t *testing.T) {
	var m latencyMetrics
	now := time.Date(2026, 12, 11, 17, 26, 0, 0, time.FixedZone("CET", 3600))
	for i := 0; i < 20; i++ {
		m.record(now.Add(time.Duration(i)*time.Second), 1500*time.Millisecond, "ok")
	}
	var out bytes.Buffer
	m.report(&out, now.Add(time.Minute), "segment")
	v := out.String()
	if !strings.Contains(v, "utc=2026-12-11T16:27:00Z format=segment attempts=20 ok=20") || !strings.Contains(v, "gt_1000000=20 max_us=1500000 slow_ge_200000=20 slow_omitted=12") || strings.Count(v, "SPOOL_SLOW ") != 8 || !strings.Contains(v, "completed_utc=2026-12-11T16:26:00Z format=segment offer_us=1500000 outcome=ok") {
		t.Fatal(v)
	}
	out.Reset()
	m.report(&out, now, "")
	if !strings.Contains(out.String(), "format=file attempts=0") || strings.Contains(out.String(), "SPOOL_SLOW ") {
		t.Fatal(out.String())
	}
}

func TestLatencyConcurrentSnapshots(t *testing.T) {
	var m latencyMetrics
	var wg sync.WaitGroup
	for i := 0; i < 4; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 1000; j++ {
				m.record(time.Now(), 10*time.Millisecond, "ok")
			}
		}()
	}
	done := make(chan struct{})
	go func() { wg.Wait(); close(done) }()
	var total uint64
	for {
		select {
		case <-done:
			total += m.take().attempts
			if total != 4000 {
				t.Fatal(total)
			}
			return
		default:
			w := m.take()
			if w.attempts != w.ok || w.attempts != w.buckets[1] {
				t.Fatal(w)
			}
			total += w.attempts
		}
	}
}
