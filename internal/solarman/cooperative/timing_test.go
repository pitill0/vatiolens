package cooperative

import (
	"testing"
	"time"
	"vatiolens/internal/solarman/observer"
)

func TestTimingRecovery(t *testing.T) {
	p := Default()
	base := time.Unix(1000, 0)
	var a observer.Activity
	var r timingRecovery
	// Actual trace anomaly at the third cycle, then synthetic normal cycles.
	offsets := []time.Duration{0, 30 * time.Second, 64*time.Second + 200*time.Millisecond, 90 * time.Second, 120 * time.Second, 150 * time.Second}
	for i, d := range offsets {
		for j, n := range []uint16{110, 100, 30} {
			a.Add(observer.Frame{At: base.Add(d + time.Duration(j)*300*time.Millisecond), Sequence: byte(250 + i*3 + j), Count: n})
		}
		if i < 2 {
			continue
		}
		now := a.Cycles[len(a.Cycles)-1].Last
		skip, err := r.evaluate(Decide(a, now, p), now, p.Observe)
		if err != nil || skip != (i < 5) {
			t.Fatalf("cycle %d skip=%v err=%v", i, skip, err)
		}
		a = retainActivity(a)
	}
	if r.skipped != 0 {
		t.Fatal("recovery not cleared")
	}
}
func TestTimingLimits(t *testing.T) {
	now := time.Unix(1000, 0)
	d := Decision{Mode: "blocked", Reason: "unstable period"}
	var r timingRecovery
	for i := 0; i < 3; i++ {
		if skip, e := r.evaluate(d, now.Add(time.Duration(i)*time.Second), 100*time.Second); !skip || e != nil {
			t.Fatal(skip, e)
		}
	}
	if _, e := r.evaluate(d, now.Add(3*time.Second), 100*time.Second); e == nil {
		t.Fatal("unbounded skips")
	}
	r = timingRecovery{}
	r.evaluate(d, now, time.Second)
	if _, e := r.evaluate(Decision{Mode: "cooperative-candidate"}, now.Add(time.Second), time.Second); e == nil {
		t.Fatal("late recovery")
	}
	r = timingRecovery{}
	if _, e := r.evaluate(Decision{Mode: "blocked", Reason: "unknown or incomplete pattern"}, now, time.Second); e == nil {
		t.Fatal("unknown accepted")
	}
}

func TestTimingQuietBudget(t *testing.T) {
	p := Default()
	now := time.Unix(1000, 0)
	var a observer.Activity
	for i := 0; i < 3; i++ {
		for j, n := range []uint16{110, 100, 30} {
			a.Add(observer.Frame{At: now.Add(time.Duration(i-2)*30*time.Second + time.Duration(j)*time.Millisecond), Sequence: byte(i*3 + j), Count: n})
		}
	}
	d := Decide(a, now.Add(8*time.Second), p)
	if d.Reason != "insufficient quiet budget" {
		t.Fatal(d)
	}
	var r timingRecovery
	if skip, e := r.evaluate(d, now.Add(8*time.Second), p.Observe); !skip || e != nil {
		t.Fatal(skip, e)
	}
}
