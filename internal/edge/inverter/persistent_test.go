package inverter

import (
	"context"
	"errors"
	"fmt"
	"io"
	"reflect"
	"testing"
	"time"
	"vatiolens/internal/solarman/cooperative"
)

func persistentPolicy() PersistentConfig {
	return PersistentConfig{Config: Config{"inverter-01", 3, 5 * time.Second}, MaxBackoff: 120 * time.Second, TimingCooldown: 120 * time.Second}
}

func TestPersistentAbsenceBeyondRestartBudget(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	c := persistentPolicy()
	calls := 0
	var waits []time.Duration
	var reports []string
	// Exceed both the old three-session budget and all five container retries.
	e := runPersistent(ctx, c, func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		switch calls {
		case 17:
			return 1, nil
		case 18:
			return 0, cooperative.ErrExternalCycleUnavailable
		case 19:
			cancel()
			return 0, ctx.Err()
		default:
			return 0, fmt.Errorf("wrapped: %w", cooperative.ErrExternalCycleUnavailable)
		}
	}, func([]byte) error { t.Fatal("unexpected publication"); return nil }, func(s string) { reports = append(reports, s) }, func(_ context.Context, d time.Duration) bool { waits = append(waits, d); return true })
	want := []time.Duration{5, 10, 20, 40, 80, 120, 120, 120, 120, 120, 120, 120, 120, 120, 120, 120, 5}
	for i := range want {
		want[i] *= time.Second
	}
	if e != nil || calls != 19 || !reflect.DeepEqual(waits, want) {
		t.Fatal(calls, waits, e)
	}
	if len(reports) == 0 {
		t.Fatal("missing recovery reports")
	}
}

func TestPersistentFreshCycleCooldownAndDial(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	c := persistentPolicy()
	calls := 0
	var waits []time.Duration
	e := runPersistent(ctx, c, func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		switch calls {
		case 1:
			return 1, cooperative.ErrFreshCycleUnavailable
		case 2:
			return 0, ErrConnectUnavailable
		case 3:
			return 1, nil
		case 4:
			return 0, ErrConnectUnavailable
		default:
			cancel()
			return 0, ctx.Err()
		}
	}, func([]byte) error { return nil }, func(string) {}, func(_ context.Context, d time.Duration) bool { waits = append(waits, d); return true })
	if e != nil || calls != 5 || !reflect.DeepEqual(waits, []time.Duration{120 * time.Second, 120 * time.Second, 5 * time.Second}) {
		t.Fatal(calls, waits, e)
	}
}

func TestPersistentTerminalAndTransportBudget(t *testing.T) {
	for _, msg := range []string{"unrecognized observation frame", "invalid external cycle pattern", "partial observation frame", "timing recovery skip budget exhausted", "timing recovery deadline exhausted", "contention or invalid response: foreign", "invalid live snapshot", "fresh cycle unavailable during timing recovery"} {
		t.Run(msg, func(t *testing.T) {
			terminal := errors.New(msg)
			calls := 0
			e := runPersistent(context.Background(), persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) { calls++; return 0, terminal }, func([]byte) error { return nil }, func(string) {}, func(context.Context, time.Duration) bool { t.Fatal("terminal error retried"); return false })
			if !errors.Is(e, terminal) || calls != 1 {
				t.Fatal(calls, e)
			}
		})
	}
	// An observation failure does not replenish the post-connect transport budget.
	calls := 0
	e := runPersistent(context.Background(), persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		if calls == 2 {
			return 0, cooperative.ErrExternalCycleUnavailable
		}
		return 0, io.EOF
	}, func([]byte) error { return nil }, func(string) {}, func(context.Context, time.Duration) bool { return true })
	if !errors.Is(e, io.EOF) || calls != 4 {
		t.Fatal(calls, e)
	}
}

func TestPersistentCancelDuringCooldown(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	calls := 0
	e := RunPersistent(ctx, persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		return 0, cooperative.ErrFreshCycleUnavailable
	}, func([]byte) error { return nil }, func(s string) {
		if s != "CONNECT_OBSERVE" {
			cancel()
		}
	})
	if e != nil || calls != 1 {
		t.Fatal(calls, e)
	}
}

func TestPersistentInvalidPolicyAndEmptySession(t *testing.T) {
	c := persistentPolicy()
	c.TimingCooldown = c.MaxBackoff + time.Second
	calls := 0
	s := func(context.Context, func(cooperative.Result) error) (int, error) { calls++; return 0, nil }
	if e := RunPersistent(context.Background(), c, s, func([]byte) error { return nil }, func(string) {}); e == nil || calls != 0 {
		t.Fatal(calls, e)
	}
	if e := RunPersistent(context.Background(), persistentPolicy(), s, func([]byte) error { return nil }, func(string) {}); e == nil || calls != 1 {
		t.Fatal(calls, e)
	}
}

func TestPersistentInitialPatternBudget(t *testing.T) {
	for _, tc := range []struct {
		name      string
		steps     []error
		completed map[int]int
		wantCalls int
		wantWaits []time.Duration
		wantErr   error
	}{
		{"second_rejection_terminal", []error{cooperative.ErrInitialPatternRejected, cooperative.ErrInitialPatternRejected}, nil, 2, []time.Duration{5 * time.Second}, cooperative.ErrInitialPatternRejected},
		{"absence_does_not_reset", []error{cooperative.ErrInitialPatternRejected, cooperative.ErrExternalCycleUnavailable, ErrConnectUnavailable, cooperative.ErrInitialPatternRejected}, nil, 4, []time.Duration{5 * time.Second, 10 * time.Second, 20 * time.Second}, cooperative.ErrInitialPatternRejected},
		{"complete_session_resets", []error{cooperative.ErrInitialPatternRejected, nil, cooperative.ErrInitialPatternRejected, cooperative.ErrInitialPatternRejected}, map[int]int{1: 1}, 4, []time.Duration{5 * time.Second, 5 * time.Second}, cooperative.ErrInitialPatternRejected},
		{"completed_with_error_terminal", []error{cooperative.ErrInitialPatternRejected}, map[int]int{0: 1}, 1, nil, cooperative.ErrInitialPatternRejected},
		{"transport_budget_preserved", []error{io.EOF, cooperative.ErrInitialPatternRejected, io.EOF, io.EOF}, nil, 4, []time.Duration{5 * time.Second, 10 * time.Second, 20 * time.Second}, io.EOF},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			var waits []time.Duration
			e := runPersistent(context.Background(), persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
				if calls >= len(tc.steps) {
					t.Fatal("unexpected extra session")
				}
				i := calls
				calls++
				return tc.completed[i], tc.steps[i]
			}, func([]byte) error { t.Fatal("unexpected publication"); return nil }, func(string) {}, func(_ context.Context, d time.Duration) bool { waits = append(waits, d); return true })
			if !errors.Is(e, tc.wantErr) || calls != tc.wantCalls || !reflect.DeepEqual(waits, tc.wantWaits) {
				t.Fatal(calls, waits, e)
			}
		})
	}
}

func TestPersistentInitialPatternCancel(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	calls := 0
	e := RunPersistent(ctx, persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		return 0, cooperative.ErrInitialPatternRejected
	}, func([]byte) error { t.Fatal("unexpected publication"); return nil }, func(s string) {
		if s != "CONNECT_OBSERVE" {
			cancel()
		}
	})
	if e != nil || calls != 1 {
		t.Fatal(calls, e)
	}
}
