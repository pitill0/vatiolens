package inverter

import (
	"context"
	"errors"
	"io"
	"testing"
	"time"
	"vatiolens/internal/solarman/cooperative"
)

func TestRecovery(t *testing.T) {
	for _, tc := range []struct {
		name string
		err  error
		want int
	}{{"transport", io.EOF, 3}, {"external absence", cooperative.ErrExternalCycleUnavailable, 3}, {"ambiguity", errors.New("ambiguous"), 1}, {"empty", nil, 1}} {
		t.Run(tc.name, func(t *testing.T) {
			n := 0
			e := Run(context.Background(), Config{"inverter-01", 3, time.Millisecond}, func(context.Context, func(cooperative.Result) error) (int, error) { n++; return 0, tc.err }, func([]byte) error { return nil }, func(string) {})
			if e == nil || n != tc.want {
				t.Fatal(n, e)
			}
		})
	}
}
func TestCancel(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	n := 0
	e := Run(ctx, Config{"inverter-01", 3, time.Hour}, func(context.Context, func(cooperative.Result) error) (int, error) { n++; cancel(); return 0, io.EOF }, func([]byte) error { return nil }, func(string) {})
	if e != nil || n != 1 {
		t.Fatal(n, e)
	}
}

func TestSuccessfulSession(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	calls := 0
	e := Run(ctx, Config{"inverter-01", 3, time.Millisecond}, func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		if calls == 3 {
			cancel()
		}
		return 1, nil
	}, func([]byte) error { return nil }, func(string) {})
	if e != nil || calls != 3 {
		t.Fatal(calls, e)
	}
}

func TestExternalRecovery(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	calls := 0
	e := Run(ctx, Config{"inverter-01", 3, time.Millisecond}, func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		switch calls {
		case 1, 2, 4, 5:
			return 0, cooperative.ErrExternalCycleUnavailable
		case 3:
			return 1, nil
		default:
			cancel()
			return 0, nil
		}
	}, func([]byte) error { return nil }, func(string) {})
	if e != nil || calls != 6 {
		t.Fatal(calls, e)
	}
}
