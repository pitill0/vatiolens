package cooperative

import (
	"context"
	"crypto/rand"
	"errors"
	"fmt"
	"io"
	"net"
	"time"
	"vatiolens/internal/solarman"
	"vatiolens/internal/solarman/observer"
	"vatiolens/internal/solarman/trace"
)

// ErrExternalCycleUnavailable is a bounded observation failure, not permission
// to transmit. The caller may open a fresh observation-only session.
var ErrExternalCycleUnavailable = errors.New("no fresh complete external cycle")

// ErrFreshCycleUnavailable ends the current timing-recovery session. A new
// connection may observe from scratch after an explicit outer cooldown; this
// never authorizes another write or resets this session's timing budget.
var ErrFreshCycleUnavailable = errors.New("fresh cycle unavailable during timing recovery")

// ErrInitialPatternRejected marks a validated but unexpected external cycle
// before initial proof or any transmission on this socket. The socket is
// closed; only a bounded outer recovery may observe a new connection.
var ErrInitialPatternRejected = errors.New("invalid external cycle pattern")

func RunSeries(ctx context.Context, c net.Conn, serial uint32, slave byte, p Policy, sink trace.Sink, limit int, until time.Time, publish func(Result) error) (int, error) {
	defer c.Close()
	completed := 0
	var out Result
	if p.Observe <= 0 || p.Period <= 0 || p.Jitter < 0 || p.Guard < 0 || p.Acquire <= 0 || p.Request <= 0 || p.Period <= p.Jitter+p.Guard {
		return completed, fmt.Errorf("invalid policy")
	}
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()
	var id [9]byte
	if _, e := rand.Read(id[:]); e != nil {
		return completed, e
	}
	session := fmt.Sprintf("%x", id[:8])
	seq := id[8]
	emit := func(e trace.Event) error {
		e.At = time.Now().UTC()
		e.Session = session
		if sink != nil {
			return sink(e)
		}
		return nil
	}
	var a observer.Activity
	var recovery timingRecovery
	// Only a brand-new socket may begin inside a known external cycle.
	// Never resynchronize after the first complete-cycle start or after a write.
	initial := true
	initialProofPending := true
	initialTailSeen := false
	writeAttempted := false
	var tail *observer.Frame
	blockedPattern := func(reason string, f observer.Frame) error {
		if e := emit(trace.Event{Direction: "state", Class: "observation-pattern-rejected", Reason: reason, Count: f.Count, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence}); e != nil {
			return e
		}
		if reason == "strict cycle mismatch" && initialProofPending && !initialTailSeen && !writeAttempted && completed == 0 {
			return ErrInitialPatternRejected
		}
		return fmt.Errorf("invalid external cycle pattern")
	}
	for completed < limit {
		if time.Until(until) < p.Observe+p.Acquire && completed == 0 && recovery.skipped == 0 {
			return completed, fmt.Errorf("initial budget insufficient")
		}
		wait := p.Observe
		if completed > 0 || recovery.skipped > 0 {
			wait = p.Period + p.Jitter + p.Request
		}
		// A session rollover is not exhaustion of the timing recovery budget.
		// Once there is no room for an ordinary acquisition, finish any active
		// recovery by observation only, on the same connection and budget.
		// Never transmit after entering this boundary path.
		observationOnly := time.Until(until) < wait+p.Acquire
		if observationOnly && recovery.skipped == 0 {
			return completed, nil
		}
		out = Result{}
		end := time.Now().Add(wait)
		if !observationOnly && until.Before(end) {
			end = until
		}
		if !recovery.started.IsZero() && recovery.started.Add(p.Observe).Before(end) {
			end = recovery.started.Add(p.Observe)
		}
		previousCycles := len(a.Cycles)
		if e := c.SetDeadline(end); e != nil {
			return completed, e
		}
		for i := 0; i < 512; i++ {
			r := &counter{Reader: c}
			b, e := solarman.ReadFrame(r)
			if e != nil {
				if ne, ok := e.(net.Error); ok && ne.Timeout() && r.n == 0 && ctx.Err() == nil {
					break
				}
				if r.n > 0 {
					return completed, fmt.Errorf("partial observation frame (%d bytes): %v", r.n, e)
				}
				return completed, fmt.Errorf("observation: %w", e)
			}
			f, ok := observer.Inspect(b, serial, slave, time.Now())
			if !ok {
				return completed, fmt.Errorf("unrecognized observation frame")
			}
			// A validated suffix 100,30 or 30 can precede the first 110.
			// It is not a cycle and provides no timing evidence. Keep its
			// sequences reserved and count it as observed traffic.
			if initial && !f.Control {
				initial = false
				if f.Count == 100 || f.Count == 30 {
					initialTailSeen = true
					a.Recent[f.Sequence] = true
					a.Responses++
					if f.Count == 100 {
						first := f
						tail = &first
					}
					if e = emit(trace.Event{Direction: "state", Class: "initial-cycle-tail", Reason: "excluded from cycle proof", Count: f.Count, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence}); e != nil {
						return completed, e
					}
					if i == 511 {
						return completed, fmt.Errorf("observation frame budget exhausted")
					}
					continue
				}
			}
			if tail != nil && !f.Control {
				if f.Count != 30 || f.Sequence != tail.Sequence+1 || f.At.Before(tail.At) {
					return completed, blockedPattern("initial tail mismatch", f)
				}
				a.Recent[f.Sequence] = true
				a.Responses++
				tail = nil
				if e = emit(trace.Event{Direction: "state", Class: "initial-cycle-tail", Reason: "excluded from cycle proof", Count: f.Count, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence}); e != nil {
					return completed, e
				}
				if i == 511 {
					return completed, fmt.Errorf("observation frame budget exhausted")
				}
				continue
			}
			a.Add(f)
			if a.Invalid {
				return completed, blockedPattern("strict cycle mismatch", f)
			}
			cl := "unsolicited"
			if f.Control {
				cl = "control"
			}
			if e = emit(trace.Event{Direction: "rx", Class: cl, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence, Count: f.Count}); e != nil {
				return completed, e
			}
			// Decide early only after three complete cycles with enough time left.
			if len(a.Cycles) >= 3 && len(a.Cycles) > previousCycles && a.Complete() {
				break
			}
			if i == 511 {
				return completed, fmt.Errorf("observation frame budget exhausted")
			}
		}
		if e := ctx.Err(); e != nil {
			return completed, e
		}
		if tail != nil {
			return completed, blockedPattern("incomplete initial tail", *tail)
		}
		if len(a.Cycles) == previousCycles || len(a.Cycles) < 3 || !a.Complete() {
			if a.Invalid {
				return completed, fmt.Errorf("invalid external cycle pattern")
			}
			// Missing known activity is distinct from an invalid pattern or an
			// exhausted skip budget. Close this socket without another write.
			if recovery.skipped > 0 {
				if e := emit(trace.Event{Direction: "state", Class: "observation-unavailable", Reason: "fresh_cycle_unavailable"}); e != nil {
					return completed, e
				}
				return completed, ErrFreshCycleUnavailable
			}
			if e := emit(trace.Event{Direction: "state", Class: "observation-unavailable", Reason: fmt.Sprintf("wait=%s fresh_cycles=%d responses=%d complete=%t", wait, len(a.Cycles)-previousCycles, a.Responses, a.Complete())}); e != nil {
				return completed, e
			}
			return completed, ErrExternalCycleUnavailable
		}
		initialProofPending = false
		out.Decision = Decide(a, time.Now(), p)
		skip, err := recovery.evaluate(out.Decision, time.Now(), p.Observe)
		if err != nil {
			if e := emit(trace.Event{Direction: "state", Class: "blocked", Reason: err.Error()}); e != nil {
				return completed, e
			}
			return completed, err
		}
		if skip {
			if e := emit(trace.Event{Direction: "state", Class: "skip-cycle", Reason: out.Decision.Reason}); e != nil {
				return completed, e
			}
			recent := a.Recent
			a = retainActivity(a)
			a.Recent = recent
			continue
		}
		if observationOnly {
			if e := emit(trace.Event{Direction: "state", Class: "timing-recovery-rollover", Reason: "stable external cycles; session renewal without transmission"}); e != nil {
				return completed, e
			}
			return completed, nil
		}
		if e := emit(trace.Event{Direction: "state", Class: out.Decision.Mode, Reason: out.Decision.Reason}); e != nil {
			return completed, e
		}
		if out.Decision.Mode != "cooperative-candidate" {
			return completed, fmt.Errorf("%s", out.Decision.Reason)
		}
		regs := map[uint16]uint16{}
		for i, block := range [][2]uint16{{3, 107}, {150, 42}} {
			found := false
			for j := 0; j < 256; j++ {
				seq++
				if !a.Recent[seq] {
					found = true
					break
				}
			}
			if !found {
				return completed, fmt.Errorf("sequence budget exhausted")
			}
			a.Recent[seq] = true
			req := solarman.Request{Serial: serial, Sequence: seq, Slave: slave, Start: block[0], Count: block[1]}
			b, e := req.Encode()
			if e != nil {
				return completed, e
			}
			deadline := time.Now().Add(p.Request)
			if until.Before(deadline) {
				deadline = until
			}
			if out.Decision.Deadline.Before(deadline) {
				deadline = out.Decision.Deadline
			}
			if !time.Now().Before(deadline) {
				return completed, fmt.Errorf("acquisition budget exhausted")
			}
			if e = c.SetDeadline(deadline); e != nil {
				return completed, e
			}
			if e = emit(trace.Event{Transaction: completed*2 + i + 1, Direction: "tx", Class: "request", Sequence: seq, Count: req.Count, Start: &req.Start}); e != nil {
				return completed, e
			}
			writeAttempted = true
			n, e := c.Write(b)
			if e != nil {
				return completed, e
			}
			if n != len(b) {
				return completed, io.ErrShortWrite
			}
			matched := false
			for j := 0; j < 64; j++ {
				b, e = solarman.ReadFrame(c)
				if e != nil {
					return completed, e
				}
				f, ok := observer.Inspect(b, serial, slave, time.Now())
				cl := "malformed"
				if ok {
					switch {
					case f.Control:
						cl = "control"
					case f.Sequence != seq:
						cl = "foreign"
					case f.Count != req.Count:
						cl = "ambiguous"
					default:
						cl = "candidate"
					}
				}
				if e = emit(trace.Event{Transaction: completed*2 + i + 1, Direction: "rx", Class: cl, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence, Count: f.Count}); e != nil {
					return completed, e
				}
				if cl == "control" {
					continue
				}
				if cl != "candidate" {
					return completed, fmt.Errorf("contention or invalid response: %s", cl)
				}
				v, e := req.DecodeResponse(b)
				if e != nil {
					return completed, e
				}
				for k, x := range v {
					regs[req.Start+uint16(k)] = x
				}
				matched = true
				break
			}
			if !matched {
				return completed, fmt.Errorf("response frame budget exhausted")
			}
		}
		if e := ctx.Err(); e != nil {
			return completed, e
		}
		v, e := solarman.DecodeEnergy(regs)
		if e != nil {
			return completed, e
		}
		out.Values = v
		out.Correlation = "candidate-only"
		if e := publish(out); e != nil {
			return completed, e
		}
		completed++
		a = retainActivity(a)
		a.Recent[seq] = true
		a.Recent[seq-1] = true
	}
	return completed, nil
}

func retainActivity(a observer.Activity) observer.Activity {
	last := append([]observer.Cycle(nil), a.Cycles[len(a.Cycles)-2:]...)
	next := observer.Activity{Cycles: last}
	for _, cy := range last {
		for j := byte(0); j < 3; j++ {
			next.Recent[cy.Sequence-j] = true
		}
	}
	return next
}
