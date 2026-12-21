//go:build linux

package publisher

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"vatiolens/internal/publisher/segment"
	"vatiolens/internal/publisher/spool"
)

// The actual broker scope must reject even a scheme-only change, retaining
// committed messages for the original scope. No network or reference paths.
func TestTransportScopeMigration(t *testing.T) {
	type handle struct {
		offer   func([]byte) error
		close   func() error
		pending func() int
		drain   func(context.Context, func([]byte) error) error
	}
	limits := spool.Limits{MaxRecords: 32, MaxBytes: 1 << 20, ReserveBytes: 4096}
	factories := map[string]func(string, string) (handle, error){
		"file": func(p, s string) (handle, error) {
			q, e := spool.Open(p, s, limits)
			if e != nil {
				return handle{}, e
			}
			return handle{q.Offer, q.Close, func() int { return q.State().Pending }, func(ctx context.Context, send func([]byte) error) error {
				q.Seal()
				_, e := q.Drain(ctx, send, time.Millisecond)
				return e
			}}, nil
		},
		"segment": func(p, s string) (handle, error) {
			q, e := segment.Open(p, s, limits)
			if e != nil {
				return handle{}, e
			}
			return handle{q.Offer, q.Close, func() int { return q.State().Pending }, func(ctx context.Context, send func([]byte) error) error {
				q.Seal()
				_, e := q.Drain(ctx, send, time.Millisecond)
				return e
			}}, nil
		},
	}
	for name, open := range factories {
		t.Run(name, func(t *testing.T) {
			old := Broker{Address: "tcp://broker.invalid:1883", Topic: "test/grid", ClientID: "test-publisher"}
			next := old
			next.Address = "ssl://broker.invalid:1883"
			if old.SpoolScope() == next.SpoolScope() {
				t.Fatal("scheme change did not change scope")
			}
			root := t.TempDir()
			oldDir := filepath.Join(root, "old")
			newDir := filepath.Join(root, "new")
			for _, p := range []string{oldDir, newDir} {
				if e := os.Mkdir(p, 0700); e != nil {
					t.Fatal(e)
				}
			}
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			start := func(p, s string) handle { t.Helper(); q, e := open(p, s); must(e); return q }
			reject := func(p, s string) {
				t.Helper()
				q, e := open(p, s)
				if e == nil {
					_ = q.close()
					t.Fatal("mismatched scope accepted")
				}
				if !errors.Is(e, spool.ErrCorrupt) {
					t.Fatalf("unexpected scope error: %v", e)
				}
			}
			replay := func(q handle, want []string) {
				t.Helper()
				ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
				defer cancel()
				var got []string
				must(q.drain(ctx, func(p []byte) error { got = append(got, string(p)); return nil }))
				if !reflect.DeepEqual(got, want) || q.pending() != 0 {
					t.Fatalf("replay=%q pending=%d", got, q.pending())
				}
				must(q.close())
			}
			a := start(oldDir, old.SpoolScope())
			must(a.offer([]byte("old-1")))
			must(a.offer([]byte("old-2")))
			must(a.close())
			reject(oldDir, next.SpoolScope())
			a = start(oldDir, old.SpoolScope())
			if a.pending() != 2 {
				t.Fatal("old records lost")
			}
			replay(a, []string{"old-1", "old-2"})
			reject(oldDir, next.SpoolScope()) // even a drained spool retains its identity
			b := start(newDir, next.SpoolScope())
			if b.pending() != 0 {
				t.Fatal("new scope not empty")
			}
			must(b.offer([]byte("new-1")))
			must(b.close())
			reject(newDir, old.SpoolScope())
			b = start(newDir, next.SpoolScope())
			replay(b, []string{"new-1"})
			a = start(oldDir, old.SpoolScope())
			if a.pending() != 0 {
				t.Fatal("old backlog unexpectedly changed")
			}
			must(a.close())
		})
	}
}
