//go:build linux

package durable

import (
	"fmt"
	"io"
	"sync"
	"time"
)

// Fixed, disjoint upper bounds in microseconds (last bucket is overflow).
// Compare the duration itself rather than rounded/truncated microseconds.
var latencyBounds = [...]time.Duration{5 * time.Millisecond, 10 * time.Millisecond, 25 * time.Millisecond, 50 * time.Millisecond, 100 * time.Millisecond, 200 * time.Millisecond, 500 * time.Millisecond, time.Second}

const slowThreshold = 200 * time.Millisecond
const slowLimit = 8

type slowOffer struct {
	completed time.Time
	elapsed   time.Duration
	outcome   string
}
type latencyWindow struct {
	buckets                                      [len(latencyBounds) + 1]uint64
	attempts, ok, full, uncertain, slow, omitted uint64
	max                                          time.Duration
	events                                       [slowLimit]slowOffer
	eventCount                                   int
}
type latencyMetrics struct {
	mu     sync.Mutex
	window latencyWindow
}

// record runs only on the persistence worker, never on the acquisition path.
// No disk, network or logging is performed under this lock.
func (m *latencyMetrics) record(completed time.Time, elapsed time.Duration, outcome string) {
	m.mu.Lock()
	defer m.mu.Unlock()
	w := &m.window
	w.attempts++
	switch outcome {
	case "ok":
		w.ok++
	case "full":
		w.full++
	default:
		w.uncertain++
	}
	i := 0
	for i < len(latencyBounds) && elapsed > latencyBounds[i] {
		i++
	}
	w.buckets[i]++
	if elapsed > w.max {
		w.max = elapsed
	}
	if elapsed >= slowThreshold {
		w.slow++
		if w.eventCount < len(w.events) {
			w.events[w.eventCount] = slowOffer{completed.UTC(), elapsed, outcome}
			w.eventCount++
		} else {
			w.omitted++
		}
	}
}

func (m *latencyMetrics) take() latencyWindow {
	m.mu.Lock()
	defer m.mu.Unlock()
	w := m.window
	m.window = latencyWindow{}
	return w
}

// Only the monitor (or Finish after the monitor exits) emits these lines.
// Retain the old SPOOL_STATE and SPOOL_RETAINED formats unchanged.
func (m *latencyMetrics) report(out io.Writer, now time.Time, format string) {
	w := m.take()
	if format == "" {
		format = "file"
	}
	fmt.Fprintf(out, "SPOOL_LATENCY utc=%s format=%s attempts=%d ok=%d full=%d uncertain=%d b_0_5000=%d b_5000_10000=%d b_10000_25000=%d b_25000_50000=%d b_50000_100000=%d b_100000_200000=%d b_200000_500000=%d b_500000_1000000=%d gt_1000000=%d max_us=%d slow_ge_200000=%d slow_omitted=%d\n", now.UTC().Format(time.RFC3339Nano), format, w.attempts, w.ok, w.full, w.uncertain, w.buckets[0], w.buckets[1], w.buckets[2], w.buckets[3], w.buckets[4], w.buckets[5], w.buckets[6], w.buckets[7], w.buckets[8], w.max.Microseconds(), w.slow, w.omitted)
	for _, e := range w.events[:w.eventCount] {
		fmt.Fprintf(out, "SPOOL_SLOW completed_utc=%s format=%s offer_us=%d outcome=%s\n", e.completed.Format(time.RFC3339Nano), format, e.elapsed.Microseconds(), e.outcome)
	}
}
