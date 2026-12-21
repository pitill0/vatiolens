package solarman

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"io"
	"os"
	"testing"
)

func response(r Request) []byte {
	b := make([]byte, 32+int(r.Count)*2)
	b[0] = 0xa5
	binary.LittleEndian.PutUint16(b[1:], uint16(len(b)-13))
	b[3] = 0x10
	b[4] = 0x15
	b[5] = r.Sequence
	b[6] = 99
	binary.LittleEndian.PutUint32(b[7:], r.Serial)
	b[11] = 2
	b[25] = r.Slave
	b[26] = 3
	b[27] = byte(r.Count * 2)
	binary.LittleEndian.PutUint16(b[len(b)-4:], crc(b[25:len(b)-4]))
	b[len(b)-2] = checksum(b[1 : len(b)-2])
	b[len(b)-1] = 0x15
	return b
}

type byteReader struct{ r io.Reader }

func (b byteReader) Read(p []byte) (int, error) {
	if len(p) > 1 {
		p = p[:1]
	}
	return b.r.Read(p)
}
func TestStream(t *testing.T) {
	r := Request{123, 7, 1, 3, 110}
	b := response(r)
	stream := append([]byte{0, 0, 0, 0, 0, 0}, b...)
	stream = append(stream, b...)
	reader := byteReader{bytes.NewReader(stream)}
	for i := 0; i < 2; i++ {
		f, e := ReadFrame(reader)
		if e != nil {
			t.Fatal(e)
		}
		v, e := r.DecodeResponse(f)
		if e != nil || len(v) != 110 {
			t.Fatal(e)
		}
	}
	for _, idx := range []int{5, 7, 25, 26, 27, 28, len(b) - 1} {
		c := append([]byte(nil), b...)
		c[idx] ^= 1
		if idx != len(b)-1 {
			c[len(c)-2] = checksum(c[1 : len(c)-2])
		}
		if _, e := r.DecodeResponse(c); e == nil {
			t.Fatalf("accepted mutation %d", idx)
		}
	}
	if _, e := ReadFrame(bytes.NewReader(b[:len(b)-1])); e == nil {
		t.Fatal("accepted truncation")
	}
	r.Count = 126
	if _, e := r.Encode(); e == nil {
		t.Fatal("accepted invalid count")
	}
}
func TestCapture(t *testing.T) {
	path := os.Getenv("VATIOLENS_SOLARMAN_FIXTURE")
	if path == "" {
		t.Skip("external capture not supplied")
	}
	raw, e := os.ReadFile(path)
	if e != nil {
		t.Fatal(e)
	}
	var pairs []struct{ Request, Response []byte }
	if e = json.Unmarshal(raw, &pairs); e != nil {
		t.Fatal(e)
	}
	if len(pairs) != 30 {
		t.Fatal(len(pairs))
	}
	reg := map[uint16]uint16{}
	for i, p := range pairs {
		q := p.Request
		r := Request{binary.LittleEndian.Uint32(q[7:]), q[5], q[26], binary.BigEndian.Uint16(q[28:]), binary.BigEndian.Uint16(q[30:])}
		encoded, e := r.Encode()
		if e != nil || !bytes.Equal(encoded, q) {
			t.Fatalf("request %d mismatch", i)
		}
		f, e := ReadFrame(byteReader{bytes.NewReader(p.Response)})
		if e != nil {
			t.Fatal(e)
		}
		v, e := r.DecodeResponse(f)
		if e != nil {
			t.Fatal(e)
		}
		for j, x := range v {
			reg[r.Start+uint16(j)] = x
		}
		if i%3 == 2 {
			if len(reg) != 240 {
				t.Fatal(len(reg))
			}
			m, e := DecodeEnergy(reg)
			if e != nil {
				t.Fatal(e)
			}
			if i == 29 {
				t.Logf("last cycle: %v", m)
			}
			reg = map[uint16]uint16{}
		}
	}
	t.Log("30 requests byte-identical; 30 responses valid; 10 cycles decoded")
}
func TestSigned(t *testing.T) {
	reg := map[uint16]uint16{}
	for i := 0; i < 280; i++ {
		reg[uint16(i)] = 0
	}
	reg[190] = 65535
	reg[191] = 32768
	reg[182] = 1220
	m, e := DecodeEnergy(reg)
	if e != nil || m["battery_w"] != -1 || m["battery_a"] != -327.68 || m["battery_temp_c"] != 22 {
		t.Fatal(m, e)
	}
	delete(reg, 190)
	if _, e = DecodeEnergy(reg); e == nil {
		t.Fatal("missing field accepted")
	}
}
