// Package solarman implements the observed V5 read-only wire profile.
package solarman

import (
	"encoding/binary"
	"fmt"
	"io"
)

const maxPayload = 512

func crc(b []byte) uint16 {
	c := uint16(0xffff)
	for _, v := range b {
		c ^= uint16(v)
		for i := 0; i < 8; i++ {
			if c&1 != 0 {
				c = c>>1 ^ 0xa001
			} else {
				c >>= 1
			}
		}
	}
	return c
}
func checksum(b []byte) byte {
	var s byte
	for _, v := range b {
		s += v
	}
	return s
}

type Request struct {
	Serial          uint32
	Sequence, Slave byte
	Start, Count    uint16
}

func (r Request) Encode() ([]byte, error) {
	if r.Serial == 0 || r.Slave == 0 || r.Slave > 247 || r.Count == 0 || r.Count > 125 || uint32(r.Start)+uint32(r.Count) > 65536 {
		return nil, fmt.Errorf("invalid read request")
	}
	b := make([]byte, 36)
	b[0] = 0xa5
	binary.LittleEndian.PutUint16(b[1:], 23)
	b[3] = 0x10
	b[4] = 0x45
	b[5] = r.Sequence
	binary.LittleEndian.PutUint32(b[7:], r.Serial)
	b[11] = 2
	b[26] = r.Slave
	b[27] = 3
	binary.BigEndian.PutUint16(b[28:], r.Start)
	binary.BigEndian.PutUint16(b[30:], r.Count)
	binary.LittleEndian.PutUint16(b[32:], crc(b[26:32]))
	b[34] = checksum(b[1:34])
	b[35] = 0x15
	return b, nil
}

// ReadFrame reads one bounded frame from a stream. Zero padding is accepted only
// before a frame, with a bounded allowance. Unknown bytes fail closed.
func ReadFrame(r io.Reader) ([]byte, error) {
	h := make([]byte, 11)
	for i := 0; ; i++ {
		if _, e := io.ReadFull(r, h[:1]); e != nil {
			return nil, e
		}
		if h[0] == 0xa5 {
			break
		}
		if h[0] != 0 || i >= 63 {
			return nil, fmt.Errorf("unexpected stream prefix")
		}
	}
	if _, e := io.ReadFull(r, h[1:]); e != nil {
		return nil, e
	}
	n := int(binary.LittleEndian.Uint16(h[1:]))
	if n > maxPayload {
		return nil, fmt.Errorf("oversized frame")
	}
	b := append(h, make([]byte, n+2)...)
	if _, e := io.ReadFull(r, b[11:]); e != nil {
		return nil, e
	}
	if e := validate(b); e != nil {
		return nil, e
	}
	return b, nil
}
func validate(b []byte) error {
	if len(b) < 13 || b[0] != 0xa5 || int(binary.LittleEndian.Uint16(b[1:]))+13 != len(b) || len(b) > maxPayload+13 || b[len(b)-1] != 0x15 || checksum(b[1:len(b)-2]) != b[len(b)-2] {
		return fmt.Errorf("invalid V5 envelope")
	}
	return nil
}

// DecodeResponse accepts only the observed 0x1510 response profile. Control
// frames and Modbus exceptions are rejected, not mistaken for measurements.
func (r Request) DecodeResponse(b []byte) ([]uint16, error) {
	if _, e := r.Encode(); e != nil {
		return nil, e
	}
	if e := validate(b); e != nil {
		return nil, e
	}
	if len(b) < 32 || b[3] != 0x10 || b[4] != 0x15 || b[5] != r.Sequence || binary.LittleEndian.Uint32(b[7:]) != r.Serial || b[11] != 2 {
		return nil, fmt.Errorf("unexpected response identity/type")
	}
	m := b[25 : len(b)-2]
	if len(m) < 5 || m[0] != r.Slave || m[1] != 3 || int(m[2]) != int(r.Count)*2 || len(m) != int(r.Count)*2+5 || crc(m[:len(m)-2]) != binary.LittleEndian.Uint16(m[len(m)-2:]) {
		return nil, fmt.Errorf("invalid Modbus response")
	}
	out := make([]uint16, r.Count)
	for i := range out {
		out[i] = binary.BigEndian.Uint16(m[3+i*2:])
	}
	return out, nil
}
