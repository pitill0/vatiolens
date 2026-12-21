//go:build linux

package durable

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"
	"vatiolens/internal/publisher/spool"
)

func cfg(t *testing.T, n int) Config {
	t.Helper()
	d := t.TempDir()
	if e := os.Chmod(d, 0700); e != nil {
		t.Fatal(e)
	}
	return Config{Dir: d, Limits: spool.Limits{MaxRecords: n, MaxBytes: 1 << 20, ReserveBytes: 4096}}
}
func noop() {}
func TestOfflineFinishAndReplay(t *testing.T) {
	c := cfg(t, 10)
	q, e := Start(c, "source", 10, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	for _, p := range [][]byte{[]byte("first"), []byte("second"), []byte("third")} {
		if !q.Offer(p) {
			t.Fatal("staging")
		}
		p[0] = 'X'
	}
	s, e := q.Finish(time.Millisecond)
	if e != nil || s.Persisted != 3 || s.Pending != 3 || s.Acked != 0 {
		t.Fatal(s, e)
	}
	var got [][]byte
	q, e = Start(c, "source", 10, func(p []byte) error { got = append(got, p); return nil }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	if !q.Offer([]byte("fourth")) {
		t.Fatal("staging")
	}
	s, e = q.Finish(time.Second)
	if e != nil || s.Initial != 3 || s.Persisted != 1 || s.Acked != 4 || s.Pending != 0 || !bytes.Equal(bytes.Join(got, []byte(",")), []byte("first,second,third,fourth")) {
		t.Fatal(s, e, got)
	}
}
func TestMemoryStageRejectsWithoutWaiting(t *testing.T) {
	q := &Queue{stage: make(chan []byte, 1), fault: make(chan struct{})}
	p := []byte("original")
	if !q.Offer(p) {
		t.Fatal("first")
	}
	p[0] = 'X'
	if q.Offer([]byte("second")) || q.Offer(make([]byte, MaxPayload+1)) || q.stageDropped.Load() != 2 || q.received.Load() != 3 {
		t.Fatal("stage accounting")
	}
	if string(<-q.stage) != "original" {
		t.Fatal("mutable staging")
	}
}
func TestDiskFullRejectNewest(t *testing.T) {
	c := cfg(t, 1)
	q, e := Start(c, "scope", 10, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	q.Offer([]byte("one"))
	q.Offer([]byte("two"))
	s, e := q.Finish(time.Millisecond)
	if e == nil || s.FullDropped != 1 || s.Persisted != 1 || s.Pending != 1 || s.Received != 2 {
		t.Fatal(s, e)
	}
}
func TestNetworkDoesNotBlockStaging(t *testing.T) {
	c := cfg(t, 10)
	entered := make(chan struct{})
	release := make(chan struct{})
	var once sync.Once
	q, e := Start(c, "scope", 10, func([]byte) error { once.Do(func() { close(entered); <-release }); return nil }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	q.Offer([]byte("one"))
	select {
	case <-entered:
	case <-time.After(5 * time.Second):
		close(release)
		t.Fatal("send not started")
	}
	q.Offer([]byte("two"))
	deadline := time.Now().Add(5 * time.Second)
	for q.persisted.Load() != 2 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if q.persisted.Load() != 2 {
		close(release)
		t.Fatal("disk worker blocked by network")
	}
	close(release)
	s, e := q.Finish(time.Second)
	if e != nil || s.Acked != 2 || s.Pending != 0 {
		t.Fatal(s, e)
	}
}
func TestCorruptReopenFailsBeforeAcquisition(t *testing.T) {
	c := cfg(t, 10)
	q, e := Start(c, "scope", 10, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	q.Offer([]byte("one"))
	if _, e = q.Finish(time.Millisecond); e != nil {
		t.Fatal(e)
	}
	p := filepath.Join(c.Dir, "00000000000000000001.msg")
	if e = os.WriteFile(p, []byte("bad"), 0600); e != nil {
		t.Fatal(e)
	}
	if _, e = Start(c, "scope", 10, func([]byte) error { return nil }, noop, noop); e == nil {
		t.Fatal("corruption accepted")
	}
	if _, e = os.Stat(p); e != nil {
		t.Fatal("evidence removed")
	}
}
func TestConfigStrictOptIn(t *testing.T) {
	for _, k := range []string{"VATIOLENS_SPOOL_DIR", "VATIOLENS_SPOOL_MAX_RECORDS", "VATIOLENS_SPOOL_MAX_BYTES", "VATIOLENS_SPOOL_RESERVE_BYTES", "VATIOLENS_SPOOL_FORMAT"} {
		t.Setenv(k, "")
	}
	if c, e := ConfigFromEnv(); e != nil || c.Dir != "" {
		t.Fatal(c, e)
	}
	t.Setenv("VATIOLENS_SPOOL_MAX_RECORDS", "3")
	if _, e := ConfigFromEnv(); e == nil {
		t.Fatal("ignored limits")
	}
	t.Setenv("VATIOLENS_SPOOL_DIR", t.TempDir())
	if c, e := ConfigFromEnv(); e != nil || c.Limits.MaxRecords != 3 {
		t.Fatal(c, e)
	}
	t.Setenv("VATIOLENS_SPOOL_MAX_BYTES", "-1")
	if _, e := ConfigFromEnv(); e == nil {
		t.Fatal("negative limit")
	}
}

// A diagnostic measurement, not a platform-independent latency requirement.
func TestPersistenceTimingSample(t *testing.T) {
	c := cfg(t, 200)
	q, e := Start(c, "timing", 128, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	var maxOffer time.Duration
	for i := 0; i < 100; i++ {
		start := time.Now()
		ok := q.Offer(make([]byte, 1024))
		if elapsed := time.Since(start); elapsed > maxOffer {
			maxOffer = elapsed
		}
		if !ok {
			t.Fatal("unexpected staging drop")
		}
	}
	s, e := q.Finish(time.Millisecond)
	if e != nil || s.Persisted != 100 || s.Pending != 100 {
		t.Fatal(s, e)
	}
	t.Logf("SPOOL_TIMING records=100 payload_bytes=1024 max_offer_us=%d max_persist_us=%d", maxOffer.Microseconds(), s.MaxPersist.Microseconds())
}

func TestActiveCorruptionStopsAcquisition(t *testing.T) {
	c := cfg(t, 10)
	entered := make(chan struct{})
	release := make(chan struct{})
	fault := make(chan struct{})
	var once sync.Once
	q, e := Start(c, "fault", 10, func([]byte) error { once.Do(func() { close(entered); <-release }); return nil }, noop, func() { close(fault) })
	if e != nil {
		t.Fatal(e)
	}
	q.Offer([]byte("one"))
	q.Offer([]byte("two"))
	select {
	case <-entered:
	case <-time.After(5 * time.Second):
		close(release)
		t.Fatal("send not started")
	}
	deadline := time.Now().Add(5 * time.Second)
	for q.Committed() != 2 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if q.Committed() != 2 {
		close(release)
		t.Fatal("not persisted")
	}
	p := filepath.Join(c.Dir, "00000000000000000002.msg")
	if e = os.WriteFile(p, []byte("bad"), 0600); e != nil {
		close(release)
		t.Fatal(e)
	}
	close(release)
	select {
	case <-fault:
	case <-time.After(5 * time.Second):
		t.Fatal("acquisition cancellation not requested")
	}
	if q.Offer([]byte("three")) {
		t.Fatal("accepted after fault")
	}
	s, e := q.Finish(time.Second)
	if e == nil || s.Acked != 1 || s.Pending != 1 || s.FaultDropped != 1 {
		t.Fatal(s, e)
	}
	if b, e := os.ReadFile(p); e != nil || string(b) != "bad" {
		t.Fatal("corruption not preserved", e)
	}
}
