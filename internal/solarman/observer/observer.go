// Package observer recognizes a bounded, known broadcast response pattern.
package observer

import (
	"encoding/binary"
	"time"
	"vatiolens/internal/solarman"
)

type Frame struct {
	At                       time.Time
	Sequence, LoggerSequence byte
	Count                    uint16
	Control                  bool
}

// Inspect checks the complete response, including Modbus CRC. A response does
// not identify its starting register; Count is only a fingerprint.
func Inspect(b []byte, serial uint32, slave byte, at time.Time) (Frame, bool) {
	f := Frame{At: at}
	if len(b) < 13 || b[0] != 0xa5 || int(binary.LittleEndian.Uint16(b[1:]))+13 != len(b) || b[len(b)-1] != 0x15 || binary.LittleEndian.Uint32(b[7:]) != serial {
		return f, false
	}
	var sum byte
	for _, v := range b[1 : len(b)-2] {
		sum += v
	}
	if sum != b[len(b)-2] {
		return f, false
	}
	f.Sequence = b[5]
	f.LoggerSequence = b[6]
	if b[3] == 0x10 && b[4] == 0x47 && len(b) == 14 {
		f.Control = true
		return f, true
	}
	if len(b) < 32 || b[27]%2 != 0 {
		return f, false
	}
	f.Count = uint16(b[27]) / 2
	_, err := (solarman.Request{Serial: serial, Sequence: f.Sequence, Slave: slave, Count: f.Count}).DecodeResponse(b)
	return f, err == nil
}

type Cycle struct {
	First, Last time.Time
	Sequence    byte
}
type Activity struct {
	Cycles    []Cycle
	Recent    [256]bool
	Responses int
	Invalid   bool
	pending   []Frame
}

func (a *Activity) Add(f Frame) {
	if f.Control {
		return
	}
	a.Recent[f.Sequence] = true
	a.Responses++
	expected := []uint16{110, 100, 30}
	n := len(a.pending)
	if f.Count != expected[n] || (n > 0 && (f.Sequence != a.pending[n-1].Sequence+1 || f.At.Before(a.pending[n-1].At))) {
		a.Invalid = true
		a.pending = nil
		return
	}
	a.pending = append(a.pending, f)
	if len(a.pending) == 3 {
		a.Cycles = append(a.Cycles, Cycle{a.pending[0].At, f.At, f.Sequence})
		a.pending = nil
	}
}
func (a Activity) Complete() bool { return !a.Invalid && len(a.pending) == 0 }
