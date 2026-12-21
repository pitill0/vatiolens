package modbus

import (
	"encoding/binary"
	"encoding/hex"
	"math"
	"testing"
)

func fixture(v float32) []byte {
	r := make([]byte, 17)
	copy(r, []byte{1, 4, 12})
	binary.BigEndian.PutUint32(r[3:], math.Float32bits(v))
	binary.LittleEndian.PutUint16(r[15:], CRC(r[:15]))
	return append(append([]byte(nil), request...), r...)
}
func TestKnownCRC(t *testing.T) {
	b, _ := hex.DecodeString("0104000c0006b00b")
	if CRC(b) != 0 {
		t.Fatal("CRC")
	}
}
func TestEverySplit(t *testing.T) {
	b := fixture(-42.5)
	for i := 0; i <= len(b); i++ {
		var d Decoder
		a := d.Feed(b[:i], 1)
		a = append(a, d.Feed(b[i:], 2)...)
		if len(a) != 1 || a[0].Power != -42.5 || d.Pending() != 0 {
			t.Fatal(i, a)
		}
	}
}
func TestRecovery(t *testing.T) {
	var d Decoder
	b := fixture(10)
	b[15] ^= 1
	b = append(b, fixture(20)...)
	a := d.Feed(b, 1)
	if len(a) != 1 || a[0].Power != 20 || a[0].Offset != 25 || d.Stats.InvalidCandidates != 1 {
		t.Fatal(a, d.Stats)
	}
}
func TestNonfinite(t *testing.T) {
	var d Decoder
	a := d.Feed(append(fixture(float32(math.Inf(1))), fixture(0)...), 1)
	if len(a) != 1 || a[0].Power != 0 || d.Stats.Discarded != 25 {
		t.Fatal(a, d.Stats)
	}
}
func TestNoiseAndPartial(t *testing.T) {
	var d Decoder
	b := append([]byte{9, 8}, fixture(1)...)
	b = append(b, request[:3]...)
	a := d.Feed(b, 1)
	if len(a) != 1 || a[0].Offset != 2 || d.Pending() != 3 || d.Stats.Discarded != 2 {
		t.Fatal(a, d.Stats)
	}
}
func TestMultiple(t *testing.T) {
	var d Decoder
	a := d.Feed(append(fixture(1), fixture(2)...), 3)
	if len(a) != 2 || a[1].Elapsed != 3 || a[1].Offset != 25 {
		t.Fatal(a)
	}
}
