// Package cooperative implements an experimental, bounded single-cycle policy.
// A matching fingerprint is a candidate, not proof of exclusive ownership.
package cooperative

import (
	"context"
	"crypto/rand"
	"fmt"
	"io"
	"net"
	"time"
	"vatiolens/internal/solarman"
	"vatiolens/internal/solarman/observer"
	"vatiolens/internal/solarman/trace"
)

type Policy struct{ Observe, Period, Jitter, Guard, Acquire, Request time.Duration }

func Default() Policy {
	return Policy{100 * time.Second, 30 * time.Second, 3 * time.Second, 5 * time.Second, 15 * time.Second, 5 * time.Second}
}

type Decision struct {
	Mode, Reason string
	Deadline     time.Time
}

// Decide never waits or guesses a schedule after incomplete/unknown activity.
func Decide(a observer.Activity, now time.Time, p Policy) Decision {
	blocked := func(s string) Decision { return Decision{Mode: "blocked", Reason: s} }
	if !a.Complete() {
		return blocked("unknown or incomplete pattern")
	}
	if a.Responses == 0 {
		return Decision{"direct-candidate", "no observed responses; exclusivity unproven", now.Add(p.Acquire)}
	}
	if len(a.Cycles) < 3 {
		return blocked("insufficient cycles")
	}
	for i := 1; i < len(a.Cycles); i++ {
		d := a.Cycles[i].First.Sub(a.Cycles[i-1].First)
		if d < p.Period-p.Jitter || d > p.Period+p.Jitter {
			return blocked("unstable period")
		}
	}
	last := a.Cycles[len(a.Cycles)-1]
	end := last.First.Add(p.Period - p.Jitter - p.Guard)
	if end.Sub(now) < p.Acquire {
		return blocked("insufficient quiet budget")
	}
	return Decision{"cooperative-candidate", "known pattern; exclusivity unproven", now.Add(p.Acquire)}
}

type Result struct {
	Decision    Decision
	Values      map[string]float64
	Correlation string
}
type counter struct {
	io.Reader
	n int
}

func (c *counter) Read(b []byte) (int, error) { n, e := c.Reader.Read(b); c.n += n; return n, e }

// Run owns a connected socket, performs at most one observation and one cycle,
// and closes it on every exit. No retry, publication or control-frame writes.
func Run(ctx context.Context, c net.Conn, serial uint32, slave byte, p Policy, sink trace.Sink) (Result, error) {
	defer c.Close()
	var out Result
	if p.Observe <= 0 || p.Period <= 0 || p.Jitter < 0 || p.Guard < 0 || p.Acquire <= 0 || p.Request <= 0 || p.Period <= p.Jitter+p.Guard {
		return out, fmt.Errorf("invalid policy")
	}
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()
	var id [9]byte
	if _, e := rand.Read(id[:]); e != nil {
		return out, e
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
	end := time.Now().Add(p.Observe)
	if e := c.SetDeadline(end); e != nil {
		return out, e
	}
	for i := 0; i < 512; i++ {
		r := &counter{Reader: c}
		b, e := solarman.ReadFrame(r)
		if e != nil {
			if ne, ok := e.(net.Error); ok && ne.Timeout() && r.n == 0 && ctx.Err() == nil {
				break
			}
			return out, fmt.Errorf("observation: %w", e)
		}
		f, ok := observer.Inspect(b, serial, slave, time.Now())
		if !ok {
			return out, fmt.Errorf("unrecognized observation frame")
		}
		a.Add(f)
		cl := "unsolicited"
		if f.Control {
			cl = "control"
		}
		if e = emit(trace.Event{Direction: "rx", Class: cl, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence, Count: f.Count}); e != nil {
			return out, e
		}
		// Decide early only after three complete cycles with enough time left.
		if len(a.Cycles) >= 3 && a.Complete() {
			break
		}
		if i == 511 {
			return out, fmt.Errorf("observation frame budget exhausted")
		}
	}
	if e := ctx.Err(); e != nil {
		return out, e
	}
	out.Decision = Decide(a, time.Now(), p)
	if e := emit(trace.Event{Direction: "state", Class: out.Decision.Mode, Reason: out.Decision.Reason}); e != nil {
		return out, e
	}
	if out.Decision.Mode == "blocked" {
		return out, fmt.Errorf("%s", out.Decision.Reason)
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
			return out, fmt.Errorf("sequence budget exhausted")
		}
		a.Recent[seq] = true
		req := solarman.Request{Serial: serial, Sequence: seq, Slave: slave, Start: block[0], Count: block[1]}
		b, e := req.Encode()
		if e != nil {
			return out, e
		}
		deadline := time.Now().Add(p.Request)
		if out.Decision.Deadline.Before(deadline) {
			deadline = out.Decision.Deadline
		}
		if !time.Now().Before(deadline) {
			return out, fmt.Errorf("acquisition budget exhausted")
		}
		if e = c.SetDeadline(deadline); e != nil {
			return out, e
		}
		if e = emit(trace.Event{Transaction: i + 1, Direction: "tx", Class: "request", Sequence: seq, Count: req.Count, Start: &req.Start}); e != nil {
			return out, e
		}
		n, e := c.Write(b)
		if e != nil {
			return out, e
		}
		if n != len(b) {
			return out, io.ErrShortWrite
		}
		matched := false
		for j := 0; j < 64; j++ {
			b, e = solarman.ReadFrame(c)
			if e != nil {
				return out, e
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
			if e = emit(trace.Event{Transaction: i + 1, Direction: "rx", Class: cl, Sequence: f.Sequence, LoggerSequence: f.LoggerSequence, Count: f.Count}); e != nil {
				return out, e
			}
			if cl == "control" {
				continue
			}
			if cl != "candidate" {
				return out, fmt.Errorf("contention or invalid response: %s", cl)
			}
			v, e := req.DecodeResponse(b)
			if e != nil {
				return out, e
			}
			for k, x := range v {
				regs[req.Start+uint16(k)] = x
			}
			matched = true
			break
		}
		if !matched {
			return out, fmt.Errorf("response frame budget exhausted")
		}
	}
	if e := ctx.Err(); e != nil {
		return out, e
	}
	v, e := solarman.DecodeEnergy(regs)
	if e != nil {
		return out, e
	}
	out.Values = v
	out.Correlation = "candidate-only"
	return out, nil
}
