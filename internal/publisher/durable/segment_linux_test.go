//go:build linux

package durable

import (
	"bytes"
	"errors"
	"fmt"
	"testing"
	"time"
	"vatiolens/internal/publisher/spool"
)

func TestSegmentBackendOfflineReplay(t *testing.T) {
	c := cfg(t, 64)
	c.Format = "segment"
	q, e := Start(c, "segment-test", 64, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	for i := 0; i < 40; i++ {
		if !q.Offer([]byte(fmt.Sprintf("original-%02d", i))) {
			t.Fatal("offer")
		}
	}
	s, e := q.Finish(time.Millisecond)
	if e != nil || s.Persisted != 40 || s.Pending != 40 {
		t.Fatal(s, e)
	}
	wrong := c
	wrong.Format = "file"
	if _, e = Start(wrong, "segment-test", 64, func([]byte) error { return nil }, noop, noop); !errors.Is(e, spool.ErrCorrupt) {
		t.Fatal("format mismatch", e)
	}
	n := 0
	q, e = Start(c, "segment-test", 64, func(p []byte) error {
		if !bytes.Equal(p, []byte(fmt.Sprintf("original-%02d", n))) {
			return errors.New("payload mismatch")
		}
		n++
		return nil
	}, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	s, e = q.Finish(time.Second)
	if e != nil || s.Initial != 40 || s.Acked != 40 || s.Pending != 0 || n != 40 {
		t.Fatal(s, e, n)
	}
}

func TestSegmentFormatSelection(t *testing.T) {
	for _, k := range []string{"VATIOLENS_SPOOL_DIR", "VATIOLENS_SPOOL_FORMAT", "VATIOLENS_SPOOL_MAX_RECORDS", "VATIOLENS_SPOOL_MAX_BYTES", "VATIOLENS_SPOOL_RESERVE_BYTES"} {
		t.Setenv(k, "")
	}
	t.Setenv("VATIOLENS_SPOOL_FORMAT", "segment")
	if _, e := ConfigFromEnv(); e == nil {
		t.Fatal("format without directory")
	}
	t.Setenv("VATIOLENS_SPOOL_DIR", t.TempDir())
	if c, e := ConfigFromEnv(); e != nil || c.Format != "segment" {
		t.Fatal(c, e)
	}
	t.Setenv("VATIOLENS_SPOOL_FORMAT", "typo")
	if _, e := ConfigFromEnv(); e == nil {
		t.Fatal("unknown format accepted")
	}
	c := cfg(t, 64)
	c.Format = "file"
	q, e := Start(c, "file-test", 64, func([]byte) error { return errors.New("offline") }, noop, noop)
	if e != nil {
		t.Fatal(e)
	}
	if !q.Offer([]byte("original")) {
		t.Fatal("offer")
	}
	if _, e = q.Finish(time.Millisecond); e != nil {
		t.Fatal(e)
	}
	c.Format = "segment"
	if _, e = Start(c, "file-test", 64, func([]byte) error { return nil }, noop, noop); !errors.Is(e, spool.ErrCorrupt) {
		t.Fatal("format mismatch", e)
	}
}
