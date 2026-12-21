//go:build linux

// Package segment is an opt-in candidate storage primitive, not wired to live
// publishers. Each append is individually synced; only whole acknowledged
// segments are reclaimed. A crash may replay an acknowledged prefix.
package segment

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"vatiolens/internal/publisher/spool"
)

const (
	RecordsPerSegment = 32
	maxPayload        = 64 * 1024
	headerSize        = 12
	overhead          = headerSize + sha256.Size
	maxSegmentBytes   = RecordsPerSegment * (maxPayload + overhead)
)

var (
	magic      = []byte("VLS1")
	tailName   = regexp.MustCompile(`^recovery-[0-9]{20}-[0-9]{1,8}-[0-9a-f]{64}\.tail$`)
	ErrFull    = spool.ErrFull
	ErrBusy    = spool.ErrBusy
	ErrCorrupt = spool.ErrCorrupt
	ErrClosed  = spool.ErrClosed
)

type Limits = spool.Limits

// Bytes counts pending logical frame bytes. Retained includes acknowledged
// prefixes which cannot yet be reclaimed; limits apply to retained data.
type State struct {
	Pending            int
	Bytes              int64
	Retained           int
	RetainedBytes      int64
	Segments           int
	RecoveredTailBytes int64
}
type Delivery struct{ Acked, Retries int }
type frameRef struct {
	off  int64
	size int
}
type batch struct {
	seq   uint64
	name  string
	refs  []frameRef
	acked int
	size  int64
}
type Queue struct {
	mu                       sync.Mutex
	dir, lock                *os.File
	limits                   Limits
	batches                  []*batch
	active                   *batch
	next                     uint64
	state                    State
	wake                     chan struct{}
	sealed, draining, closed bool
	fault                    error
}

func Open(path, scope string, limits Limits) (*Queue, error) {
	if !filepath.IsAbs(path) || scope == "" || limits.MaxRecords < 1 || limits.MaxRecords > 1000000 || limits.MaxBytes < overhead+1 || limits.ReserveBytes < 4096 {
		return nil, errors.New("invalid segment spool configuration")
	}
	fd, e := syscall.Open(path, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return nil, e
	}
	d := os.NewFile(uintptr(fd), path)
	i, e := d.Stat()
	if e != nil || !i.IsDir() || i.Mode().Perm() != 0700 || i.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		d.Close()
		return nil, ErrCorrupt
	}
	q := &Queue{dir: d, limits: limits, next: 1, wake: make(chan struct{}, 1)}
	l, e := q.openFile(".lock", syscall.O_RDWR|syscall.O_CREAT)
	if e != nil {
		d.Close()
		return nil, e
	}
	q.lock = l
	if e = syscall.Flock(int(l.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		l.Close()
		d.Close()
		if errors.Is(e, syscall.EWOULDBLOCK) {
			return nil, ErrBusy
		}
		return nil, e
	}
	if e = q.recover(scope); e != nil {
		l.Close()
		d.Close()
		return nil, e
	}
	return q, nil
}
func (q *Queue) openFile(name string, flags int) (*os.File, error) {
	fd, e := syscall.Openat(int(q.dir.Fd()), name, flags|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0600)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	i, e := f.Stat()
	if e != nil {
		f.Close()
		return nil, e
	}
	st := i.Sys().(*syscall.Stat_t)
	if !i.Mode().IsRegular() || i.Mode().Perm() != 0600 || st.Uid != uint32(os.Geteuid()) || st.Nlink != 1 {
		f.Close()
		return nil, ErrCorrupt
	}
	return f, nil
}
func (q *Queue) read(name string, max int64) ([]byte, error) {
	f, e := q.openFile(name, syscall.O_RDONLY)
	if e != nil {
		return nil, e
	}
	defer f.Close()
	i, e := f.Stat()
	if e != nil {
		return nil, e
	}
	if i.Size() > max {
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

// Atomic metadata/evidence file, never used for individual data appends.
func (q *Queue) atomic(name string, b []byte) error {
	var nonce [16]byte
	if _, e := rand.Read(nonce[:]); e != nil {
		return e
	}
	tmp := fmt.Sprintf(".segment-tmp-%x", nonce)
	f, e := q.openFile(tmp, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL)
	if e != nil {
		return e
	}
	defer syscall.Unlinkat(int(q.dir.Fd()), tmp)
	defer f.Close()
	if n, e := f.Write(b); e != nil {
		return e
	} else if n != len(b) {
		return io.ErrShortWrite
	}
	if e = f.Sync(); e != nil {
		return e
	}
	if e = f.Close(); e != nil {
		return e
	}
	if e = syscall.Renameat(int(q.dir.Fd()), tmp, int(q.dir.Fd()), name); e != nil {
		return e
	}
	return q.dir.Sync()
}
func encode(p []byte) []byte {
	b := make([]byte, overhead+len(p))
	copy(b, magic)
	binary.BigEndian.PutUint32(b[4:8], uint32(len(p)))
	binary.BigEndian.PutUint32(b[8:12], ^uint32(len(p)))
	copy(b[headerSize:], p)
	h := sha256.Sum256(b[:headerSize+len(p)])
	copy(b[headerSize+len(p):], h[:])
	return b
}

// Scan one complete frame, or an incomplete append suffix. A malformed complete
// header/checksum is never classified as a torn suffix.
func parse(b []byte) (int, []byte, bool, error) {
	if len(b) < headerSize {
		n := len(b)
		if n > len(magic) {
			n = len(magic)
		}
		if !bytes.Equal(b[:n], magic[:n]) {
			return 0, nil, false, ErrCorrupt
		}
		if len(b) >= 8 {
			size := binary.BigEndian.Uint32(b[4:8])
			if size == 0 || size > maxPayload {
				return 0, nil, false, ErrCorrupt
			}
			var inv [4]byte
			binary.BigEndian.PutUint32(inv[:], ^size)
			if !bytes.Equal(b[8:], inv[:len(b)-8]) {
				return 0, nil, false, ErrCorrupt
			}
		}
		return 0, nil, true, nil
	}
	size := binary.BigEndian.Uint32(b[4:8])
	if !bytes.Equal(b[:4], magic) || size == 0 || size > maxPayload || binary.BigEndian.Uint32(b[8:12]) != ^size {
		return 0, nil, false, ErrCorrupt
	}
	total := int(size) + overhead
	if len(b) < total {
		return 0, nil, true, nil
	}
	end := headerSize + int(size)
	h := sha256.Sum256(b[:end])
	if !bytes.Equal(b[end:total], h[:]) {
		return 0, nil, false, ErrCorrupt
	}
	return total, b[headerSize:end], false, nil
}
func name(seq uint64, open bool) string {
	ext := ".seg"
	if open {
		ext = ".open"
	}
	return fmt.Sprintf("%020d%s", seq, ext)
}
func (q *Queue) recover(scope string) error {
	entries, e := q.dir.ReadDir(-1)
	if e != nil {
		return e
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Name() < entries[j].Name() })
	h := sha256.Sum256([]byte(scope))
	identity := []byte(fmt.Sprintf("vatiolens-segment-v1\n%x\n", h))
	found := false
	var temps []string
	var open *batch
	var suffix []byte
	var evidenceNext uint64
	for _, entry := range entries {
		n := entry.Name()
		switch {
		case n == ".lock":
		case n == "identity":
			b, e := q.read(n, 128)
			if e != nil {
				return e
			}
			if !bytes.Equal(b, identity) {
				return ErrCorrupt
			}
			found = true
		case strings.HasPrefix(n, ".segment-tmp-"):
			f, e := q.openFile(n, syscall.O_RDONLY)
			if e != nil {
				return e
			}
			f.Close()
			temps = append(temps, n)
		case tailName.MatchString(n):
			seq, e := strconv.ParseUint(n[9:29], 10, 64)
			if e != nil || seq == 0 || seq == ^uint64(0) {
				return ErrCorrupt
			}
			if seq >= evidenceNext {
				evidenceNext = seq + 1
			}
			b, e := q.read(n, overhead+maxPayload)
			if e != nil {
				return e
			}
			digest := fmt.Sprintf("%x", sha256.Sum256(b))
			if len(b) == 0 || !strings.HasSuffix(n, "-"+digest+".tail") {
				return ErrCorrupt
			}
		case strings.HasSuffix(n, ".seg") || strings.HasSuffix(n, ".open"):
			if len(n) < 20 {
				return ErrCorrupt
			}
			seq, e := strconv.ParseUint(n[:20], 10, 64)
			isOpen := strings.HasSuffix(n, ".open")
			if e != nil || seq == 0 || seq == ^uint64(0) || n != name(seq, isOpen) || seq < q.next || (len(q.batches) > 0 && seq != q.next) || open != nil {
				return ErrCorrupt
			}
			b, e := q.read(n, maxSegmentBytes)
			if e != nil {
				return e
			}
			s := &batch{seq: seq, name: n}
			for off := 0; off < len(b); {
				if len(s.refs) >= RecordsPerSegment {
					return ErrCorrupt
				}
				length, _, partial, e := parse(b[off:])
				if e != nil {
					return e
				}
				if partial {
					if !isOpen {
						return ErrCorrupt
					}
					suffix = append([]byte(nil), b[off:]...)
					break
				}
				s.refs = append(s.refs, frameRef{int64(off), length})
				off += length
				s.size = int64(off)
			}
			if !isOpen && len(s.refs) == 0 {
				return ErrCorrupt
			}
			if isOpen {
				open = s
			}
			q.batches = append(q.batches, s)
			q.next = seq + 1
			q.state.Retained += len(s.refs)
			q.state.RetainedBytes += s.size
			if q.state.Retained > 1000000 {
				return ErrCorrupt
			}
		default:
			return ErrCorrupt
		}
	}
	if !found && (len(q.batches) > 0 || evidenceNext > 0) {
		return ErrCorrupt
	}
	if len(q.batches) == 0 && evidenceNext > q.next {
		q.next = evidenceNext
	}
	// No mutations until every complete frame and metadata entry has been checked.
	for _, n := range temps {
		if e = syscall.Unlinkat(int(q.dir.Fd()), n); e != nil {
			return e
		}
	}
	if !found {
		if e = q.atomic("identity", identity); e != nil {
			return e
		}
	}
	if open != nil {
		if len(suffix) > 0 {
			n := fmt.Sprintf("recovery-%020d-%d-%x.tail", open.seq, open.size, sha256.Sum256(suffix))
			prior, e := q.read(n, overhead+maxPayload)
			if errors.Is(e, os.ErrNotExist) {
				e = q.atomic(n, suffix)
			} else if e == nil && !bytes.Equal(prior, suffix) {
				e = ErrCorrupt
			}
			if e != nil {
				return e
			}
			// Also sync pre-existing evidence before truncating, including an
			// interrupted previous recovery between publication and directory sync.
			evidence, e := q.openFile(n, syscall.O_RDONLY)
			if e != nil {
				return e
			}
			if e = errors.Join(evidence.Sync(), evidence.Close()); e != nil {
				return e
			}
			if e = q.dir.Sync(); e != nil {
				return e
			}
			f, e := q.openFile(open.name, syscall.O_RDWR)
			if e != nil {
				return e
			}
			e = f.Truncate(open.size)
			if e == nil {
				e = f.Sync()
			}
			e = errors.Join(e, f.Close())
			if e != nil {
				return e
			}
			q.state.RecoveredTailBytes = int64(len(suffix))
		}
		if len(open.refs) == 0 {
			if e = syscall.Unlinkat(int(q.dir.Fd()), open.name); e != nil {
				return e
			}
			q.batches = q.batches[:len(q.batches)-1]
			if len(q.batches) > 0 {
				q.next = open.seq
			}
		} else if e = q.closeBatch(open); e != nil {
			return e
		}
	}
	q.state.Pending = q.state.Retained
	q.state.Bytes = q.state.RetainedBytes
	q.state.Segments = len(q.batches)
	return q.dir.Sync()
}
func (q *Queue) closeBatch(s *batch) error {
	n := name(s.seq, false)
	if e := syscall.Renameat(int(q.dir.Fd()), s.name, int(q.dir.Fd()), n); e != nil {
		return e
	}
	s.name = n
	return q.dir.Sync()
}
func (q *Queue) signal() {
	select {
	case q.wake <- struct{}{}:
	default:
	}
}
func (q *Queue) poison(e error) error { q.fault = e; q.signal(); return e }
func (q *Queue) stateError() error {
	if q.closed {
		return ErrClosed
	}
	return q.fault
}
func (q *Queue) State() State { q.mu.Lock(); defer q.mu.Unlock(); return q.state }
func (q *Queue) reclaim() error {
	for len(q.batches) > 0 {
		b := q.batches[0]
		if b == q.active || b.acked != len(b.refs) {
			break
		}
		if e := syscall.Unlinkat(int(q.dir.Fd()), b.name); e != nil {
			return q.poison(e)
		}
		if e := q.dir.Sync(); e != nil {
			return q.poison(e)
		}
		q.batches[0] = nil
		q.batches = q.batches[1:]
		q.state.Retained -= len(b.refs)
		q.state.RetainedBytes -= b.size
		q.state.Segments--
	}
	return nil
}
func (q *Queue) rotate() error {
	if q.active != nil {
		if e := q.closeBatch(q.active); e != nil {
			return q.poison(e)
		}
		q.active = nil
	}
	return q.reclaim()
}
func (q *Queue) Offer(p []byte) error {
	q.mu.Lock()
	defer q.mu.Unlock()
	if e := q.stateError(); e != nil {
		return e
	}
	if q.sealed {
		return ErrClosed
	}
	if len(p) == 0 || len(p) > maxPayload {
		return errors.New("invalid segment payload size")
	}
	size := int64(len(p) + overhead)
	if size > q.limits.MaxBytes {
		return ErrFull
	}
	full := func() bool {
		return q.state.Retained >= q.limits.MaxRecords || size > q.limits.MaxBytes-q.state.RetainedBytes
	}
	if full() {
		if e := q.rotate(); e != nil {
			return e
		}
		q.signal()
		if full() {
			return ErrFull
		}
	}
	var fs syscall.Statfs_t
	if e := syscall.Fstatfs(int(q.dir.Fd()), &fs); e != nil {
		return q.poison(e)
	}
	block := uint64(fs.Bsize)
	avail := uint64(fs.Bavail)
	if block == 0 || avail > ^uint64(0)/block {
		return ErrFull
	}
	free := avail * block
	allocation := ((uint64(size)+block-1)/block + 2) * block
	if free < q.limits.ReserveBytes || free-q.limits.ReserveBytes < allocation {
		return ErrFull
	}
	if q.active == nil {
		if q.next == ^uint64(0) {
			return ErrFull
		}
		b := &batch{seq: q.next, name: name(q.next, true)}
		f, e := q.openFile(b.name, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL)
		if e != nil {
			return q.poison(e)
		}
		e = f.Close()
		if e == nil {
			e = q.dir.Sync()
		}
		if e != nil {
			return q.poison(e)
		}
		q.next++
		q.active = b
		q.batches = append(q.batches, b)
		q.state.Segments++
	}
	b := q.active
	f, e := q.openFile(b.name, syscall.O_WRONLY|syscall.O_APPEND)
	if e != nil {
		return q.poison(e)
	}
	i, e := f.Stat()
	if e == nil && i.Size() != b.size {
		e = ErrCorrupt
	}
	if e == nil {
		data := encode(p)
		var n int
		n, e = f.Write(data)
		if e == nil && n != len(data) {
			e = io.ErrShortWrite
		}
	}
	if e == nil {
		e = f.Sync()
	}
	e = errors.Join(e, f.Close())
	if e != nil {
		return q.poison(e)
	}
	b.refs = append(b.refs, frameRef{b.size, int(size)})
	b.size += size
	q.state.Pending++
	q.state.Bytes += size
	q.state.Retained++
	q.state.RetainedBytes += size
	if len(b.refs) == RecordsPerSegment {
		if e = q.rotate(); e != nil {
			return e
		}
	}
	q.signal()
	return nil
}
func (q *Queue) Seal() {
	q.mu.Lock()
	defer q.mu.Unlock()
	q.sealed = true
	if q.stateError() == nil {
		_ = q.rotate()
	}
	q.signal()
}

// Drain calls send outside the lock. Acked counts callbacks returning nil, not
// durable deletions; a whole segment can replay until reclamation is synced.
func (q *Queue) Drain(ctx context.Context, send func([]byte) error, retry time.Duration) (Delivery, error) {
	var stats Delivery
	if send == nil || retry <= 0 {
		return stats, errors.New("invalid drain configuration")
	}
	q.mu.Lock()
	if e := q.stateError(); e != nil {
		q.mu.Unlock()
		return stats, e
	}
	if q.draining {
		q.mu.Unlock()
		return stats, ErrBusy
	}
	q.draining = true
	q.mu.Unlock()
	defer func() { q.mu.Lock(); q.draining = false; q.mu.Unlock() }()
	for {
		if e := ctx.Err(); e != nil {
			return stats, e
		}
		q.mu.Lock()
		if e := q.stateError(); e != nil {
			q.mu.Unlock()
			return stats, e
		}
		if e := q.reclaim(); e != nil {
			q.mu.Unlock()
			return stats, e
		}
		if q.state.Pending == 0 {
			sealed := q.sealed
			q.mu.Unlock()
			if sealed {
				return stats, nil
			}
			select {
			case <-ctx.Done():
				return stats, ctx.Err()
			case <-q.wake:
				continue
			}
		}
		b := q.batches[0]
		r := b.refs[b.acked]
		f, e := q.openFile(b.name, syscall.O_RDONLY)
		var data []byte
		if e == nil {
			data = make([]byte, r.size)
			_, e = f.ReadAt(data, r.off)
			e = errors.Join(e, f.Close())
		}
		var p []byte
		if e == nil {
			n, payload, partial, pe := parse(data)
			if pe != nil || partial || n != r.size {
				e = ErrCorrupt
			} else {
				p = payload
			}
		}
		if e != nil {
			q.poison(e)
			q.mu.Unlock()
			return stats, e
		}
		q.mu.Unlock()
		if e = ctx.Err(); e != nil {
			return stats, e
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
		stats.Acked++
		q.mu.Lock()
		if e = q.stateError(); e != nil {
			q.mu.Unlock()
			return stats, e
		}
		b.acked++
		q.state.Pending--
		q.state.Bytes -= int64(r.size)
		e = q.reclaim()
		q.mu.Unlock()
		if e != nil {
			return stats, e
		}
	}
}
func (q *Queue) Close() error {
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.closed {
		return nil
	}
	if q.draining {
		return ErrBusy
	}
	var e error
	if q.fault == nil {
		e = q.rotate()
	}
	q.closed = true
	return errors.Join(e, q.lock.Close(), q.dir.Close())
}
