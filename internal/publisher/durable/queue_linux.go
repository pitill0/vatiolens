//go:build linux

// Package durable separates acquisition, durable staging and network delivery.
package durable

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
	"vatiolens/internal/publisher/segment"
	"vatiolens/internal/publisher/spool"
)

const MaxPayload = 64 * 1024

type Config struct {
	Dir    string
	Limits spool.Limits
	Format string
}

// ConfigFromEnv leaves the existing volatile path unchanged unless explicitly enabled.
func ConfigFromEnv() (Config, error) {
	c := Config{Dir: os.Getenv("VATIOLENS_SPOOL_DIR"), Limits: spool.Limits{MaxRecords: 86400, MaxBytes: 128 * 1024 * 1024, ReserveBytes: 256 * 1024 * 1024}}
	for _, v := range []struct {
		name     string
		min, max uint64
		set      func(uint64)
	}{
		{"VATIOLENS_SPOOL_MAX_RECORDS", 1, 1000000, func(n uint64) { c.Limits.MaxRecords = int(n) }},
		{"VATIOLENS_SPOOL_MAX_BYTES", 33, 1 << 40, func(n uint64) { c.Limits.MaxBytes = int64(n) }},
		{"VATIOLENS_SPOOL_RESERVE_BYTES", 4096, 1 << 40, func(n uint64) { c.Limits.ReserveBytes = n }},
	} {
		if raw := os.Getenv(v.name); raw != "" {
			n, e := strconv.ParseUint(raw, 10, 64)
			if e != nil || n < v.min || n > v.max || c.Dir == "" {
				return Config{}, fmt.Errorf("invalid %s or spool disabled", v.name)
			}
			v.set(n)
		}
	}
	c.Format = os.Getenv("VATIOLENS_SPOOL_FORMAT")
	if e := c.validateFormat(); e != nil {
		return Config{}, e
	}
	if c.Dir != "" && !filepath.IsAbs(c.Dir) {
		return Config{}, errors.New("spool directory must be absolute")
	}
	return c, nil
}

func (c Config) validateFormat() error {
	if c.Format != "" && (c.Dir == "" || (c.Format != "file" && c.Format != "segment")) {
		return errors.New("invalid VATIOLENS_SPOOL_FORMAT or spool disabled")
	}
	return nil
}

type storeState struct {
	Pending            int
	Bytes              int64
	Retained           int
	RetainedBytes      int64
	Segments           int
	RecoveredTailBytes int64
}
type storage interface {
	Offer([]byte) error
	State() storeState
	Drain(context.Context, func([]byte) error, time.Duration) (spool.Delivery, error)
	Seal()
	Close() error
}
type fileStore struct{ *spool.Spool }

func (s fileStore) State() storeState {
	v := s.Spool.State()
	return storeState{Pending: v.Pending, Bytes: v.Bytes, Retained: v.Pending, RetainedBytes: v.Bytes}
}

type segmentStore struct{ *segment.Queue }

func (s segmentStore) State() storeState {
	v := s.Queue.State()
	return storeState{v.Pending, v.Bytes, v.Retained, v.RetainedBytes, v.Segments, v.RecoveredTailBytes}
}
func (s segmentStore) Drain(ctx context.Context, send func([]byte) error, retry time.Duration) (spool.Delivery, error) {
	v, e := s.Queue.Drain(ctx, send, retry)
	return spool.Delivery{Acked: v.Acked, Retries: v.Retries}, e
}
func openStore(c Config, scope string) (storage, error) {
	if e := c.validateFormat(); e != nil {
		return nil, e
	}
	if c.Format == "segment" {
		s, e := segment.Open(c.Dir, scope, c.Limits)
		if e != nil {
			return nil, e
		}
		return segmentStore{s}, nil
	}
	s, e := spool.Open(c.Dir, scope, c.Limits)
	if e != nil {
		return nil, e
	}
	return fileStore{s}, nil
}

type Summary struct {
	Initial, Received, StageDropped, FullDropped, FaultDropped, Uncertain, Persisted, Acked, Retries, Pending int
	PendingBytes                                                                                              int64
	MaxPersist                                                                                                time.Duration
}

type Queue struct {
	latency                                                                                             latencyMetrics
	store                                                                                               storage
	format                                                                                              string
	stage                                                                                               chan []byte
	cancel                                                                                              context.CancelFunc
	persistedDone                                                                                       chan struct{}
	drained                                                                                             chan struct{}
	monitorDone                                                                                         chan struct{}
	monitorStop                                                                                         chan struct{}
	faultOnce                                                                                           sync.Once
	fault                                                                                               chan struct{}
	faultErr                                                                                            error
	onFault                                                                                             func()
	initial                                                                                             int
	received, stageDropped, fullDropped, faultDropped, uncertain, persisted, acked, retries, maxPersist atomic.Int64
	delivery                                                                                            spool.Delivery
	drainErr                                                                                            error
}

// Start opens and verifies storage before acquisition starts. The producer owns
// Offer and calls Finish only after acquisition has stopped. send owns MQTT
// and must enforce its own network timeouts and return nil only after PUBACK.
func Start(c Config, scope string, capacity int, send func([]byte) error, closeBroker, onFault func()) (*Queue, error) {
	if capacity < 1 || capacity > 10000 || send == nil || closeBroker == nil || onFault == nil {
		return nil, errors.New("invalid durable queue configuration")
	}
	s, e := openStore(c, scope)
	if e != nil {
		return nil, e
	}
	ctx, cancel := context.WithCancel(context.Background())
	q := &Queue{store: s, format: c.Format, stage: make(chan []byte, capacity), cancel: cancel, persistedDone: make(chan struct{}), drained: make(chan struct{}), monitorDone: make(chan struct{}), monitorStop: make(chan struct{}), fault: make(chan struct{}), onFault: onFault, initial: s.State().Pending}
	go q.persist()
	go func() {
		defer close(q.drained)
		defer closeBroker()
		q.delivery, q.drainErr = s.Drain(ctx, func(p []byte) error {
			e := send(p)
			if e != nil {
				q.retries.Add(1)
			} else {
				q.acked.Add(1)
			}
			return e
		}, time.Second)
		if q.drainErr != nil && ctx.Err() == nil {
			q.fail(q.drainErr)
		}
	}()
	go q.monitor()
	return q, nil
}

func (q *Queue) fail(e error) {
	q.faultOnce.Do(func() { q.faultErr = e; close(q.fault); q.cancel(); q.onFault() })
}

// Offer performs only bounded memory work. Success means staged, NOT durable.
// A process crash can lose staged records and the one write in progress.
func (q *Queue) Offer(p []byte) bool {
	q.received.Add(1)
	select {
	case <-q.fault:
		q.faultDropped.Add(1)
		return false
	default:
	}
	if len(p) == 0 || len(p) > MaxPayload {
		q.stageDropped.Add(1)
		return false
	}
	select {
	case q.stage <- append([]byte(nil), p...):
		return true
	default:
		q.stageDropped.Add(1)
		return false
	}
}
func (q *Queue) persist() {
	defer close(q.persistedDone)
	defer q.store.Seal()
	for p := range q.stage {
		select {
		case <-q.fault:
			q.faultDropped.Add(1)
			continue
		default:
		}
		start := time.Now()
		e := q.store.Offer(p)
		completed := time.Now()
		elapsed := int64(completed.Sub(start))
		for old := q.maxPersist.Load(); elapsed > old && !q.maxPersist.CompareAndSwap(old, elapsed); old = q.maxPersist.Load() {
		}
		switch {
		case e == nil:
			q.latency.record(completed, time.Duration(elapsed), "ok")
			q.persisted.Add(1)
		case errors.Is(e, spool.ErrFull):
			q.latency.record(completed, time.Duration(elapsed), "full")
			q.fullDropped.Add(1)
		default:
			q.latency.record(completed, time.Duration(elapsed), "uncertain")
			q.uncertain.Add(1)
			q.fail(e)
		}
	}
}

// Committed counts new messages whose durable Offer has completed.
func (q *Queue) Committed() int { return int(q.persisted.Load()) }

func (q *Queue) reportRetained(s storeState) {
	if q.format == "segment" {
		fmt.Fprintf(os.Stderr, "SPOOL_RETAINED records=%d bytes=%d segments=%d recovered_tail_bytes=%d\n", s.Retained, s.RetainedBytes, s.Segments, s.RecoveredTailBytes)
	}
}
func (q *Queue) monitor() {
	defer close(q.monitorDone)
	t := time.NewTicker(30 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-q.monitorStop:
			return
		case <-t.C:
			q.latency.report(os.Stderr, time.Now(), q.format)
			s := q.store.State()
			q.reportRetained(s)
			fmt.Fprintf(os.Stderr, "SPOOL_STATE received=%d persisted=%d stage_dropped=%d full_dropped=%d fault_dropped=%d uncertain=%d pubacks=%d retries=%d pending=%d bytes=%d max_persist_us=%d\n", q.received.Load(), q.persisted.Load(), q.stageDropped.Load(), q.fullDropped.Load(), q.faultDropped.Load(), q.uncertain.Load(), q.acked.Load(), q.retries.Load(), s.Pending, s.Bytes, q.maxPersist.Load()/1000)
		}
	}
}

// Finish drains memory first, then gives MQTT a bounded retry period. A normal
// broker outage with committed pending records is not a delivery failure.
// Filesystem calls cannot be interrupted by context; service stop timeout is
// the outer bound for stalled storage. Finish must be called exactly once.
func (q *Queue) Finish(timeout time.Duration) (Summary, error) {
	close(q.stage)
	<-q.persistedDone
	timer := time.AfterFunc(timeout, q.cancel)
	<-q.drained
	timer.Stop()
	q.cancel()
	close(q.monitorStop)
	<-q.monitorDone
	q.latency.report(os.Stderr, time.Now(), q.format)
	state := q.store.State()
	q.reportRetained(state)
	closeErr := q.store.Close()
	s := Summary{Initial: q.initial, Received: int(q.received.Load()), StageDropped: int(q.stageDropped.Load()), FullDropped: int(q.fullDropped.Load()), FaultDropped: int(q.faultDropped.Load()), Uncertain: int(q.uncertain.Load()), Persisted: int(q.persisted.Load()), Acked: q.delivery.Acked, Retries: q.delivery.Retries, Pending: state.Pending, PendingBytes: state.Bytes, MaxPersist: time.Duration(q.maxPersist.Load())}
	var err error
	select {
	case <-q.fault:
		err = q.faultErr
	default:
	}
	if q.drainErr != nil && !errors.Is(q.drainErr, context.Canceled) {
		err = errors.Join(err, q.drainErr)
	}
	if s.StageDropped+s.FullDropped+s.FaultDropped+s.Uncertain > 0 {
		err = errors.Join(err, errors.New("durable spool acquisition incomplete"))
	}
	if s.Initial+s.Persisted != s.Acked+s.Pending && err == nil {
		err = errors.New("durable spool accounting mismatch")
	}
	if s.Received != s.Persisted+s.StageDropped+s.FullDropped+s.FaultDropped+s.Uncertain && err == nil {
		err = errors.New("durable spool input accounting mismatch")
	}
	return s, errors.Join(err, closeErr)
}
