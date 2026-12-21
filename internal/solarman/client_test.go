package solarman

import (
	"bytes"
	"context"
	"encoding/binary"
	"io"
	"net"
	"testing"
	"time"
)

func TestTCPClient(t *testing.T) {
	for _, mode := range []string{"complete", "bad-sequence", "partial", "timeout", "control", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			l, e := net.Listen("tcp", "127.0.0.1:0")
			if e != nil {
				t.Fatal(e)
			}
			defer l.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			defer cancel()
			done := make(chan error, 1)
			go func() {
				c, e := l.Accept()
				if e != nil {
					done <- e
					return
				}
				defer c.Close()
				_ = c.SetDeadline(time.Now().Add(2 * time.Second))
				for i, p := range [][2]uint16{{3, 110}, {150, 100}, {250, 30}} {
					r := Request{123, byte(i + 1), 1, p[0], p[1]}
					expected, _ := r.Encode()
					got := make([]byte, len(expected))
					if _, e = io.ReadFull(c, got); e != nil {
						done <- e
						return
					}
					if !bytes.Equal(got, expected) {
						done <- io.ErrUnexpectedEOF
						return
					}
					b := response(r)
					if i == 1 {
						switch mode {
						case "bad-sequence":
							b[5]++
						case "control":
							b[4] = 0x47
						case "partial":
							_, e = c.Write(b[:20])
							done <- e
							return
						case "timeout":
							time.Sleep(350 * time.Millisecond)
							done <- nil
							return
						case "cancel":
							cancel()
							done <- nil
							return
						}
					}
					if i == 1 {
						binary.BigEndian.PutUint16(b[28+2*(184-150):], 54)
						binary.BigEndian.PutUint16(b[28+2*(190-150):], 977)
					}
					binary.LittleEndian.PutUint16(b[len(b)-4:], crc(b[25:len(b)-4]))
					b[len(b)-2] = checksum(b[1 : len(b)-2])
					for _, part := range [][]byte{{0, 0, 0, 0, 0, 0}, b[:7], b[7:]} {
						if _, e = c.Write(part); e != nil {
							done <- e
							return
						}
					}
					if i == 1 && (mode == "bad-sequence" || mode == "control") {
						done <- nil
						return
					}
				}
				done <- nil
			}()
			values, e := ReadCycle(ctx, l.Addr().String(), 123, 1, 200*time.Millisecond)
			if mode == "complete" {
				if e != nil || len(values) != 18 || values["battery_soc_pct"] != 54 || values["battery_w"] != 977 {
					t.Fatal(values, e)
				}
			} else if e == nil || values != nil {
				t.Fatalf("partial success: %v %v", values, e)
			}
			if e := <-done; e != nil {
				t.Fatal(e)
			}
		})
	}
}
