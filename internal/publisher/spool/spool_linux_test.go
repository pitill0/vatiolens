//go:build linux

package spool

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"sync"
	"syscall"
	"testing"
	"time"
)

var normal = Limits{MaxRecords: 100, MaxBytes: 1 << 20, ReserveBytes: 4096}

func privateDir(t *testing.T) string {
	t.Helper()
	d := t.TempDir()
	if e := os.Chmod(d, 0700); e != nil {
		t.Fatal(e)
	}
	return d
}
func open(t *testing.T, dir, scope string, l Limits) *Spool {
	t.Helper()
	s, e := Open(dir, scope, l)
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() {
		if e := s.Close(); e != nil {
			t.Error(e)
		}
	})
	return s
}
func offer(t *testing.T, s *Spool, p string) {
	t.Helper()
	if e := s.Offer([]byte(p)); e != nil {
		t.Fatal(e)
	}
}
func drain(t *testing.T, s *Spool, want []string) {
	t.Helper()
	s.Seal()
	var got []string
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	stats, e := s.Drain(ctx, func(p []byte) error { got = append(got, string(p)); return nil }, time.Millisecond)
	if e != nil || !reflect.DeepEqual(got, want) || stats.Acked != len(want) || s.State() != (State{}) {
		t.Fatal(got, stats, e, s.State())
	}
}
func TestReopenFIFO(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", normal)
	p := []byte("original")
	if e := s.Offer(p); e != nil {
		t.Fatal(e)
	}
	p[0] = 'X'
	offer(t, s, "second")
	if s.State() != (State{2, 14 + 2*overhead}) {
		t.Fatal(s.State())
	}
	if e := s.Close(); e != nil {
		t.Fatal(e)
	}
	s = open(t, dir, "source", normal)
	offer(t, s, "third")
	drain(t, s, []string{"original", "second", "third"})
	if e := s.Close(); e != nil {
		t.Fatal(e)
	}
	s = open(t, dir, "source", normal)
	if s.State() != (State{}) {
		t.Fatal(s.State())
	}
}
func TestRejectNewestAndReopenWithLowerLimit(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", Limits{2, 100, 4096})
	offer(t, s, "first")
	offer(t, s, "second")
	if !errors.Is(s.Offer([]byte("third")), ErrFull) {
		t.Fatal("count limit")
	}
	s.Close()
	s = open(t, dir, "source", Limits{1, 40, 4096})
	if !errors.Is(s.Offer([]byte("new")), ErrFull) {
		t.Fatal("lower limit")
	}
	drain(t, s, []string{"first", "second"})
}
func TestByteLimitAndReserve(t *testing.T) {
	s := open(t, privateDir(t), "source", Limits{10, overhead + 4, 4096})
	offer(t, s, "1234")
	if !errors.Is(s.Offer([]byte("1")), ErrFull) {
		t.Fatal("byte limit")
	}
	s2 := open(t, privateDir(t), "source", Limits{10, 100, ^uint64(0)})
	if !errors.Is(s2.Offer([]byte("1")), ErrFull) || s2.State() != (State{}) {
		t.Fatal("reserve limit")
	}
}
func TestRetryAndCancellation(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", normal)
	offer(t, s, "same")
	offer(t, s, "later")
	ctx, cancel := context.WithCancel(context.Background())
	calls := 0
	stats, e := s.Drain(ctx, func(p []byte) error {
		calls++
		if string(p) != "same" {
			t.Fatal("out of order")
		}
		if calls == 2 {
			cancel()
		}
		return errors.New("no PUBACK")
	}, time.Millisecond)
	if !errors.Is(e, context.Canceled) || stats != (Delivery{0, 2}) || s.State().Pending != 2 {
		t.Fatal(stats, e, s.State())
	}
	s.Close()
	s = open(t, dir, "source", normal)
	drain(t, s, []string{"same", "later"})
}
func TestScopeLockAndPermissions(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", normal)
	if _, e := Open(dir, "source", normal); !errors.Is(e, ErrBusy) {
		t.Fatal(e)
	}
	s.Close()
	if _, e := Open(dir, "different", normal); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	if e := os.Chmod(dir, 0755); e != nil {
		t.Fatal(e)
	}
	if _, e := Open(dir, "source", normal); e == nil {
		t.Fatal("unsafe mode")
	}
	alias := filepath.Join(privateDir(t), "link")
	if e := os.Symlink(dir, alias); e != nil {
		t.Fatal(e)
	}
	if _, e := Open(alias, "source", normal); e == nil {
		t.Fatal("symlink accepted")
	}
}
func TestCorruptionPreserved(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", normal)
	offer(t, s, "original")
	s.Close()
	p := filepath.Join(dir, "00000000000000000001.msg")
	raw, e := os.ReadFile(p)
	if e != nil {
		t.Fatal(e)
	}
	raw[len(raw)-1] ^= 1
	if e = os.WriteFile(p, raw, 0600); e != nil {
		t.Fatal(e)
	}
	if _, e = Open(dir, "source", normal); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	if b, e := os.ReadFile(p); e != nil || !reflect.DeepEqual(b, raw) {
		t.Fatal("corruption removed", e)
	}
}
func TestCrashHelper(t *testing.T) {
	dir := os.Getenv("VATIOLENS_SPOOL_TEST_CRASH_DIR")
	if dir == "" {
		return
	}
	s, e := Open(dir, "source", normal)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Offer([]byte("committed")); e != nil {
		t.Fatal(e)
	}
	if e = os.WriteFile(filepath.Join(dir, ".pending-interrupted"), []byte("partial"), 0600); e != nil {
		t.Fatal(e)
	}
	if os.Getenv("VATIOLENS_SPOOL_TEST_ACK") == "1" {
		_, _ = s.Drain(context.Background(), func([]byte) error { os.Exit(42); return nil }, time.Millisecond)
		t.Fatal("not reached")
	}
	if os.Getenv("VATIOLENS_SPOOL_TEST_ACK") == "kill" {
		_ = syscall.Kill(os.Getpid(), syscall.SIGKILL)
		select {}
	}
	os.Exit(42)
}
func TestProcessExitAndUncertainACK(t *testing.T) {
	for _, ack := range []string{"0", "1", "kill"} {
		t.Run(ack, func(t *testing.T) {
			dir := privateDir(t)
			cmd := exec.Command(os.Args[0], "-test.run=^TestCrashHelper$")
			cmd.Env = append(os.Environ(), "VATIOLENS_SPOOL_TEST_CRASH_DIR="+dir, "VATIOLENS_SPOOL_TEST_ACK="+ack)
			if b, e := cmd.CombinedOutput(); !isExpectedExit(e, ack) {
				t.Fatal(e, string(b))
			}
			s := open(t, dir, "source", normal)
			if _, e := os.Stat(filepath.Join(dir, ".pending-interrupted")); !os.IsNotExist(e) {
				t.Fatal("unfinished temp not removed", e)
			}
			drain(t, s, []string{"committed"})
		})
	}
}
func TestNetworkDoesNotHoldQueueLock(t *testing.T) {
	s := open(t, privateDir(t), "source", normal)
	offer(t, s, "first")
	entered, release := make(chan struct{}), make(chan struct{})
	done := make(chan error, 1)
	var once sync.Once
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	go func() {
		_, e := s.Drain(ctx, func(p []byte) error { once.Do(func() { close(entered); <-release }); return nil }, time.Millisecond)
		done <- e
	}()
	select {
	case <-entered:
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	if _, e := s.Drain(ctx, func([]byte) error { return nil }, time.Millisecond); !errors.Is(e, ErrBusy) {
		t.Fatal(e)
	}
	offered := make(chan error, 1)
	go func() { offered <- s.Offer([]byte("second")) }()
	select {
	case e := <-offered:
		if e != nil {
			t.Error(e)
		}
	case <-ctx.Done():
		t.Error("offer blocked by network")
	}
	s.Seal()
	close(release)
	if e := <-done; e != nil || s.State() != (State{}) {
		t.Fatal(e, s.State())
	}
}
func TestConcurrentOffersAndDrain(t *testing.T) {
	s := open(t, privateDir(t), "source", normal)
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	got := make(map[string]int)
	done := make(chan error, 1)
	go func() {
		_, e := s.Drain(ctx, func(p []byte) error { got[string(p)]++; return nil }, time.Millisecond)
		done <- e
	}()
	var wg sync.WaitGroup
	for i := 0; i < 4; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			for j := 0; j < 20; j++ {
				if e := s.Offer([]byte(fmt.Sprintf("%d:%d", i, j))); e != nil {
					t.Error(e)
				}
			}
		}(i)
	}
	wg.Wait()
	s.Seal()
	if e := <-done; e != nil || len(got) != 80 {
		t.Fatal(e, len(got))
	}
	for _, n := range got {
		if n != 1 {
			t.Fatal("duplicate", n)
		}
	}
}
func TestCorruptionDuringDrain(t *testing.T) {
	dir := privateDir(t)
	s := open(t, dir, "source", normal)
	offer(t, s, "original")
	if e := os.WriteFile(filepath.Join(dir, "00000000000000000001.msg"), []byte("bad"), 0600); e != nil {
		t.Fatal(e)
	}
	s.Seal()
	if _, e := s.Drain(context.Background(), func([]byte) error { t.Fatal("sent corrupt record"); return nil }, time.Millisecond); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	if s.State().Pending != 1 {
		t.Fatal("lost record")
	}
}

func TestRetryThenACK(t *testing.T) {
	s := open(t, privateDir(t), "source", normal)
	offer(t, s, "first")
	offer(t, s, "second")
	s.Seal()
	var got []string
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	stats, e := s.Drain(ctx, func(p []byte) error {
		got = append(got, string(p))
		if len(got) == 1 {
			return errors.New("lost PUBACK")
		}
		return nil
	}, time.Millisecond)
	if e != nil || stats != (Delivery{2, 1}) || !reflect.DeepEqual(got, []string{"first", "first", "second"}) || s.State() != (State{}) {
		t.Fatal(stats, e, got, s.State())
	}
}
func TestInvalidInputAndSeal(t *testing.T) {
	dir := privateDir(t)
	if _, e := Open(dir, "", normal); e == nil {
		t.Fatal("empty scope")
	}
	if _, e := Open(dir, "source", Limits{}); e == nil {
		t.Fatal("bad limits")
	}
	s := open(t, dir, "source", normal)
	if s.Offer(nil) == nil || s.Offer(make([]byte, maxPayload+1)) == nil {
		t.Fatal("invalid payload accepted")
	}
	s.Seal()
	if !errors.Is(s.Offer([]byte("late")), ErrClosed) {
		t.Fatal("accepted after seal")
	}
	stats, e := s.Drain(context.Background(), func([]byte) error { t.Fatal("unexpected send"); return nil }, time.Millisecond)
	if e != nil || stats != (Delivery{}) {
		t.Fatal(stats, e)
	}
}
func isExpectedExit(e error, mode string) bool {
	var x *exec.ExitError
	if !errors.As(e, &x) {
		return false
	}
	if mode == "kill" {
		status, ok := x.Sys().(syscall.WaitStatus)
		return ok && status.Signaled() && status.Signal() == syscall.SIGKILL
	}
	return x.ExitCode() == 42
}
