package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"
	"vatiolens/internal/aggregate"
)

func aggregateRun(args []string) error {
	f := flag.NewFlagSet("aggregate", flag.ContinueOnError)
	width := f.Duration("window", time.Second, "monotonic window width")
	gap := f.Duration("max-gap", 500*time.Millisecond, "maximum integration interval")
	source := f.String("source", "grid-meter-01", "source identifier")
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 {
		return fmt.Errorf("aggregate reads JSONL from stdin")
	}
	e, err := aggregate.New(*width, *gap, *source)
	if err != nil {
		return err
	}
	scan := bufio.NewScanner(os.Stdin)
	scan.Buffer(make([]byte, 4096), 1024*1024)
	enc := json.NewEncoder(os.Stdout)
	count := 0
	windows := 0
	emit := func(ws []aggregate.Window) error {
		for _, w := range ws {
			if err := enc.Encode(w); err != nil {
				return err
			}
			windows++
		}
		return nil
	}
	for scan.Scan() {
		var s aggregate.Sample
		var required struct {
			Elapsed *float64 `json:"elapsed_s"`
			Power   *float64 `json:"grid_active_power_w"`
		}
		if err = json.Unmarshal(scan.Bytes(), &required); err != nil {
			return err
		}
		if required.Elapsed == nil || required.Power == nil {
			return fmt.Errorf("missing measurement fields")
		}
		if err = json.Unmarshal(scan.Bytes(), &s); err != nil {
			return err
		}
		ws, err := e.Add(s)
		if err != nil {
			return err
		}
		if err = emit(ws); err != nil {
			return err
		}
		count++
	}
	if err = scan.Err(); err != nil {
		return err
	}
	if count == 0 {
		return fmt.Errorf("no samples")
	}
	if err = emit(e.Finish()); err != nil {
		return err
	}
	fmt.Fprintf(os.Stderr, "AGGREGATE samples=%d windows=%d\n", count, windows)
	return nil
}
