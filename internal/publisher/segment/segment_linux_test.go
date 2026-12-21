//go:build linux

package segment

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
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

var limits = Limits{MaxRecords: 1000, MaxBytes: 16 << 20, ReserveBytes: 4096}

const scope = "test-broker|grid|source"

func directory(t *testing.T) string {
	t.Helper()
	p := t.TempDir()
	if e := os.Chmod(p, 0700); e != nil {
		t.Fatal(e)
	}
	return p
}
func open(t *testing.T, p string, l Limits) *Queue {
	t.Helper()
	q, e := Open(p, scope, l)
	if e != nil {
		t.Fatal(e)
	}
	return q
}
func payload(n int) []byte { return []byte(fmt.Sprintf("original-%06d\x00", n)) }
func offer(t *testing.T, q *Queue, n int) {
	t.Helper()
	if e := q.Offer(payload(n)); e != nil {
		t.Fatal(e)
	}
}
func closeQ(t *testing.T, q *Queue) {
	t.Helper()
	if e := q.Close(); e != nil {
		t.Fatal(e)
	}
}
func drain(t *testing.T, q *Queue, want []int) {
	t.Helper()
	q.Seal()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	got := [][]byte{}
	d, e := q.Drain(ctx, func(p []byte) error { got = append(got, append([]byte(nil), p...)); return nil }, time.Millisecond)
	if e != nil || d.Acked != len(want) {
		t.Fatalf("drain: %+v %v", d, e)
	}
	exp := [][]byte{}
	for _, n := range want {
		exp = append(exp, payload(n))
	}
	if !reflect.DeepEqual(got, exp) {
		t.Fatalf("FIFO mismatch got=%q expected=%q", got, exp)
	}
	s := q.State()
	if s.Pending != 0 || s.Retained != 0 || s.Bytes != 0 || s.RetainedBytes != 0 || s.Segments != 0 {
		t.Fatal(s)
	}
}
func seq(start, end int) []int {
	a := []int{}
	for i := start; i < end; i++ {
		a = append(a, i)
	}
	return a
}
func TestReopenFIFOAndSegments(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	for i := 0; i < 70; i++ {
		offer(t, q, i)
	}
	s := q.State()
	if s.Pending != 70 || s.Segments != 3 || s.Retained != 70 {
		t.Fatal(s)
	}
	closeQ(t, q)
	q = open(t, p, limits)
	drain(t, q, seq(0, 70))
	closeQ(t, q)
}
func TestCapacityAndRetainedPrefix(t *testing.T) {
	p := directory(t)
	l := limits
	l.MaxRecords = 3
	q := open(t, p, l)
	for i := 0; i < 3; i++ {
		offer(t, q, i)
	}
	if e := q.Offer(payload(3)); !errors.Is(e, ErrFull) {
		t.Fatal(e)
	}
	drain(t, q, seq(0, 3))
	closeQ(t, q)
	q = open(t, p, limits)
	offer(t, q, 4)
	ctx, cancel := context.WithCancel(context.Background())
	d, e := q.Drain(ctx, func([]byte) error { cancel(); return nil }, time.Millisecond)
	if !errors.Is(e, context.Canceled) || d.Acked != 1 {
		t.Fatal(d, e)
	}
	s := q.State()
	if s.Pending != 0 || s.Retained != 1 || s.Segments != 1 {
		t.Fatal(s)
	}
	q.Seal()
	s = q.State()
	if s.Retained != 0 {
		t.Fatal(s)
	}
	closeQ(t, q)
}
func TestBytesReserveAndLowerLimit(t *testing.T) {
	p := directory(t)
	l := limits
	l.MaxBytes = int64(len(payload(0)) + overhead)
	q := open(t, p, l)
	offer(t, q, 0)
	if e := q.Offer(payload(1)); !errors.Is(e, ErrFull) {
		t.Fatal(e)
	}
	closeQ(t, q)
	l.MaxBytes = overhead + 1
	q = open(t, p, l)
	if e := q.Offer(payload(1)); !errors.Is(e, ErrFull) {
		t.Fatal(e)
	}
	drain(t, q, seq(0, 1))
	closeQ(t, q)
	l = limits
	l.ReserveBytes = ^uint64(0)
	q = open(t, p, l)
	if e := q.Offer(payload(0)); !errors.Is(e, ErrFull) {
		t.Fatal(e)
	}
	closeQ(t, q)
}
func TestFullSegmentReclaimedBeforePartial(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	for i := 0; i < 35; i++ {
		offer(t, q, i)
	}
	ctx, cancel := context.WithCancel(context.Background())
	n := 0
	d, e := q.Drain(ctx, func(b []byte) error {
		if !bytes.Equal(b, payload(n)) {
			t.Fatalf("payload %q", b)
		}
		n++
		if n == 33 {
			cancel()
		}
		return nil
	}, time.Millisecond)
	if !errors.Is(e, context.Canceled) || d.Acked != 33 {
		t.Fatal(d, e)
	}
	s := q.State()
	if s.Pending != 2 || s.Retained != 3 || s.Segments != 1 {
		t.Fatal(s)
	}
	if _, e = os.Stat(filepath.Join(p, name(1, false))); !os.IsNotExist(e) {
		t.Fatal(e)
	}
	closeQ(t, q)
	q = open(t, p, limits)
	drain(t, q, seq(32, 35))
	closeQ(t, q)
}
func TestIdentityLockAndPermissions(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	if _, e := Open(p, scope, limits); !errors.Is(e, ErrBusy) {
		t.Fatal(e)
	}
	offer(t, q, 1)
	closeQ(t, q)
	if _, e := Open(p, "another", limits); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	f := filepath.Join(p, name(1, false))
	if e := os.Chmod(f, 0644); e != nil {
		t.Fatal(e)
	}
	if _, e := Open(p, scope, limits); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	if e := os.Chmod(f, 0600); e != nil {
		t.Fatal(e)
	}
	q = open(t, p, limits)
	drain(t, q, []int{1})
	closeQ(t, q)
}
func TestCorruptAndClosedTruncatedPreserved(t *testing.T) {
	for _, truncated := range []bool{false, true} {
		t.Run(fmt.Sprint(truncated), func(t *testing.T) {
			p := directory(t)
			q := open(t, p, limits)
			offer(t, q, 1)
			closeQ(t, q)
			f := filepath.Join(p, name(1, false))
			b, e := os.ReadFile(f)
			if e != nil {
				t.Fatal(e)
			}
			if truncated {
				b = b[:len(b)-1]
			} else {
				b[headerSize] ^= 1
			}
			if e = os.WriteFile(f, b, 0600); e != nil {
				t.Fatal(e)
			}
			if _, e = Open(p, scope, limits); !errors.Is(e, ErrCorrupt) {
				t.Fatal(e)
			}
			got, e := os.ReadFile(f)
			if e != nil || !bytes.Equal(got, b) {
				t.Fatal("corruption altered")
			}
		})
	}
}
func TestActiveCorruptionPreserved(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	offer(t, q, 1)
	f := filepath.Join(p, name(1, true))
	b, e := os.ReadFile(f)
	if e != nil {
		t.Fatal(e)
	}
	b[headerSize] ^= 1
	if e = os.WriteFile(f, b, 0600); e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	_, e = q.Drain(ctx, func([]byte) error { t.Fatal("corrupt data delivered"); return nil }, time.Millisecond)
	if !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	closeQ(t, q)
	if _, e = Open(p, scope, limits); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	got, _ := os.ReadFile(f)
	if !bytes.Equal(got, b) {
		t.Fatal("active corruption altered")
	}
}
func TestNetworkDoesNotHoldLock(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	offer(t, q, 0)
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	entered := make(chan struct{})
	release := make(chan struct{})
	done := make(chan error, 1)
	go func() {
		_, e := q.Drain(ctx, func(b []byte) error {
			if bytes.Equal(b, payload(0)) {
				close(entered)
				<-release
			}
			return nil
		}, time.Millisecond)
		done <- e
	}()
	select {
	case <-entered:
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	offered := make(chan error, 1)
	go func() { offered <- q.Offer(payload(1)) }()
	select {
	case e := <-offered:
		if e != nil {
			t.Fatal(e)
		}
	case <-ctx.Done():
		close(release)
		t.Fatal("Offer blocked on networking")
	}
	if _, e := q.Drain(ctx, func([]byte) error { return nil }, time.Millisecond); !errors.Is(e, ErrBusy) {
		t.Fatal(e)
	}
	if e := q.Close(); !errors.Is(e, ErrBusy) {
		t.Fatal(e)
	}
	q.Seal()
	close(release)
	if e := <-done; e != nil {
		t.Fatal(e)
	}
	closeQ(t, q)
}
func TestConcurrentOffersAndDrain(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	got := map[string]bool{}
	done := make(chan error, 1)
	go func() {
		_, e := q.Drain(ctx, func(b []byte) error {
			if got[string(b)] {
				return errors.New("duplicate")
			}
			got[string(b)] = true
			return nil
		}, time.Millisecond)
		done <- e
	}()
	var wg sync.WaitGroup
	errc := make(chan error, 120)
	for i := 0; i < 4; i++ {
		wg.Add(1)
		go func(k int) {
			defer wg.Done()
			for j := 0; j < 30; j++ {
				if e := q.Offer(payload(k*30 + j)); e != nil {
					errc <- e
				}
			}
		}(i)
	}
	wg.Wait()
	close(errc)
	for e := range errc {
		t.Error(e)
	}
	q.Seal()
	if e := <-done; e != nil {
		t.Fatal(e)
	}
	if len(got) != 120 {
		t.Fatal(len(got))
	}
	closeQ(t, q)
}
func TestRetryExactBytes(t *testing.T) {
	q := open(t, directory(t), limits)
	offer(t, q, 9)
	q.Seal()
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	n := 0
	d, e := q.Drain(ctx, func(b []byte) error {
		if !bytes.Equal(b, payload(9)) {
			t.Fatal(b)
		}
		n++
		if n == 1 {
			return errors.New("uncertain")
		}
		return nil
	}, time.Millisecond)
	if e != nil || d.Acked != 1 || d.Retries != 1 {
		t.Fatal(d, e)
	}
	closeQ(t, q)
}

// Child commits 35 frames, then either leaves an acknowledged prefix of the
// last segment or writes a deliberately incomplete append. Parent kills it.
func TestCrashHelper(t *testing.T) {
	mode := os.Getenv("VL_SEGMENT_CRASH")
	if mode == "" {
		return
	}
	p := os.Getenv("VL_SEGMENT_PATH")
	q := open(t, p, limits)
	for i := 0; i < 35; i++ {
		offer(t, q, i)
	}
	if mode == "tail" {
		f, e := os.OpenFile(filepath.Join(p, name(2, true)), os.O_WRONLY|os.O_APPEND, 0600)
		if e != nil {
			t.Fatal(e)
		}
		b := encode(payload(35))
		if _, e = f.Write(b[:headerSize+3]); e != nil {
			t.Fatal(e)
		}
		if e = f.Close(); e != nil {
			t.Fatal(e)
		}
		fmt.Println("KILL_READY")
		for {
			time.Sleep(time.Second)
		}
	}
	n := 0
	_, _ = q.Drain(context.Background(), func(b []byte) error {
		if n == 33 {
			fmt.Println("KILL_READY")
			for {
				time.Sleep(time.Second)
			}
		}
		n++
		return nil
	}, time.Millisecond)
	t.Fatal("unexpected drain return")
}
func killChild(t *testing.T, p, mode string) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestCrashHelper$")
	cmd.Env = append(os.Environ(), "VL_SEGMENT_CRASH="+mode, "VL_SEGMENT_PATH="+p)
	out, e := cmd.StdoutPipe()
	if e != nil {
		t.Fatal(e)
	}
	cmd.Stderr = cmd.Stdout
	if e = cmd.Start(); e != nil {
		t.Fatal(e)
	}
	ready := false
	s := bufio.NewScanner(out)
	for s.Scan() {
		if s.Text() == "KILL_READY" {
			ready = true
			break
		}
		t.Log(s.Text())
	}
	if !ready {
		_ = cmd.Wait()
		t.Fatal("child not ready")
	}
	if e = cmd.Process.Kill(); e != nil {
		_ = cmd.Wait()
		t.Fatal(e)
	}
	e = cmd.Wait()
	var exit *exec.ExitError
	if !errors.As(e, &exit) {
		t.Fatalf("expected SIGKILL, got %v", e)
	}
	status, ok := exit.Sys().(syscall.WaitStatus)
	if !ok || !status.Signaled() || status.Signal() != syscall.SIGKILL {
		t.Fatalf("not SIGKILL: %v", exit)
	}
}
func TestSIGKILLReplayAndTornTail(t *testing.T) {
	for _, mode := range []string{"ack", "tail"} {
		t.Run(mode, func(t *testing.T) {
			p := directory(t)
			killChild(t, p, mode)
			q := open(t, p, limits)
			if mode == "ack" {
				if q.State().Pending != 3 {
					t.Fatal(q.State())
				}
				drain(t, q, seq(32, 35))
			} else {
				if q.State().Pending != 35 || q.State().RecoveredTailBytes != headerSize+3 {
					t.Fatal(q.State())
				}
				f, e := filepath.Glob(filepath.Join(p, "recovery-*.tail"))
				if e != nil || len(f) != 1 {
					t.Fatal(f, e)
				}
				b, e := os.ReadFile(f[0])
				if e != nil || !bytes.Equal(b, encode(payload(35))[:headerSize+3]) {
					t.Fatal("evidence mismatch", e)
				}
				drain(t, q, seq(0, 35))
			}
			closeQ(t, q)
			q = open(t, p, limits)
			drain(t, q, nil)
			closeQ(t, q)
		})
	}
}
func TestTornTailIdempotentEvidence(t *testing.T) {
	p := directory(t)
	killChild(t, p, "tail")
	q := open(t, p, limits)
	closeQ(t, q)
	q = open(t, p, limits)
	if q.State().RecoveredTailBytes != 0 || q.State().Pending != 35 {
		t.Fatal(q.State())
	}
	drain(t, q, seq(0, 35))
	closeQ(t, q)
	f, e := filepath.Glob(filepath.Join(p, "recovery-*.tail"))
	if e != nil || len(f) != 1 {
		t.Fatal(f, e)
	}
}
func TestParseTornAndCorrupt(t *testing.T) {
	b := encode(payload(1))
	for i := 1; i < len(b); i++ {
		_, _, partial, e := parse(b[:i])
		if !partial || e != nil {
			t.Fatal(i, e)
		}
	}
	for _, i := range []int{0, 7, 9, headerSize, len(b) - 1} {
		c := append([]byte(nil), b...)
		c[i] ^= 1
		_, _, partial, e := parse(c)
		if partial || !errors.Is(e, ErrCorrupt) {
			t.Fatal(i, e)
		}
	}
}

func TestMissingInteriorSegmentFailsClosed(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	for i := 0; i < 70; i++ {
		offer(t, q, i)
	}
	closeQ(t, q)
	if e := os.Remove(filepath.Join(p, name(2, false))); e != nil {
		t.Fatal(e)
	}
	if _, e := Open(p, scope, limits); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
}
func TestExistingTailEvidenceBeforeTruncation(t *testing.T) {
	p := directory(t)
	killChild(t, p, "tail")
	b := encode(payload(35))[:headerSize+3]
	name := fmt.Sprintf("recovery-%020d-%d-%x.tail", 2, 3*len(encode(payload(32))), sha256.Sum256(b))
	if e := os.WriteFile(filepath.Join(p, name), b, 0600); e != nil {
		t.Fatal(e)
	}
	q := open(t, p, limits)
	if q.State().RecoveredTailBytes != int64(len(b)) {
		t.Fatal(q.State())
	}
	drain(t, q, seq(0, 35))
	closeQ(t, q)
	f, e := filepath.Glob(filepath.Join(p, "recovery-*.tail"))
	if e != nil || len(f) != 1 {
		t.Fatal(f, e)
	}
}
func TestCapacityReclaimsAckedActive(t *testing.T) {
	p := directory(t)
	l := limits
	l.MaxRecords = 1
	q := open(t, p, l)
	offer(t, q, 0)
	ctx, cancel := context.WithCancel(context.Background())
	d, e := q.Drain(ctx, func([]byte) error { cancel(); return nil }, time.Millisecond)
	if !errors.Is(e, context.Canceled) || d.Acked != 1 {
		t.Fatal(d, e)
	}
	offer(t, q, 1)
	drain(t, q, []int{1})
	closeQ(t, q)
}
func TestEmptyOpenRecoveryDoesNotLeaveGap(t *testing.T) {
	p := directory(t)
	q := open(t, p, limits)
	for i := 0; i < 32; i++ {
		offer(t, q, i)
	}
	closeQ(t, q)
	if e := os.WriteFile(filepath.Join(p, name(2, true)), nil, 0600); e != nil {
		t.Fatal(e)
	}
	q = open(t, p, limits)
	offer(t, q, 32)
	closeQ(t, q)
	q = open(t, p, limits)
	drain(t, q, seq(0, 33))
	closeQ(t, q)
}
