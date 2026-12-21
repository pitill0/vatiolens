// Package inverter orchestrates bounded acquisition sessions independently of MQTT.
package inverter

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"time"
	"vatiolens/internal/solarman/cooperative"
	telemetry "vatiolens/internal/telemetry/inverter"
)

type Session func(context.Context, func(cooperative.Result) error) (int, error)
type Config struct {
	Source   string
	Attempts int
	Backoff  time.Duration
}

// ErrConnectUnavailable marks a failed TCP dial before any session or write.
// Only the dial owner should wrap a connection establishment failure with it.
var ErrConnectUnavailable = errors.New("logger connection unavailable")

// PersistentConfig opts into long-lived recovery of known observation absence
// and pre-session dial failures. In-session transport failures retain Attempts.
type PersistentConfig struct {
	Config
	MaxBackoff, TimingCooldown time.Duration
}

type waitFunc func(context.Context, time.Duration) bool

func waitContext(ctx context.Context, d time.Duration) bool {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-t.C:
		return ctx.Err() == nil
	}
}

// RunPersistent renews classified observation absence indefinitely and permits
// one initial-pattern recovery per completed session, with bounded delay.
// Each Session must own and close
// its connection and start its observation state from scratch.
func RunPersistent(ctx context.Context, c PersistentConfig, session Session, offer func([]byte) error, report func(string)) error {
	return runPersistent(ctx, c, session, offer, report, waitContext)
}

func runPersistent(ctx context.Context, c PersistentConfig, session Session, offer func([]byte) error, report func(string), wait waitFunc) error {
	if c.Backoff <= 0 || c.Attempts < 1 || c.MaxBackoff < c.Backoff || c.TimingCooldown < c.Backoff || c.TimingCooldown > c.MaxBackoff {
		return errors.New("invalid persistent recovery policy")
	}
	transportFailures := 0
	initialPatternRetried := false
	delay := c.Backoff
	for ctx.Err() == nil {
		report("CONNECT_OBSERVE")
		n, e := session(ctx, func(r cooperative.Result) error {
			p, e := telemetry.LivePayload(c.Source, time.Now(), r.Decision.Mode, r.Correlation, r.Values)
			if e != nil {
				return e
			}
			return offer(p)
		})
		if ctx.Err() != nil {
			return nil
		}
		if e == nil {
			if n <= 0 {
				return errors.New("empty session")
			}
			transportFailures, delay = 0, c.Backoff
			initialPatternRetried = false
			report("SESSION_COMPLETE")
			continue
		}
		reason := ""
		pause := delay
		switch {
		case errors.Is(e, cooperative.ErrInitialPatternRejected):
			// One fresh-socket recovery per completed-session interval. Neither
			// absence nor transport errors replenish this independent budget.
			if n != 0 || initialPatternRetried {
				return fmt.Errorf("initial pattern recovery exhausted: %w", e)
			}
			initialPatternRetried = true
			reason = "initial_pattern_rejected"
		case errors.Is(e, cooperative.ErrFreshCycleUnavailable):
			reason = "fresh_cycle_unavailable"
			if pause < c.TimingCooldown {
				pause = c.TimingCooldown
			}
		case errors.Is(e, cooperative.ErrExternalCycleUnavailable):
			reason = "external_cycle_unavailable"
		case errors.Is(e, ErrConnectUnavailable):
			reason = "connect_unavailable"
		default:
			var ne net.Error
			if !errors.As(e, &ne) && !errors.Is(e, io.EOF) && !errors.Is(e, io.ErrUnexpectedEOF) && !errors.Is(e, io.ErrShortWrite) {
				return e
			}
			transportFailures++
			if transportFailures >= c.Attempts {
				return fmt.Errorf("recovery exhausted: %w", e)
			}
			reason = "session_transport"
		}
		report(fmt.Sprintf("RECOVERY reason=%s backoff=%s transport_failures=%d", reason, pause, transportFailures))
		if !wait(ctx, pause) {
			return nil
		}
		// Saturating doubling avoids duration overflow, including after years
		// of absence. A completed session is the only reset of the budget.
		if pause >= c.MaxBackoff/2 {
			delay = c.MaxBackoff
		} else {
			delay = pause * 2
		}
	}
	return nil
}

// Run repeats successful bounded sessions. Transport and typed observation absence are retried;
// protocol ambiguity and unknown activity are terminal. No retry within a session.
func Run(ctx context.Context, c Config, session Session, offer func([]byte) error, report func(string)) error {
	if c.Attempts < 1 || c.Backoff <= 0 {
		return errors.New("invalid recovery policy")
	}
	failures := 0
	for ctx.Err() == nil {
		report("CONNECT_OBSERVE")
		n, e := session(ctx, func(r cooperative.Result) error {
			p, e := telemetry.LivePayload(c.Source, time.Now(), r.Decision.Mode, r.Correlation, r.Values)
			if e != nil {
				return e
			}
			return offer(p)
		})
		if ctx.Err() != nil {
			return nil
		}
		if e == nil && n > 0 {
			failures = 0
			report("SESSION_COMPLETE")
			continue
		}
		var ne net.Error
		if e == nil {
			return errors.New("empty session")
		}
		if !errors.Is(e, cooperative.ErrExternalCycleUnavailable) && !errors.As(e, &ne) && !errors.Is(e, io.EOF) && !errors.Is(e, io.ErrUnexpectedEOF) && !errors.Is(e, io.ErrShortWrite) {
			return e
		}
		failures++
		report(fmt.Sprintf("RECOVERY failures=%d error=%v", failures, e))
		if failures >= c.Attempts {
			return fmt.Errorf("recovery exhausted: %w", e)
		}
		t := time.NewTimer(c.Backoff)
		select {
		case <-ctx.Done():
			t.Stop()
			return nil
		case <-t.C:
		}
	}
	return nil
}
