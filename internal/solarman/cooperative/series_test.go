package cooperative

import (
	"context"
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"testing"
	"time"
	"vatiolens/internal/solarman/simulator"
	"vatiolens/internal/solarman/trace"
)

func TestSeries(t *testing.T) {
	for _, fail := range []bool{false, true} {
		c, s := net.Pipe()
		p := Policy{Observe: time.Second, Period: 100 * time.Millisecond, Jitter: 40 * time.Millisecond, Guard: 5 * time.Millisecond, Acquire: 30 * time.Millisecond, Request: 20 * time.Millisecond}
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		done := make(chan struct{})
		go func() {
			defer close(done)
			defer s.Close()
			for i := 0; i < 4; i++ {
				if i > 0 {
					time.Sleep(100 * time.Millisecond)
				}
				for j, n := range []uint16{110, 100, 30} {
					if _, e := s.Write(simulator.Response(123, byte(i*3+j), n)); e != nil {
						return
					}
				}
				if i < 2 {
					continue
				}
				for j := 0; j < 2; j++ {
					b := make([]byte, 36)
					if _, e := io.ReadFull(s, b); e != nil {
						return
					}
					seq := b[5]
					if fail && i == 3 {
						seq++
					}
					if _, e := s.Write(simulator.Response(123, seq, binary.BigEndian.Uint16(b[30:]))); e != nil {
						return
					}
				}
			}
		}()
		got := 0
		n, e := RunSeries(ctx, c, 123, 1, p, nil, 2, time.Now().Add(2*time.Second), func(r Result) error { got++; return nil })
		cancel()
		<-done
		if (!fail && (e != nil || n != 2 || got != 2)) || (fail && (e == nil || n != 1 || got != 1)) {
			t.Fatal(fail, n, got, e)
		}
	}
}

// A late external cycle must not trigger writes. Three clean fingerprints
// following the anomaly permit a new acquisition on the original connection.
func TestSeriesTimingSkip(t *testing.T) {
	c, s := net.Pipe()
	defer s.Close()
	p := Policy{Observe: 2 * time.Second, Period: 200 * time.Millisecond, Jitter: 50 * time.Millisecond, Guard: 10 * time.Millisecond, Acquire: 80 * time.Millisecond, Request: 60 * time.Millisecond}
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	done := make(chan error, 1)
	go func() {
		defer s.Close()
		base := time.Now()
		offsets := []time.Duration{0, 200 * time.Millisecond, 400 * time.Millisecond, 680 * time.Millisecond, 800 * time.Millisecond, 1000 * time.Millisecond, 1200 * time.Millisecond}
		for i, offset := range offsets {
			time.Sleep(time.Until(base.Add(offset)))
			for j, n := range []uint16{110, 100, 30} {
				if _, e := s.Write(simulator.Response(123, byte(250+i*3+j), n)); e != nil {
					done <- e
					return
				}
			}
			if i < 2 {
				continue
			}
			if i >= 3 && i <= 5 {
				s.SetReadDeadline(time.Now().Add(25 * time.Millisecond))
				b := make([]byte, 1)
				n, e := s.Read(b)
				s.SetReadDeadline(time.Time{})
				if n != 0 || e == nil {
					done <- fmt.Errorf("unexpected transmission during skipped cycle %d", i)
					return
				}
				if ne, ok := e.(net.Error); !ok || !ne.Timeout() {
					done <- e
					return
				}
				continue
			}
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
		done <- nil
	}()
	skips := 0
	n, e := RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
		if v.Class == "skip-cycle" {
			skips++
		}
		return nil
	}, 2, time.Now().Add(4*time.Second), func(Result) error { return nil })
	cancel()
	se := <-done
	if e != nil || se != nil || n != 2 || skips != 3 {
		t.Fatal(n, skips, e, se)
	}
}
