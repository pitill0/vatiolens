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

// A fresh socket can see a suffix of the known cycle. Only three subsequent
// full cycles may authorize requests; a bad suffix or later mismatch cannot.
func TestInitialTailWire(t *testing.T) {
	for _, tc := range []struct {
		name                      string
		prefix                    []uint16
		seq                       []byte
		cycles                    int
		success, absence, corrupt bool
		controls, afterWrite      bool
		initialRejected           bool
	}{
		{name: "aligned", cycles: 3, success: true},
		{name: "tail30", prefix: []uint16{30}, seq: []byte{255}, cycles: 3, success: true},
		{name: "tail10030_wrap", prefix: []uint16{100, 30}, seq: []byte{255, 0}, cycles: 3, success: true},
		{name: "controls_between_tail_frames", prefix: []uint16{100, 30}, seq: []byte{1, 2}, cycles: 3, success: true, controls: true},
		{name: "no_realign_after_acquisition", cycles: 3, afterWrite: true},
		{name: "two_full_cycles_not_enough", prefix: []uint16{100, 30}, seq: []byte{1, 2}, cycles: 2, absence: true},
		{name: "tail_only", prefix: []uint16{30}, seq: []byte{1}, absence: true},
		{name: "incomplete_tail", prefix: []uint16{100}, seq: []byte{1}},
		{name: "wrong_tail_order", prefix: []uint16{100, 110}, seq: []byte{1, 2}},
		{name: "wrong_tail_sequence", prefix: []uint16{100, 30}, seq: []byte{1, 3}},
		{name: "repeated_tail", prefix: []uint16{30, 30}, seq: []byte{1, 2}},
		{name: "unexpected_after_tail", prefix: []uint16{30, 42}, seq: []byte{1, 2}},
		{name: "unknown_fingerprint", prefix: []uint16{42}, seq: []byte{1}, initialRejected: true},
		{name: "bad_crc", prefix: []uint16{30}, seq: []byte{1}, corrupt: true},
		{name: "mismatch_after_start", prefix: []uint16{110, 30}, seq: []byte{1, 2}, initialRejected: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, s := net.Pipe()
			defer s.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			defer cancel()
			p := Policy{Observe: 850 * time.Millisecond, Period: 180 * time.Millisecond, Jitter: 50 * time.Millisecond, Guard: 10 * time.Millisecond, Acquire: 50 * time.Millisecond, Request: 40 * time.Millisecond}
			peer := make(chan error, 1)
			go func() {
				defer s.Close()
				s.SetDeadline(time.Now().Add(3 * time.Second))
				if tc.controls {
					if _, e := s.Write(simulator.Control(123)); e != nil {
						peer <- e
						return
					}
				}
				for i, n := range tc.prefix {
					b := simulator.Response(123, tc.seq[i], n)
					if tc.corrupt {
						// Damage Modbus data, preserving the outer checksum so
						// the inner CRC check must reject it.
						old := b[29]
						b[29] ^= 1
						b[len(b)-2] += b[29] - old
					}
					if _, e := s.Write(b); e != nil {
						peer <- e
						return
					}
					if tc.controls {
						if _, e := s.Write(simulator.Control(123)); e != nil {
							peer <- e
							return
						}
					}
				}
				base := time.Now().Add(30 * time.Millisecond)
				for i := 0; i < tc.cycles; i++ {
					time.Sleep(time.Until(base.Add(time.Duration(i) * p.Period)))
					for j, n := range []uint16{110, 100, 30} {
						if _, e := s.Write(simulator.Response(123, byte(10+i*3+j), n)); e != nil {
							peer <- e
							return
						}
					}
				}
				if tc.success || tc.afterWrite {
					for i := 0; i < 2; i++ {
						b := make([]byte, 36)
						if _, e := io.ReadFull(s, b); e != nil {
							peer <- e
							return
						}
						for _, reserved := range tc.seq {
							if b[5] == reserved {
								peer <- fmt.Errorf("reused tail sequence")
								return
							}
						}
						if _, e := s.Write(simulator.Response(123, b[5], binary.BigEndian.Uint16(b[30:]))); e != nil {
							peer <- e
							return
						}
					}
				}
				if tc.afterWrite {
					time.Sleep(time.Until(base.Add(3 * p.Period)))
					if _, e := s.Write(simulator.Response(123, 25, 30)); e != nil {
						peer <- e
						return
					}
				}
				n, e := s.Read(make([]byte, 1))
				if n != 0 || !errors.Is(e, io.EOF) {
					peer <- fmt.Errorf("expected EOF without further transmission: %d %v", n, e)
					return
				}
				peer <- nil
			}()
			tx, published, complete, tail, rejected := 0, 0, 0, 0, 0
			limit := 1
			if tc.afterWrite {
				limit = 2
			}
			n, e := RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
				switch {
				case v.Class == "initial-cycle-tail":
					tail++
				case v.Class == "observation-pattern-rejected":
					rejected++
				case v.Direction == "rx" && v.Class == "unsolicited" && v.Count == 30:
					complete++
				case v.Direction == "tx":
					tx++
					if complete < 3 {
						t.Error("transmission before three full cycles")
					}
				}
				return nil
			}, limit, time.Now().Add(3*time.Second), func(Result) error { published++; return nil })
			if pe := <-peer; pe != nil {
				t.Fatal(pe)
			}
			if errors.Is(e, ErrInitialPatternRejected) != tc.initialRejected {
				t.Fatal("unexpected initial rejection classification", e)
			}
			if tc.afterWrite {
				if n != 1 || published != 1 || tx != 2 || tail != 0 || rejected != 1 || e == nil || !strings.Contains(e.Error(), "invalid external cycle pattern") {
					t.Fatal(n, published, tx, tail, rejected, e)
				}
				return
			}
			if tc.success {
				if n != 1 || published != 1 || tx != 2 || e != nil || tail != len(tc.prefix) || complete != 3 {
					t.Fatal(n, published, tx, e, tail, complete)
				}
				return
			}
			if n != 0 || published != 0 || tx != 0 || e == nil || errors.Is(e, ErrExternalCycleUnavailable) != tc.absence {
				t.Fatal(n, published, tx, e)
			}
			if !tc.absence && !tc.corrupt && (rejected != 1 || !strings.Contains(e.Error(), "invalid external cycle pattern")) {
				t.Fatal(rejected, e)
			}
		})
	}
}
