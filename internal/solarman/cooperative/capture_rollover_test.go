package cooperative

import (
	"context"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"os"
	"strings"
	"testing"
	"time"
	"vatiolens/internal/solarman/observer"
	"vatiolens/internal/solarman/trace"
)

// Private capture is supplied externally; no real meter data in the repository.
// First five cycles are exact captured frames/times. Two hypothetical stable
// cycles are appended, explicitly synthetic, to exercise recovery beyond EOF.
func TestCapturedRollover035E6A15D(t *testing.T) {
	path := os.Getenv("VATIOLENS_ROLLOVER_FIXTURE")
	if path == "" {
		t.Skip("private capture fixture not supplied")
	}
	raw, e := os.ReadFile(path)
	if e != nil {
		t.Fatal(e)
	}
	var fixture struct {
		Frames []struct {
			Us  int64
			Hex string
		}
		Own []string
	}
	if e = json.Unmarshal(raw, &fixture); e != nil {
		t.Fatal(e)
	}
	if len(fixture.Frames) != 15 || len(fixture.Own) != 2 {
		t.Fatal("fixture size")
	}
	decode := func(h string) []byte {
		b, e := hex.DecodeString(h)
		if e != nil {
			panic(e)
		}
		return b
	}
	first := decode(fixture.Frames[0].Hex)
	if len(first) < 11 {
		t.Fatal("fixture serial missing")
	}
	serial := binary.LittleEndian.Uint32(first[7:11])
	type event struct {
		us   int64
		data []byte
	}
	var events []event
	p := Default()
	var a observer.Activity
	var r timingRecovery
	var decisions []string
	epoch := time.Unix(0, 0)
	for _, f := range fixture.Frames {
		b := decode(f.Hex)
		at := epoch.Add(time.Duration(f.Us) * time.Microsecond)
		v, ok := observer.Inspect(b, serial, 1, at)
		if !ok {
			t.Fatal("invalid captured frame")
		}
		a.Add(v)
		events = append(events, event{f.Us, b})
		if a.Complete() && len(a.Cycles) >= 3 {
			d := Decide(a, at, p)
			skip, err := r.evaluate(d, at, p.Observe)
			if err != nil {
				t.Fatal(err)
			}
			if skip {
				decisions = append(decisions, d.Reason)
			} else {
				decisions = append(decisions, d.Mode)
			}
			a = retainActivity(a)
		}
	}
	if strings.Join(decisions, ",") != "cooperative-candidate,unstable period,unstable period" {
		t.Fatal(decisions)
	}
	t.Log("exact captured timestamps:", decisions)
	resequence := func(b []byte, seq byte) []byte {
		b = append([]byte(nil), b...)
		b[5] = seq
		var sum byte
		for _, v := range b[1 : len(b)-2] {
			sum += v
		}
		b[len(b)-2] = sum
		return b
	}
	for cycle := 1; cycle <= 2; cycle++ {
		for _, f := range events[12:15] {
			events = append(events, event{f.us + int64(cycle)*30000000, resequence(f.data, f.data[5]+byte(cycle*3))})
		}
	}
	// Time compression only in test. Real policy ratios unchanged.
	const speed = 10
	scale := func(d time.Duration) time.Duration { return d / speed }
	p = Policy{scale(p.Observe), scale(p.Period), scale(p.Jitter), scale(p.Guard), scale(p.Acquire), scale(p.Request)}
	c, s := net.Pipe()
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	base := time.Now().Add(20 * time.Millisecond)
	done := make(chan error, 1)
	go func() {
		defer s.Close()
		for i, f := range events {
			timer := time.NewTimer(time.Until(base.Add(scale(time.Duration(f.us) * time.Microsecond))))
			select {
			case <-ctx.Done():
				timer.Stop()
				done <- ctx.Err()
				return
			case <-timer.C:
			}
			if _, err := s.Write(f.data); err != nil {
				done <- err
				return
			}
			if i == 8 {
				for j, h := range fixture.Own {
					b := make([]byte, 36)
					if _, err := io.ReadFull(s, b); err != nil {
						done <- err
						return
					}
					if b[27] != 3 || (j == 0 && (b[28] != 0 || b[29] != 3 || b[31] != 107)) || (j == 1 && (b[28] != 0 || b[29] != 150 || b[31] != 42)) {
						done <- fmt.Errorf("unexpected request %x", b)
						return
					}
					if _, err := s.Write(resequence(decode(h), b[5])); err != nil {
						done <- err
						return
					}
				}
			}
		}
		s.SetReadDeadline(time.Now().Add(2 * time.Second))
		b := make([]byte, 1)
		n, err := s.Read(b)
		if n != 0 || err != io.EOF {
			done <- fmt.Errorf("expected closure without another request: %d %v", n, err)
			return
		}
		done <- nil
	}()
	tx, skips, rollovers, published := 0, 0, 0, 0
	n, err := RunSeries(ctx, c, serial, 1, p, func(v trace.Event) error {
		if v.Direction == "tx" {
			tx++
		}
		if v.Class == "skip-cycle" {
			skips++
		}
		if v.Class == "timing-recovery-rollover" {
			rollovers++
		}
		return nil
	}, 10, base.Add(scale(160*time.Second)), func(v Result) error {
		if len(v.Values) != 18 {
			return fmt.Errorf("bad values")
		}
		published++
		return nil
	})
	if se := <-done; se != nil {
		t.Fatal(se)
	}
	if n != 1 || published != 1 || tx != 2 {
		t.Fatal(n, published, tx, err)
	}
	if err != nil || skips != 3 || rollovers != 1 {
		t.Fatal(skips, rollovers, err)
	}
	t.Logf("tx=%d publications=%d skips=%d rollover=%d err=%v", tx, published, skips, rollovers, err)
}
