package solarman

import (
	"context"
	"fmt"
	"io"
	"net"
	"time"
)

// ReadCycle opens one connection and performs exactly the three observed reads.
// A failed or partial cycle returns no measurements. No automatic retries or
// control-frame replies are attempted until their live semantics are validated.
func ReadCycle(ctx context.Context, address string, serial uint32, slave byte, timeout time.Duration) (map[string]float64, error) {
	if timeout <= 0 {
		return nil, fmt.Errorf("invalid timeout")
	}
	ranges := [][2]uint16{{3, 110}, {150, 100}, {250, 30}}
	for i, p := range ranges {
		if _, err := (Request{serial, byte(i + 1), slave, p[0], p[1]}).Encode(); err != nil {
			return nil, err
		}
	}
	d := net.Dialer{Timeout: timeout}
	conn, err := d.DialContext(ctx, "tcp", address)
	if err != nil {
		return nil, err
	}
	defer conn.Close()
	return readCycle(ctx, conn, serial, slave, timeout)
}

func readCycle(ctx context.Context, conn net.Conn, serial uint32, slave byte, timeout time.Duration) (map[string]float64, error) {
	stop := context.AfterFunc(ctx, func() { _ = conn.Close() })
	defer stop()
	reg := make(map[uint16]uint16, 240)
	for i, p := range [][2]uint16{{3, 110}, {150, 100}, {250, 30}} {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		deadline := time.Now().Add(timeout)
		if end, ok := ctx.Deadline(); ok && end.Before(deadline) {
			deadline = end
		}
		if err := conn.SetDeadline(deadline); err != nil {
			return nil, err
		}
		req := Request{serial, byte(i + 1), slave, p[0], p[1]}
		b, err := req.Encode()
		if err != nil {
			return nil, err
		}
		n, err := conn.Write(b)
		if err != nil {
			return nil, fmt.Errorf("block %d write: %w", i+1, err)
		}
		if n != len(b) {
			return nil, io.ErrShortWrite
		}
		frame, err := ReadFrame(conn)
		if err != nil {
			return nil, fmt.Errorf("block %d frame: %w", i+1, err)
		}
		vals, err := req.DecodeResponse(frame)
		if err != nil {
			return nil, fmt.Errorf("block %d response: %w", i+1, err)
		}
		for j, v := range vals {
			reg[p[0]+uint16(j)] = v
		}
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	return DecodeEnergy(reg)
}
