package main

import (
	"bufio"
	"flag"
	"fmt"
	"os"
	"vatiolens/internal/publisher"
	"vatiolens/internal/telemetry/inverter"
)

// Diagnostic replay only. The broker is restricted to the isolated standalone stack.
func inverterReplay(args []string) error {
	f := flag.NewFlagSet("inverter-replay", flag.ContinueOnError)
	source := f.String("source", "demo-inverter-035d", "experimental source")
	publish := f.Bool("mqtt", false, "publish to standalone loopback broker")
	if e := f.Parse(args); e != nil {
		return e
	}
	if f.NArg() != 0 {
		return fmt.Errorf("unexpected arguments")
	}
	sc := bufio.NewScanner(os.Stdin)
	sc.Buffer(make([]byte, 4096), 65536)
	var records [][]byte
	for sc.Scan() {
		p, e := inverter.ReplayPayload(sc.Bytes(), *source)
		if e != nil {
			return e
		}
		if len(records) >= 120 {
			return fmt.Errorf("replay limit exceeded")
		}
		records = append(records, p)
	}
	if e := sc.Err(); e != nil {
		return e
	}
	if len(records) == 0 {
		return fmt.Errorf("empty replay")
	}
	b := publisher.Broker{Address: "tcp://127.0.0.1:11883", ClientID: "vatiolens-" + *source, Topic: "vatiolens/v1/" + *source + "/inverter/telemetry", Status: "vatiolens/v1/" + *source + "/status"}
	defer b.Close()
	for i, p := range records {
		if *publish {
			if e := b.Send(p); e != nil {
				return fmt.Errorf("acknowledged %d/%d: %w", i, len(records), e)
			}
		}
		if _, e := fmt.Fprintln(os.Stdout, string(p)); e != nil {
			return e
		}
	}
	fmt.Fprintf(os.Stderr, "INVERTER_REPLAY records=%d mqtt=%t\n", len(records), *publish)
	return nil
}
