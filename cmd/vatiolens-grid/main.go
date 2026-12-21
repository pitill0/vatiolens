// Offline replay and passive live acquisition.
package main

import (
	"bufio"
	"bytes"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
	"vatiolens/internal/modbus"
)

type chunk struct {
	Offset  int64   `json:"offset"`
	Length  int     `json:"length"`
	Elapsed float64 `json:"elapsed_s"`
	Hex     string  `json:"hex"`
}

func run() error {
	if len(os.Args) > 1 && os.Args[1] == "demo" {
		return demoRun(os.Args[2:])
	}
	if len(os.Args) > 1 && os.Args[1] == "run" {
		return runtimeRun(os.Args[2:])
	}
	if len(os.Args) > 1 && os.Args[1] == "inverter-replay" {
		return inverterReplay(os.Args[2:])
	}
	if len(os.Args) > 1 && os.Args[1] == "publish" {
		return publishRun(os.Args[2:])
	}
	if len(os.Args) > 1 && os.Args[1] == "aggregate" {
		return aggregateRun(os.Args[2:])
	}
	if len(os.Args) > 1 && os.Args[1] == "live" {
		return live(os.Args[2:])
	}
	if len(os.Args) != 4 || os.Args[1] != "replay" {
		return fmt.Errorf("usage: vatiolens-grid replay CAPTURE.bin CAPTURE.jsonl")
	}
	raw, e := os.Open(os.Args[2])
	if e != nil {
		return e
	}
	defer raw.Close()
	log, e := os.Open(os.Args[3])
	if e != nil {
		return e
	}
	defer log.Close()
	var d modbus.Decoder
	var offset int64
	var last float64
	scan := bufio.NewScanner(log)
	scan.Buffer(make([]byte, 4096), 1024*1024)
	enc := json.NewEncoder(os.Stdout)
	for scan.Scan() {
		var c chunk
		if e = json.Unmarshal(scan.Bytes(), &c); e != nil {
			return e
		}
		b, e := hex.DecodeString(c.Hex)
		if e != nil {
			return e
		}
		if len(b) == 0 || len(b) != c.Length || c.Offset != offset || c.Elapsed < last || math.IsNaN(c.Elapsed) || math.IsInf(c.Elapsed, 0) {
			return fmt.Errorf("invalid chunk at %d", offset)
		}
		check := make([]byte, len(b))
		if _, e = io.ReadFull(raw, check); e != nil {
			return e
		}
		if !bytes.Equal(b, check) {
			return fmt.Errorf("binary mismatch at %d", offset)
		}
		for _, s := range d.Feed(b, c.Elapsed) {
			if e = enc.Encode(s); e != nil {
				return e
			}
		}
		offset += int64(len(b))
		last = c.Elapsed
	}
	if e = scan.Err(); e != nil {
		return e
	}
	if n, e := raw.Read(make([]byte, 1)); n != 0 || e != io.EOF {
		return fmt.Errorf("binary has trailing data or read failure")
	}
	if d.Stats.Transactions == 0 {
		return fmt.Errorf("no transactions")
	}
	fmt.Fprintf(os.Stderr, "transactions=%d discarded=%d invalid_candidates=%d pending=%d\n", d.Stats.Transactions, d.Stats.Discarded, d.Stats.InvalidCandidates, d.Pending())
	return nil
}
func main() {
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}
