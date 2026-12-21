// Package modbus decodes the observed Deye/SDM230 transaction profile.
// It has no transport or transmission capabilities.
package modbus

import (
	"bytes"
	"encoding/binary"
	"math"
)

var request = []byte{1, 4, 0, 12, 0, 6, 0xb0, 0x0b}

type Sample struct {
	Offset  int64   `json:"offset"`
	Elapsed float64 `json:"elapsed_s"`
	Power   float32 `json:"grid_active_power_w"`
	Raw000E float32 `json:"raw_000e"`
	Raw0010 float32 `json:"raw_0010"`
}
type Stats struct {
	Transactions      int64 `json:"complete_transactions"`
	Discarded         int64 `json:"discarded_bytes"`
	InvalidCandidates int64 `json:"invalid_candidates"`
}
type Decoder struct {
	buf    []byte
	offset int64
	Stats  Stats
}

func CRC(data []byte) uint16 {
	c := uint16(0xffff)
	for _, b := range data {
		c ^= uint16(b)
		for i := 0; i < 8; i++ {
			if c&1 != 0 {
				c = (c >> 1) ^ 0xa001
			} else {
				c >>= 1
			}
		}
	}
	return c
}
func (d *Decoder) Pending() int { return len(d.buf) }
func (d *Decoder) drop(n int)   { d.buf = d.buf[n:]; d.offset += int64(n) }

// Feed associates a complete pair with the delivery time of its final byte.
// Unknown traffic is discarded, not decoded. InvalidCandidates is not a wire CRC error count.
func (d *Decoder) Feed(data []byte, elapsed float64) []Sample {
	d.buf = append(d.buf, data...)
	var out []Sample
	for len(d.buf) > 0 {
		n := len(d.buf)
		if n > len(request) {
			n = len(request)
		}
		if !bytes.Equal(d.buf[:n], request[:n]) {
			d.drop(1)
			d.Stats.Discarded++
			continue
		}
		if len(d.buf) < 25 {
			break
		}
		r := d.buf[8:25]
		if !bytes.Equal(r[:3], []byte{1, 4, 12}) || CRC(r) != 0 {
			d.Stats.InvalidCandidates++
			d.Stats.Discarded++
			d.drop(1)
			continue
		}
		v := [3]float32{}
		valid := true
		for i := range v {
			v[i] = math.Float32frombits(binary.BigEndian.Uint32(r[3+4*i : 7+4*i]))
			if math.IsNaN(float64(v[i])) || math.IsInf(float64(v[i]), 0) {
				valid = false
			}
		}
		if !valid {
			d.Stats.InvalidCandidates++
			d.Stats.Discarded += 25
			d.drop(25)
			continue
		}
		out = append(out, Sample{d.offset, elapsed, v[0], v[1], v[2]})
		d.Stats.Transactions++
		d.drop(25)
	}
	// Retain at most one incomplete transaction, independent of input size.
	d.buf = append([]byte(nil), d.buf...)
	return out
}
