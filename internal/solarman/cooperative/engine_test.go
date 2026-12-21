package cooperative

import (
	"context"
	"encoding/binary"
	"io"
	"net"
	"testing"
	"time"
	"vatiolens/internal/solarman/observer"
	"vatiolens/internal/solarman/simulator"
	"vatiolens/internal/solarman/trace"
)

func TestPolicy(t *testing.T) {
	p := Default()
	now := time.Now()
	var a observer.Activity
	if Decide(a, now, p).Mode != "direct-candidate" {
		t.Fatal("silent")
	}
	for i := 0; i < 3; i++ {
		for j, n := range []uint16{110, 100, 30} {
			a.Add(observer.Frame{At: now.Add(time.Duration(i-2)*30*time.Second + time.Duration(j)*time.Millisecond), Sequence: byte(i*3 + j), Count: n})
		}
	}
	if Decide(a, now.Add(time.Second), p).Mode != "cooperative-candidate" {
		t.Fatal("pattern")
	}
	if Decide(a, now.Add(20*time.Second), p).Mode != "blocked" {
		t.Fatal("late")
	}
	a.Add(observer.Frame{Count: 42})
	if Decide(a, now, p).Mode != "blocked" {
		t.Fatal("unknown")
	}
}
func TestSocket(t *testing.T) {
	for _, mode := range []string{"complete", "foreign", "collision", "timeout", "partial", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			c, s := net.Pipe()
			defer s.Close()
			ctx, cancel := context.WithTimeout(context.Background(), time.Second)
			defer cancel()
			p := Default()
			p.Observe = 20 * time.Millisecond
			p.Request = 40 * time.Millisecond
			p.Acquire = 100 * time.Millisecond
			done := make(chan struct{})
			go func() {
				defer close(done)
				defer s.Close()
				for i := 0; i < 2; i++ {
					b := make([]byte, 36)
					if _, e := io.ReadFull(s, b); e != nil {
						return
					}
					seq := b[5]
					n := binary.BigEndian.Uint16(b[30:])
					if mode == "cancel" {
						cancel()
						return
					}
					if mode == "timeout" {
						time.Sleep(70 * time.Millisecond)
						return
					}
					if mode == "foreign" {
						seq++
					}
					if mode == "collision" {
						n++
					}
					if mode == "partial" {
						s.Write(simulator.Response(123, seq, n)[:20])
						return
					}
					if _, e := s.Write(simulator.Control(123)); e != nil {
						return
					}
					if _, e := s.Write(simulator.Response(123, seq, n)); e != nil {
						return
					}
				}
			}()
			var events []trace.Event
			r, e := Run(ctx, c, 123, 1, p, func(v trace.Event) error { events = append(events, v); return nil })
			<-done
			if mode == "complete" {
				if e != nil || len(r.Values) != 18 || r.Correlation != "candidate-only" || len(events) != 7 {
					t.Fatal(r, e, len(events))
				}
			} else if e == nil || r.Values != nil {
				t.Fatal(r, e)
			}
		})
	}
}
