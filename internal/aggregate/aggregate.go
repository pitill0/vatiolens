// Package aggregate estimates signed energy over monotonic time windows.
package aggregate

import (
	"fmt"
	"math"
	"sort"
	"time"
)

type Sample struct {
	Elapsed float64    `json:"elapsed_s"`
	Power   float64    `json:"grid_active_power_w"`
	Session int        `json:"session"`
	UTC     *time.Time `json:"timestamp_utc,omitempty"`
}
type Window struct {
	Version         int        `json:"schema_version"`
	Source          string     `json:"source_id"`
	Start           float64    `json:"window_start_elapsed_s"`
	End             float64    `json:"window_end_elapsed_s"`
	Timestamp       *time.Time `json:"timestamp_utc,omitempty"`
	Count           int        `json:"sample_count"`
	Mean            *float64   `json:"power_mean_w"`
	Min             *float64   `json:"power_min_w"`
	Max             *float64   `json:"power_max_w"`
	Last            *float64   `json:"power_last_w"`
	Positive        float64    `json:"positive_energy_estimate_wh"`
	Negative        float64    `json:"negative_energy_estimate_wh"`
	Coverage        float64    `json:"coverage_s"`
	Fraction        float64    `json:"coverage_fraction"`
	Quality         string     `json:"quality"`
	Sign            string     `json:"sign_convention"`
	Discontinuities int        `json:"discontinuities"`
	sum             float64
}
type Engine struct {
	width, gap int64
	source     string
	prev       *Sample
	prevNS     int64
	anchor     *time.Time
	windows    map[int64]*Window
}

func New(width, gap time.Duration, source string) (*Engine, error) {
	if width < 100*time.Millisecond || width > time.Hour || gap <= 0 || gap > time.Minute || source == "" {
		return nil, fmt.Errorf("invalid aggregation configuration")
	}
	return &Engine{width: int64(width), gap: int64(gap), source: source, windows: make(map[int64]*Window)}, nil
}
func (e *Engine) window(i int64) *Window {
	if w := e.windows[i]; w != nil {
		return w
	}
	w := &Window{Version: 1, Source: e.source, Start: float64(i*e.width) / 1e9, End: float64((i+1)*e.width) / 1e9, Sign: "unverified"}
	if e.anchor != nil {
		t := e.anchor.Add(time.Duration((i + 1) * e.width))
		w.Timestamp = &t
	}
	e.windows[i] = w
	return w
}
func ptr(v float64) *float64 { return &v }
func signed(a, b, seconds float64) (float64, float64) {
	if a >= 0 && b >= 0 {
		return (a + b) * seconds / 7200, 0
	}
	if a <= 0 && b <= 0 {
		return 0, -(a + b) * seconds / 7200
	}
	f := math.Abs(a) / (math.Abs(a) + math.Abs(b))
	if a > 0 {
		return a * seconds * f / 7200, -b * seconds * (1 - f) / 7200
	}
	return b * seconds * (1 - f) / 7200, -a * seconds * f / 7200
}
func (e *Engine) Add(s Sample) ([]Window, error) {
	if math.IsNaN(s.Elapsed) || math.IsInf(s.Elapsed, 0) || s.Elapsed < 0 || s.Elapsed > 1e8 || math.IsNaN(s.Power) || math.IsInf(s.Power, 0) || math.Abs(s.Power) > math.MaxFloat32 || s.Session < 0 {
		return nil, fmt.Errorf("invalid sample")
	}
	n := int64(math.Round(s.Elapsed * 1e9))
	i := n / e.width
	if e.prev != nil && (n < e.prevNS || s.Session < e.prev.Session) {
		return nil, fmt.Errorf("out of order sample")
	}
	if e.prev == nil && s.UTC != nil {
		a := s.UTC.Add(-time.Duration(n))
		e.anchor = &a
	}
	w := e.window(i)
	if w.Count == 0 {
		w.Min = ptr(s.Power)
		w.Max = ptr(s.Power)
	} else {
		if s.Power < *w.Min {
			w.Min = ptr(s.Power)
		}
		if s.Power > *w.Max {
			w.Max = ptr(s.Power)
		}
	}
	w.Count++
	w.sum += s.Power
	w.Last = ptr(s.Power)
	if e.prev != nil {
		dt := n - e.prevNS
		if s.Session != e.prev.Session || dt > e.gap {
			w.Discontinuities++
		} else if dt > 0 {
			for a := e.prevNS; a < n; {
				j := a / e.width
				b := (j + 1) * e.width
				if b > n {
					b = n
				}
				p := e.prev.Power + (s.Power-e.prev.Power)*float64(a-e.prevNS)/float64(dt)
				q := e.prev.Power + (s.Power-e.prev.Power)*float64(b-e.prevNS)/float64(dt)
				seg := e.window(j)
				seconds := float64(b-a) / 1e9
				pos, neg := signed(p, q, seconds)
				seg.Positive += pos
				seg.Negative += neg
				seg.Coverage += seconds
				a = b
			}
		}
	}
	e.prev = &s
	e.prevNS = n
	return e.flush(i), nil
}
func (e *Engine) flush(before int64) []Window {
	keys := make([]int64, 0, len(e.windows))
	for k := range e.windows {
		if k < before {
			keys = append(keys, k)
		}
	}
	sort.Slice(keys, func(i, j int) bool { return keys[i] < keys[j] })
	out := make([]Window, 0, len(keys))
	for _, k := range keys {
		w := e.windows[k]
		if w.Count > 0 {
			w.Mean = ptr(w.sum / float64(w.Count))
		}
		w.Fraction = math.Min(1, w.Coverage/(float64(e.width)/1e9))
		w.Quality = "partial"
		if w.Fraction >= 1-1e-9 && w.Discontinuities == 0 {
			w.Quality = "valid"
		}
		out = append(out, *w)
		delete(e.windows, k)
	}
	return out
}
func (e *Engine) Finish() []Window { return e.flush(math.MaxInt64) }
