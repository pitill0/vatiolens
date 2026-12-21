package cooperative

import (
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"testing"
	"time"
	"vatiolens/internal/solarman/simulator"
	"vatiolens/internal/solarman/trace"
)

func TestTimingRecoveryRollover(t *testing.T) {
	for _, mode := range []string{"stable", "invalid", "silent", "unstable", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			c, s := net.Pipe()
			defer s.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			defer cancel()
			p := Policy{Observe: 800 * time.Millisecond, Period: 200 * time.Millisecond, Jitter: 50 * time.Millisecond, Guard: 10 * time.Millisecond, Acquire: 80 * time.Millisecond, Request: 60 * time.Millisecond}
			base := time.Now()
			done := make(chan error, 1)
			go func() {
				defer s.Close()
				offsets := []time.Duration{0, 200, 400, 680, 800, 1000, 1200}
				if mode == "unstable" {
					offsets[6] = 1280
				}
				for i, ms := range offsets {
					if i == 6 && (mode == "silent" || mode == "cancel") {
						// The cancel case is driven by the collector's third skip
						// event below, not by the peer finishing its last write.
						break
					}
					time.Sleep(time.Until(base.Add(ms * time.Millisecond)))
					counts := []uint16{110, 100, 30}
					if mode == "invalid" && i == 6 {
						counts = []uint16{100}
					}
					for j, n := range counts {
						if _, e := s.Write(simulator.Response(123, byte(i*3+j), n)); e != nil {
							done <- e
							return
						}
					}
					if i == 2 {
						for j := 0; j < 2; j++ {
							b := make([]byte, 36)
							if _, e := io.ReadFull(s, b); e != nil {
								done <- e
								return
							}
							if _, e := s.Write(simulator.Response(123, b[5], binary.BigEndian.Uint16(b[30:]))); e != nil {
								done <- e
								return
							}
						}
					}
				}
				s.SetReadDeadline(time.Now().Add(time.Second))
				b := make([]byte, 1)
				n, e := s.Read(b)
				if n != 0 || e != io.EOF {
					done <- fmt.Errorf("expected closure without transmission: %d %v", n, e)
					return
				}
				done <- nil
			}()
			tx, skips, rollovers, published := 0, 0, 0, 0
			cancelAtThirdSkip := false
			n, e := RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
				switch {
				case v.Direction == "tx":
					tx++
				case v.Class == "skip-cycle":
					skips++
					if mode == "cancel" && skips == 3 {
						cancelAtThirdSkip = true
						cancel()
					}
				case v.Class == "timing-recovery-rollover":
					rollovers++
				}
				return nil
			}, 10, base.Add(1100*time.Millisecond), func(Result) error { published++; return nil })
			if se := <-done; se != nil {
				t.Fatal(se)
			}
			if n != 1 || published != 1 || tx != 2 || skips != 3 || (mode == "stable" && (e != nil || rollovers != 1)) || (mode != "stable" && (e == nil || rollovers != 0)) {
				t.Fatal(n, published, tx, skips, rollovers, e)
			}
			if mode == "cancel" && (!cancelAtThirdSkip || !errors.Is(ctx.Err(), context.Canceled)) {
				t.Fatalf("cancellation did not occur at the third skip: triggered=%t ctx=%v", cancelAtThirdSkip, ctx.Err())
			}
			if mode == "unstable" && !strings.Contains(e.Error(), "skip budget exhausted") {
				t.Fatal(e)
			}
			if errors.Is(e, ErrInitialPatternRejected) {
				t.Fatalf("timing recovery must not reopen initial pattern budget: %v", e)
			}
			if errors.Is(e, ErrFreshCycleUnavailable) != (mode == "silent") {
				t.Fatalf("unexpected fresh-cycle classification for %s: %v", mode, e)
			}
		})
	}
}
