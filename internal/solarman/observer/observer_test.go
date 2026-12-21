package observer

import (
	"bytes"
	"os"
	"testing"
	"time"
	"vatiolens/internal/solarman"
	"vatiolens/internal/solarman/simulator"
)

func TestInspect(t *testing.T) {
	b := simulator.Response(123, 255, 110)
	f, ok := Inspect(b, 123, 1, time.Now())
	if !ok || f.Count != 110 || f.Sequence != 255 {
		t.Fatal(f, ok)
	}
	b[29] ^= 1
	if _, ok = Inspect(b, 123, 1, time.Now()); ok {
		t.Fatal("corruption")
	}
	f, ok = Inspect(simulator.Control(123), 123, 1, time.Now())
	if !ok || !f.Control {
		t.Fatal(f)
	}
}

func TestSilentCapture(t *testing.T) {
	path := os.Getenv("VATIOLENS_SILENT_FIXTURE")
	if path == "" {
		t.Skip("private capture not supplied")
	}
	b, e := os.ReadFile(path)
	if e != nil {
		t.Fatal(e)
	}
	r := bytes.NewReader(b)
	var a Activity
	controls := 0
	for r.Len() > 0 {
		raw, e := solarman.ReadFrame(r)
		if e != nil {
			t.Fatal(e)
		}
		f, ok := Inspect(raw, 2974790153, 1, time.Now())
		if !ok {
			t.Fatal("invalid frame")
		}
		if f.Control {
			controls++
		}
		a.Add(f)
	}
	if !a.Complete() || len(a.Cycles) != 10 || a.Responses != 30 || controls != 3 {
		t.Fatal(a, controls)
	}
	t.Log("30 responses, 3 controls, 10 complete fingerprints")
}
