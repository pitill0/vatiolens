// Package simulator generates synthetic frames for offline experiments only.
package simulator

import "encoding/binary"

func Response(serial uint32, seq byte, count uint16) []byte {
	b := make([]byte, 32+2*int(count))
	b[0] = 0xa5
	binary.LittleEndian.PutUint16(b[1:], uint16(len(b)-13))
	b[3] = 0x10
	b[4] = 0x15
	b[5] = seq
	b[6] = 99
	binary.LittleEndian.PutUint32(b[7:], serial)
	b[11] = 2
	b[25] = 1
	b[26] = 3
	b[27] = byte(2 * count)
	c := uint16(0xffff)
	for _, v := range b[25 : len(b)-4] {
		c ^= uint16(v)
		for i := 0; i < 8; i++ {
			if c&1 != 0 {
				c = c>>1 ^ 0xa001
			} else {
				c >>= 1
			}
		}
	}
	binary.LittleEndian.PutUint16(b[len(b)-4:], c)
	return finish(b)
}
func Control(serial uint32) []byte {
	b := make([]byte, 14)
	b[0] = 0xa5
	b[1] = 1
	b[3] = 0x10
	b[4] = 0x47
	binary.LittleEndian.PutUint32(b[7:], serial)
	return finish(b)
}
func finish(b []byte) []byte {
	for _, v := range b[1 : len(b)-2] {
		b[len(b)-2] += v
	}
	b[len(b)-1] = 0x15
	return b
}
