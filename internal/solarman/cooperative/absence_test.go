package cooperative

import (
	"context"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"testing"
	"time"
	"vatiolens/internal/solarman/simulator"
	"vatiolens/internal/solarman/trace"
)

func TestObservationAbsence(t *testing.T) {
	for _, tc := range []struct {
		name   string
		counts []uint16
		retry  bool
	}{
		{"silence", nil, true}, {"incomplete", []uint16{110}, true}, {"invalid", []uint16{100}, false}, {"insufficient", []uint16{110, 100, 30}, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, s := net.Pipe()
			defer s.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
			defer cancel()
			go func() {
				for i, n := range tc.counts {
					if _, e := s.Write(simulator.Response(123, byte(i), n)); e != nil {
						return
					}
				}
			}()
			p := Policy{Observe: 100 * time.Millisecond, Period: 50 * time.Millisecond, Jitter: 5 * time.Millisecond, Guard: 5 * time.Millisecond, Acquire: 20 * time.Millisecond, Request: 10 * time.Millisecond}
			n, e := RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
				if v.Direction == "tx" {
					t.Error("unexpected transmission")
				}
				return nil
			}, 1, time.Now().Add(time.Second), func(Result) error { t.Error("unexpected publish"); return nil })
			if n != 0 || e == nil || errors.Is(e, ErrExternalCycleUnavailable) != tc.retry {
				t.Fatal(n, e)
			}
		})
	}
}

func TestSeriesMissingNextCycle(t *testing.T) {
	c, s := net.Pipe()
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	p := Policy{Observe: time.Second, Period: 100 * time.Millisecond, Jitter: 40 * time.Millisecond, Guard: 5 * time.Millisecond, Acquire: 30 * time.Millisecond, Request: 20 * time.Millisecond}
	done := make(chan error, 1)
	go func() {
		for i := 0; i < 3; i++ {
			if i > 0 {
				time.Sleep(p.Period)
			}
			for j, n := range []uint16{110, 100, 30} {
				if _, e := s.Write(simulator.Response(123, byte(i*3+j), n)); e != nil {
					done <- e
					return
				}
			}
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
		done <- nil
	}()
	tx, published := 0, 0
	n, e := RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
		if v.Direction == "tx" {
			tx++
		}
		return nil
	}, 2, time.Now().Add(3*time.Second), func(Result) error { published++; return nil })
	if se := <-done; se != nil {
		t.Fatal(se)
	}
	if n != 1 || published != 1 || tx != 2 || !errors.Is(e, ErrExternalCycleUnavailable) {
		t.Fatal(n, published, tx, e)
	}
}
