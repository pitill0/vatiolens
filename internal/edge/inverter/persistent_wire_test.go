package inverter

import (
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"strings"
	"testing"
	"time"
	"vatiolens/internal/publisher/durable"
	"vatiolens/internal/publisher/spool"
	"vatiolens/internal/solarman/cooperative"
	"vatiolens/internal/solarman/simulator"
	"vatiolens/internal/solarman/trace"
)

// Exercise the real protocol engine over new sockets, not the physical logger.
// A long logical outage never permits transmission before a fresh proof window.
func TestPersistentWireRecovery(t *testing.T) {
	runPersistentWire(t, func([]byte) {}, nil)
}

func TestPersistentInitialPatternWireRecovery(t *testing.T) {
	for _, tc := range []struct {
		name   string
		prefix []uint16
	}{
		{"unexpected_42", []uint16{42}},
		{"strict_30_mismatch", []uint16{110, 30}},
	} {
		t.Run(tc.name, func(t *testing.T) { runPersistentWire(t, func([]byte) {}, tc.prefix) })
	}
}

func runPersistentWire(t *testing.T, sink func([]byte), initialPrefix []uint16) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	calls, offers, tx := 0, 0, 0
	var recoveryReports []string
	e := runPersistent(ctx, persistentPolicy(), func(ctx context.Context, emit func(cooperative.Result) error) (int, error) {
		calls++
		c, s := net.Pipe()
		defer s.Close()
		silent := calls <= 5
		patternRejected := calls == 1 && len(initialPrefix) > 0
		done := make(chan error, 1)
		go func() {
			if silent {
				s.SetDeadline(time.Now().Add(time.Second))
				if patternRejected {
					for i, count := range initialPrefix {
						if _, err := s.Write(simulator.Response(123, byte(i), count)); err != nil {
							done <- err
							return
						}
					}
				}
				n, err := s.Read(make([]byte, 1))
				if n != 0 || !errors.Is(err, io.EOF) {
					done <- fmt.Errorf("silent peer saw data or did not close: %d %v", n, err)
					return
				}
				done <- nil
				return
			}
			s.SetDeadline(time.Now().Add(4 * time.Second))
			base := time.Now()
			for i := 0; i < 3; i++ {
				time.Sleep(time.Until(base.Add(time.Duration(i) * 200 * time.Millisecond)))
				for j, n := range []uint16{110, 100, 30} {
					if _, e := s.Write(simulator.Response(123, byte(i*3+j), n)); e != nil {
						done <- e
						return
					}
				}
			}
			for i := 0; i < 2; i++ {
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
		p := cooperative.Policy{Observe: time.Second, Period: 200 * time.Millisecond, Jitter: 60 * time.Millisecond, Guard: 10 * time.Millisecond, Acquire: 50 * time.Millisecond, Request: 40 * time.Millisecond}
		if silent {
			p.Observe = 60 * time.Millisecond
		}
		n, err := cooperative.RunSeries(ctx, c, 123, 1, p, func(v trace.Event) error {
			if v.Direction == "tx" {
				tx++
				if silent {
					t.Error("transmission during silence")
				}
			}
			return nil
		}, 1, time.Now().Add(5*time.Second), emit)
		if peerErr := <-done; peerErr != nil {
			t.Fatal(peerErr)
		}
		wantErr := cooperative.ErrExternalCycleUnavailable
		if patternRejected {
			wantErr = cooperative.ErrInitialPatternRejected
		}
		if silent && (n != 0 || !errors.Is(err, wantErr)) {
			t.Fatal(n, err)
		}
		if !silent && (n != 1 || err != nil) {
			t.Fatal(n, err)
		}
		return n, err
	}, func(p []byte) error {
		if len(p) == 0 {
			t.Fatal("empty payload")
		}
		offers++
		sink(p)
		cancel()
		return nil
	}, func(s string) {
		if strings.HasPrefix(s, "RECOVERY_TRACE ") {
			recoveryReports = append(recoveryReports, s)
		}
	}, func(context.Context, time.Duration) bool { return true })
	if strings.Count(strings.Join(recoveryReports, "\n"), "event=first_offer_returned") != 1 || !strings.Contains(strings.Join(recoveryReports, "\n"), "event=first_offer_returned episode=1 session=6") {
		t.Fatal(recoveryReports)
	}
	if e != nil || calls != 6 || offers != 1 || tx != 2 {
		t.Fatal(calls, offers, tx, e)
	}
}

// Exercise actual acquisition over simulated Solarman sockets while the spool
// worker persists independently and MQTT is unavailable.
func TestPersistentWireDurableOffline(t *testing.T) {
	dir := t.TempDir()
	if e := os.Chmod(dir, 0700); e != nil {
		t.Fatal(e)
	}
	c := durable.Config{Dir: dir, Limits: spool.Limits{MaxRecords: 10, MaxBytes: 1 << 20, ReserveBytes: 4096}}
	q, e := durable.Start(c, "inverter-wire-test", 10, func([]byte) error { return errors.New("offline") }, func() {}, func() {})
	if e != nil {
		t.Fatal(e)
	}
	var want []byte
	runPersistentWire(t, func(p []byte) {
		want = append([]byte(nil), p...)
		if !q.Offer(p) {
			t.Fatal("staging")
		}
	}, nil)
	summary, e := q.Finish(time.Millisecond)
	if e != nil || summary.Persisted != 1 || summary.Pending != 1 || summary.Acked != 0 {
		t.Fatal(summary, e)
	}
	s, e := spool.Open(dir, "inverter-wire-test", c.Limits)
	if e != nil {
		t.Fatal(e)
	}
	defer s.Close()
	s.Seal()
	stats, e := s.Drain(context.Background(), func(p []byte) error {
		if !bytes.Equal(p, want) {
			return errors.New("payload changed")
		}
		return nil
	}, time.Millisecond)
	if e != nil || stats.Acked != 1 {
		t.Fatal(stats, e)
	}
}
