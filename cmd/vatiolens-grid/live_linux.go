//go:build linux

package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"syscall"
	"time"
	"unsafe"
	"vatiolens/internal/modbus"
)

func ioctl(fd int, req uintptr, arg uintptr) error {
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), req, arg)
	if errno != 0 {
		return errno
	}
	return nil
}

func openSerial(path string) (int, error) {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOCTTY|syscall.O_NONBLOCK|syscall.O_CLOEXEC, 0)
	if err != nil {
		return -1, err
	}
	fail := func(e error) (int, error) { syscall.Close(fd); return -1, e }
	if err = ioctl(fd, syscall.TIOCEXCL, 0); err != nil {
		return fail(err)
	}
	var cfg syscall.Termios
	if err = ioctl(fd, syscall.TCGETS, uintptr(unsafe.Pointer(&cfg))); err != nil {
		return fail(err)
	}
	cfg.Iflag = 0
	cfg.Oflag = 0
	cfg.Lflag = 0
	cfg.Cflag = syscall.B9600 | syscall.CS8 | syscall.CREAD | syscall.CLOCAL
	cfg.Ispeed = syscall.B9600
	cfg.Ospeed = syscall.B9600
	cfg.Cc[syscall.VMIN] = 1
	cfg.Cc[syscall.VTIME] = 0
	if err = ioctl(fd, syscall.TCSETS, uintptr(unsafe.Pointer(&cfg))); err != nil {
		return fail(err)
	}
	// Linux TCGETS/TCSETS do not expose independent baud fields on all architectures.
	return fd, nil
}

func wait(ctx context.Context, d time.Duration) bool {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-t.C:
		return true
	}
}

var errOutput = errors.New("output failure")

type liveSample struct {
	modbus.Sample
	Timestamp time.Time `json:"timestamp_utc"`
	Session   int       `json:"session"`
	Sign      string    `json:"sign_convention"`
}

func receive(ctx context.Context, fd int, session int, start time.Time, emit func(liveSample) error) (modbus.Stats, int, int64, error) {
	var d modbus.Decoder
	var bytes int64
	buf := make([]byte, 4096)
	last := time.Now()
	for ctx.Err() == nil {
		n, err := syscall.Read(fd, buf)
		if n > 0 {
			now := time.Now()
			last = now
			bytes += int64(n)
			for _, s := range d.Feed(buf[:n], now.Sub(start).Seconds()) {
				if e := emit(liveSample{s, now.UTC(), session, "unverified"}); e != nil {
					return d.Stats, d.Pending(), bytes, fmt.Errorf("%w: %v", errOutput, e)
				}
			}
		}
		if err != nil && !errors.Is(err, syscall.EAGAIN) && !errors.Is(err, syscall.EINTR) {
			return d.Stats, d.Pending(), bytes, err
		}
		if n == 0 && err == nil {
			return d.Stats, d.Pending(), bytes, io.EOF
		}
		if time.Since(last) > 10*time.Second {
			return d.Stats, d.Pending(), bytes, errors.New("serial idle timeout")
		}
		if n <= 0 && !wait(ctx, 10*time.Millisecond) {
			break
		}
	}
	return d.Stats, d.Pending(), bytes, nil
}

func live(args []string) error {
	flags := flag.NewFlagSet("live", flag.ContinueOnError)
	dev := flags.String("device", "", "serial device")
	duration := flags.Duration("duration", 0, "capture duration; zero means until signal")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if *dev == "" || *duration < 0 || flags.NArg() != 0 {
		return errors.New("usage: vatiolens-grid live -device PATH [-duration 60s]")
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if *duration > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, *duration)
		defer cancel()
	}
	enc := json.NewEncoder(os.Stdout)
	return acquire(ctx, *dev, func(s liveSample) error { return enc.Encode(s) })
}

func acquire(ctx context.Context, dev string, emit func(liveSample) error) error {
	start := time.Now()
	session := 0
	var total, discarded, invalid, bytes int64
	defer func() {
		fmt.Fprintf(os.Stderr, "LIVE_SUMMARY sessions=%d transactions=%d discarded=%d invalid_candidates=%d bytes=%d elapsed_s=%.3f\n", session, total, discarded, invalid, bytes, time.Since(start).Seconds())
	}()
	for ctx.Err() == nil {
		fd, err := openSerial(dev)
		if err != nil {
			fmt.Fprintf(os.Stderr, "OPEN_ERROR %v\n", err)
			if !wait(ctx, time.Second) {
				break
			}
			continue
		}
		session++
		fmt.Fprintf(os.Stderr, "CONNECTED session=%d mode=read-only serial=9600-8N1\n", session)
		stats, pending, b, e := receive(ctx, fd, session, start, emit)
		syscall.Close(fd)
		total += stats.Transactions
		discarded += stats.Discarded
		invalid += stats.InvalidCandidates
		bytes += b
		fmt.Fprintf(os.Stderr, "SESSION_END session=%d transactions=%d discarded=%d invalid_candidates=%d pending=%d bytes=%d error=%v\n", session, stats.Transactions, stats.Discarded, stats.InvalidCandidates, pending, b, e)
		if errors.Is(e, errOutput) {
			return e
		}
		if !wait(ctx, time.Second) {
			break
		}
	}
	if total == 0 {
		return errors.New("no valid transactions received")
	}
	return nil
}
