package inverter

import (
	"context"
	"errors"
	"io"
	"reflect"
	"strings"
	"testing"
	"time"
	"vatiolens/internal/solarman/cooperative"
)

func TestRecoveryTraceWaitAndReset(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	var lines []string
	var waits []time.Duration
	calls := 0
	err := runPersistent(ctx, persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
		calls++
		switch calls {
		case 1:
			return 0, cooperative.ErrFreshCycleUnavailable
		case 2:
			return 0, ErrConnectUnavailable
		case 3:
			return 1, nil
		case 4:
			return 0, cooperative.ErrExternalCycleUnavailable
		default:
			cancel()
			return 0, ctx.Err()
		}
	}, func([]byte) error { t.Fatal("unexpected offer"); return nil }, func(s string) {
		if strings.HasPrefix(s, "RECOVERY_TRACE ") {
			lines = append(lines, s)
		}
	}, func(_ context.Context, d time.Duration) bool { waits = append(waits, d); return true })
	if err != nil || !reflect.DeepEqual(waits, []time.Duration{120 * time.Second, 120 * time.Second, 5 * time.Second}) {
		t.Fatal(err, waits)
	}
	var events []string
	for _, line := range lines {
		for _, f := range strings.Fields(line) {
			if strings.HasPrefix(f, "event=") {
				events = append(events, strings.TrimPrefix(f, "event="))
			}
		}
	}
	want := []string{"episode_start", "wait_start", "wait_end", "session_start", "session_end", "wait_start", "wait_end", "session_start", "session_end", "episode_end", "episode_start", "wait_start", "wait_end", "session_start", "session_end", "episode_end"}
	if !reflect.DeepEqual(events, want) {
		t.Fatal(events, lines)
	}
	joined := strings.Join(lines, "\n")
	for _, s := range []string{"backoff_us=5000000 cooldown_min_us=120000000 effective_us=120000000", "backoff_us=120000000 cooldown_min_us=0 effective_us=120000000", "event=episode_start episode=2 session=4", "outcome=session_complete", "outcome=cancelled"} {
		if !strings.Contains(joined, s) {
			t.Fatal("missing", s, joined)
		}
	}
}

func TestRecoveryTraceInterruptedAndTerminal(t *testing.T) {
	for _, interrupted := range []bool{true, false} {
		t.Run(map[bool]string{true: "wait_interrupted", false: "terminal"}[interrupted], func(t *testing.T) {
			calls := 0
			var lines []string
			terminal := errors.New("private diagnostic sentinel")
			err := runPersistent(context.Background(), persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
				calls++
				if calls == 1 {
					return 0, cooperative.ErrExternalCycleUnavailable
				}
				return 0, terminal
			}, func([]byte) error { return nil }, func(s string) { lines = append(lines, s) }, func(context.Context, time.Duration) bool { return !interrupted })
			want := "outcome=terminal"
			if interrupted {
				want = "outcome=wait_interrupted"
				if err != nil || calls != 1 {
					t.Fatal(err, calls)
				}
			} else if !errors.Is(err, terminal) || calls != 2 {
				t.Fatal(err, calls)
			}
			text := strings.Join(lines, "\n")
			if !strings.Contains(text, want) || strings.Contains(text, "private diagnostic sentinel") || strings.Count(text, "event=episode_end") != 1 {
				t.Fatal(text)
			}
		})
	}
}

func TestRecoveryTraceTriggerAndStandaloneTerminal(t *testing.T) {
	for _, retry := range []bool{true, false} {
		t.Run(map[bool]string{true: "trigger", false: "standalone_terminal"}[retry], func(t *testing.T) {
			var lines []string
			terminal := errors.New("private sentinel")
			failure := terminal
			if retry {
				failure = io.ErrUnexpectedEOF
			}
			err := runPersistent(context.Background(), persistentPolicy(), func(context.Context, func(cooperative.Result) error) (int, error) {
				return 50, failure
			}, func([]byte) error { t.Fatal("unexpected offer"); return nil }, func(s string) { lines = append(lines, s) }, func(context.Context, time.Duration) bool { return false })
			text := strings.Join(lines, "\n")
			if retry {
				if err != nil || !strings.Contains(text, "event=episode_start episode=1 session=1") || !strings.Contains(text, "trigger_session_elapsed_us=") || !strings.Contains(text, "trigger_samples=50") {
					t.Fatal(err, text)
				}
			} else if !errors.Is(err, terminal) || !strings.Contains(text, "event=session_terminal episode=0 session=1") || !strings.Contains(text, "reason=non_retryable session_elapsed_us=") || !strings.Contains(text, "samples=50") || strings.Contains(text, "private sentinel") || strings.Contains(text, "event=episode_end") {
				t.Fatal(err, text)
			}
		})
	}
}
