package aggregate

import (
	"math"
	"testing"
	"time"
)

func closeEnough(t *testing.T, a, b float64) {
	t.Helper()
	if math.Abs(a-b) > 1e-9 {
		t.Fatalf("got %g want %g", a, b)
	}
}
func TestCrossZeroAndBoundary(t *testing.T) {
	e, _ := New(time.Second, 2*time.Second, "test")
	e.Add(Sample{Elapsed: .5, Power: 100})
	ws, err := e.Add(Sample{Elapsed: 1.5, Power: -100})
	if err != nil || len(ws) != 1 {
		t.Fatal(ws, err)
	}
	closeEnough(t, ws[0].Positive, 25.0/3600)
	closeEnough(t, ws[0].Coverage, .5)
	w := e.Finish()[0]
	closeEnough(t, w.Negative, 25.0/3600)
	closeEnough(t, w.Coverage, .5)
}
func TestGapAndSession(t *testing.T) {
	e, _ := New(time.Second, 500*time.Millisecond, "test")
	e.Add(Sample{Elapsed: .1, Power: 100, Session: 1})
	e.Add(Sample{Elapsed: .2, Power: 100, Session: 2})
	ws, _ := e.Add(Sample{Elapsed: 2, Power: 100, Session: 2})
	if len(ws) != 1 || ws[0].Coverage != 0 || ws[0].Discontinuities != 1 {
		t.Fatal(ws)
	}
	w := e.Finish()[0]
	if w.Discontinuities != 1 || w.Coverage != 0 {
		t.Fatal(w)
	}
}
func TestConstantAndDuplicate(t *testing.T) {
	e, _ := New(time.Second, 500*time.Millisecond, "test")
	for _, s := range []float64{0, .25, .25, .5, .75} {
		e.Add(Sample{Elapsed: s, Power: 360})
	}
	ws, _ := e.Add(Sample{Elapsed: 1, Power: 360})
	w := ws[0]
	closeEnough(t, w.Positive, .1)
	closeEnough(t, w.Fraction, 1)
	if w.Count != 5 || w.Quality != "valid" {
		t.Fatal(w)
	}
}
func TestInvalid(t *testing.T) {
	e, _ := New(time.Second, 500*time.Millisecond, "test")
	if _, err := e.Add(Sample{Power: math.NaN()}); err == nil {
		t.Fatal("accepted NaN")
	}
	e.Add(Sample{Elapsed: 1})
	if _, err := e.Add(Sample{Elapsed: 0}); err == nil {
		t.Fatal("accepted reverse time")
	}
}
