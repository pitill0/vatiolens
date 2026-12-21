//go:build linux

// Package spool implements a single-owner, bounded, durable FIFO for edge
// telemetry. It does not own acquisition, MQTT connections or message IDs.
package spool

import (
	"bytes"
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

var (
	ErrFull    = errors.New("spool capacity or disk reserve reached")
	ErrCorrupt = errors.New("spool record or metadata invalid")
	ErrBusy    = errors.New("spool already owned")
	ErrClosed  = errors.New("spool closed")
)

const maxPayload = 64 * 1024
const overhead = sha256.Size

type Limits struct {
	MaxRecords   int
	MaxBytes     int64  // logical record bytes, including checksum; not allocated disk blocks
	ReserveBytes uint64 // minimum available filesystem bytes after estimated allocation
}
type State struct {
	Pending int
	Bytes   int64
}
type Delivery struct{ Acked, Retries int }
type record struct {
	name string
	size int64
}
type Spool struct {
	mu                       sync.Mutex
	dir                      *os.File
	lock                     *os.File
	limits                   Limits
	records                  []record
	used                     int64
	next                     uint64
	wake                     chan struct{}
	sealed, draining, closed bool
	fault                    error
}

// Open requires a dedicated existing directory owned by the effective user,
// mode 0700, on a local filesystem supporting flock, atomic rename and fsync.
// scope must identify destination and source (e.g. broker URL + topic + client).
// Never put credentials in scope; only its hash is stored.
func Open(path, scope string, limits Limits) (*Spool, error) {
	if scope == "" || limits.MaxRecords < 1 || limits.MaxRecords > 1000000 || limits.MaxBytes < overhead+1 || limits.ReserveBytes < 4096 {
		return nil, errors.New("invalid spool configuration")
	}
	if !filepath.IsAbs(path) {
		return nil, errors.New("spool directory must be absolute")
	}
	dirfd, e := syscall.Open(path, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return nil, e
	}
	d := os.NewFile(uintptr(dirfd), path)
	info, e := d.Stat()
	if e != nil {
		d.Close()
		return nil, e
	}
	lst, e := os.Lstat(path)
	if e != nil || !os.SameFile(info, lst) || !info.IsDir() || info.Mode().Perm() != 0700 || info.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		d.Close()
		return nil, errors.New("spool directory must be owned by the process and mode 0700 (not a symlink)")
	}
	// O_NOFOLLOW prevents a lock-file symlink from escaping the spool directory.
	fd, e := syscall.Open(filepath.Join(path, ".lock"), syscall.O_RDWR|syscall.O_CREAT|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if e != nil {
		d.Close()
		return nil, e
	}
	l := os.NewFile(uintptr(fd), "spool lock")
	li, e := l.Stat()
	if e != nil || !li.Mode().IsRegular() || li.Mode().Perm() != 0600 || li.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		l.Close()
		d.Close()
		return nil, ErrCorrupt
	}
	if e = syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		l.Close()
		d.Close()
		if errors.Is(e, syscall.EWOULDBLOCK) {
			return nil, ErrBusy
		}
		return nil, e
	}
	s := &Spool{dir: d, lock: l, limits: limits, next: 1, wake: make(chan struct{}, 1)}
	if e = s.recover(scope); e != nil {
		s.Close()
		return nil, e
	}
	return s, nil
}
func (s *Spool) path(name string) string { return filepath.Join(s.dir.Name(), name) }
func (s *Spool) read(name string, max int64) ([]byte, error) {
	fd, e := syscall.Open(s.path(name), syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	i, e := f.Stat()
	if e != nil {
		return nil, e
	}
	if !i.Mode().IsRegular() || i.Mode().Perm() != 0600 || i.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) || i.Size() < 1 || i.Size() > max {
		return nil, ErrCorrupt
	}
	b, e := io.ReadAll(io.LimitReader(f, max+1))
	if e != nil {
		return nil, e
	}
	if int64(len(b)) != i.Size() {
		return nil, ErrCorrupt
	}
	return b, nil
}
func decode(b []byte) ([]byte, error) {
	if len(b) <= overhead || len(b) > overhead+maxPayload {
		return nil, ErrCorrupt
	}
	p := b[overhead:]
	h := sha256.Sum256(p)
	if !bytes.Equal(b[:overhead], h[:]) {
		return nil, ErrCorrupt
	}
	return p, nil
}
func (s *Spool) recover(scope string) error {
	entries, e := os.ReadDir(s.dir.Name())
	if e != nil {
		return e
	}
	h := sha256.Sum256([]byte(scope))
	identity := []byte(fmt.Sprintf("vatiolens-spool-v1\n%x\n", h))
	found := false
	var temps []string
	for _, entry := range entries {
		n := entry.Name()
		switch {
		case n == ".lock":
		case n == "identity":
			b, e := s.read(n, 128)
			if e != nil {
				return e
			}
			if !bytes.Equal(b, identity) {
				return fmt.Errorf("%w: spool destination identity mismatch", ErrCorrupt)
			}
			found = true
		case strings.HasPrefix(n, ".pending-"):
			i, e := entry.Info()
			if e != nil {
				return e
			}
			if !i.Mode().IsRegular() || i.Mode().Perm() != 0600 || i.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
				return ErrCorrupt
			}
			temps = append(temps, n)
		case len(n) == 24 && strings.HasSuffix(n, ".msg"):
			seq, e := strconv.ParseUint(n[:20], 10, 64)
			if e != nil || seq == 0 || seq == ^uint64(0) || fmt.Sprintf("%020d.msg", seq) != n {
				return ErrCorrupt
			}
			b, e := s.read(n, overhead+maxPayload)
			if e != nil {
				return e
			}
			if _, e = decode(b); e != nil {
				return fmt.Errorf("%w: %s", e, n)
			}
			s.records = append(s.records, record{n, int64(len(b))})
			s.used += int64(len(b))
			s.next = seq + 1
		default:
			return fmt.Errorf("%w: unexpected spool entry", ErrCorrupt)
		}
	}
	if !found && len(s.records) > 0 {
		return fmt.Errorf("%w: missing identity", ErrCorrupt)
	}
	// Only unpublished temporary files can be removed. Committed records are never discarded.
	for _, n := range temps {
		if e = os.Remove(s.path(n)); e != nil {
			return e
		}
	}
	if !found {
		if e = s.writeAtomic("identity", identity); e != nil {
			return e
		}
	}
	return s.dir.Sync()
}
func (s *Spool) writeAtomic(name string, b []byte) error {
	f, e := os.CreateTemp(s.dir.Name(), ".pending-")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	defer f.Close()
	if _, e = f.Write(b); e != nil {
		return e
	}
	if e = f.Sync(); e != nil {
		return e
	}
	if e = f.Close(); e != nil {
		return e
	}
	if e = os.Rename(f.Name(), s.path(name)); e != nil {
		return e
	}
	return s.dir.Sync()
}
func (s *Spool) signal() {
	select {
	case s.wake <- struct{}{}:
	default:
	}
}
func (s *Spool) stateError() error {
	if s.closed {
		return ErrClosed
	}
	return s.fault
}
func (s *Spool) State() State { s.mu.Lock(); defer s.mu.Unlock(); return State{len(s.records), s.used} }

// Offer copies and durably commits the exact payload before returning success.
// Overflow rejects the newest message; previously committed messages remain.
// An I/O error poisons this handle; reopen and verify before further writes.
func (s *Spool) Offer(p []byte) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if e := s.stateError(); e != nil {
		return e
	}
	if s.sealed {
		return ErrClosed
	}
	if len(p) == 0 || len(p) > maxPayload {
		return errors.New("invalid spool payload size")
	}
	size := int64(len(p) + overhead)
	if len(s.records) >= s.limits.MaxRecords || size > s.limits.MaxBytes-s.used {
		return ErrFull
	}
	var fs syscall.Statfs_t
	if e := syscall.Fstatfs(int(s.dir.Fd()), &fs); e != nil {
		s.fault = e
		s.signal()
		return e
	}
	block := uint64(fs.Bsize)
	if block == 0 || fs.Bavail <= 0 {
		return ErrFull
	}
	avail := uint64(fs.Bavail)
	if avail > ^uint64(0)/block {
		return ErrFull
	}
	free := avail * block
	// Reserve at least the data allocation rounded up, plus a block for metadata.
	allocation := ((uint64(size)+block-1)/block + 1) * block
	if free < s.limits.ReserveBytes || free-s.limits.ReserveBytes < allocation {
		return ErrFull
	}
	if s.next == ^uint64(0) {
		return ErrFull
	}
	name := fmt.Sprintf("%020d.msg", s.next)
	h := sha256.Sum256(p)
	b := append(h[:], p...)
	if e := s.writeAtomic(name, b); e != nil {
		s.fault = e
		s.signal()
		return e
	}
	s.records = append(s.records, record{name, size})
	s.used += size
	s.next++
	s.signal()
	return nil
}

// Seal prevents new offers and wakes Drain, which exits when empty.
func (s *Spool) Seal() { s.mu.Lock(); defer s.mu.Unlock(); s.sealed = true; s.signal() }

// Drain is the sole FIFO consumer. send must return nil only after PUBACK.
// The mutex is never held across network operations. Uncertain sends are retried
// unchanged. A crash after PUBACK but before durable deletion may replay a message.
func (s *Spool) Drain(ctx context.Context, send func([]byte) error, retry time.Duration) (Delivery, error) {
	var stats Delivery
	if send == nil || retry <= 0 {
		return stats, errors.New("invalid spool drain configuration")
	}
	s.mu.Lock()
	if e := s.stateError(); e != nil {
		s.mu.Unlock()
		return stats, e
	}
	if s.draining {
		s.mu.Unlock()
		return stats, ErrBusy
	}
	s.draining = true
	s.mu.Unlock()
	defer func() { s.mu.Lock(); s.draining = false; s.mu.Unlock() }()
	for {
		if ctx.Err() != nil {
			return stats, ctx.Err()
		}
		s.mu.Lock()
		if e := s.stateError(); e != nil {
			s.mu.Unlock()
			return stats, e
		}
		if len(s.records) == 0 {
			sealed := s.sealed
			s.mu.Unlock()
			if sealed {
				return stats, nil
			}
			select {
			case <-ctx.Done():
				return stats, ctx.Err()
			case <-s.wake:
				continue
			}
		}
		r := s.records[0]
		b, e := s.read(r.name, overhead+maxPayload)
		var p []byte
		if e == nil {
			p, e = decode(b)
		}
		if e == nil && int64(len(b)) != r.size {
			e = ErrCorrupt
		}
		if e != nil {
			s.fault = e
			s.mu.Unlock()
			return stats, e
		}
		s.mu.Unlock()
		if ctx.Err() != nil {
			return stats, ctx.Err()
		}
		if e = send(p); e != nil {
			stats.Retries++
			t := time.NewTimer(retry)
			select {
			case <-ctx.Done():
				t.Stop()
				return stats, ctx.Err()
			case <-t.C:
				continue
			}
		}
		s.mu.Lock()
		e = os.Remove(s.path(r.name))
		if e == nil {
			e = s.dir.Sync()
		}
		if e != nil {
			s.fault = e
			s.mu.Unlock()
			return stats, e
		}
		s.records = s.records[1:]
		s.used -= r.size
		s.mu.Unlock()
		stats.Acked++
	}
}

// Close must follow Drain's return. Pending records remain on disk.
func (s *Spool) Close() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return nil
	}
	if s.draining {
		return ErrBusy
	}
	s.closed = true
	return errors.Join(s.lock.Close(), s.dir.Close())
}
