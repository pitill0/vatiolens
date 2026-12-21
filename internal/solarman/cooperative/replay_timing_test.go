package cooperative

import (
	"encoding/json"
	"os"
	"testing"
	"vatiolens/internal/solarman/observer"
)

func TestTimingCapture035C6(t *testing.T) {
	path := os.Getenv("VATIOLENS_TIMING_FIXTURE")
	if path == "" {
		t.Skip("capture fixture not supplied")
	}
	b, e := os.ReadFile(path)
	if e != nil {
		t.Fatal(e)
	}
	var frames []observer.Frame
	if e = json.Unmarshal(b, &frames); e != nil {
		t.Fatal(e)
	}
	if len(frames) != 180 {
		t.Fatal(len(frames))
	}
	var a observer.Activity
	var r timingRecovery
	p := Default()
	acquired, skipped := 0, 0
	for _, f := range frames {
		a.Add(f)
		if !a.Complete() || len(a.Cycles) < 3 {
			continue
		}
		d := Decide(a, f.At, p)
		skip, e := r.evaluate(d, f.At, p.Observe)
		if e != nil {
			t.Fatalf("at %s: %v", f.At, e)
		}
		if skip {
			skipped++
			t.Logf("skip %s: %s", f.At, d.Reason)
		} else {
			acquired++
			if skipped > 0 && acquired == 20 {
				t.Logf("first recovery %s", f.At)
			}
		}
		a = retainActivity(a)
	}
	t.Logf("replay decisions: acquire=%d skip=%d", acquired, skipped)
	if acquired != 55 || skipped != 3 {
		t.Fatal(acquired, skipped)
	}
}
