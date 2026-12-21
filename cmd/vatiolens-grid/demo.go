package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"math"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"
	"vatiolens/internal/aggregate"
	"vatiolens/internal/demo"
	"vatiolens/internal/publisher"
)

func demoRun(args []string) error {
	f := flag.NewFlagSet("demo", flag.ContinueOnError)
	scenario := f.String("scenario", "sunny", "sunny, cloudy, high-consumption, winter")
	seed := f.Int64("seed", 42, "deterministic seed")
	start := f.String("start", "2026-01-01T00:00:00Z", "UTC midnight (RFC3339), or now with -realtime")
	seconds := f.Int("seconds", 86400, "number of one-second windows (1..86400)")
	source := f.String("source", "demo-grid-01", "synthetic source (demo- prefix required)")
	format := f.String("format", "telemetry", "telemetry or reference")
	address := f.String("broker", "", "optional standalone MQTT URL; only tcp://127.0.0.1:11883")
	realtime := f.Bool("realtime", false, "pace one window per second")
	solar := f.Float64("solar-w", 5000, "peak solar W")
	capacity := f.Float64("capacity-wh", 10000, "battery capacity Wh")
	battery := f.Float64("battery-w", 2500, "battery power limit W")
	base := f.Float64("base-w", 250, "base load W")
	if err := f.Parse(args); err != nil {
		return err
	}
	live := *start == "now"
	var t time.Time
	if live {
		if !*realtime {
			return fmt.Errorf("now requires -realtime")
		}
		t = time.Now().UTC().Truncate(time.Second)
	} else {
		var err error
		t, err = time.Parse(time.RFC3339, *start)
		if err != nil {
			return err
		}
		t = t.UTC()
	}
	if f.NArg() != 0 || *seconds < 1 || *seconds > 86400 || !safeID.MatchString(*source) || !strings.HasPrefix(*source, "demo-") || len(*source) <= 5 || t.Year() < 2020 || (!live && (t.Hour() != 0 || t.Minute() != 0 || t.Second() != 0 || t.Nanosecond() != 0)) || (*format != "telemetry" && *format != "reference") || (*address != "" && (*address != "tcp://127.0.0.1:11883" || *format != "telemetry")) {
		return fmt.Errorf("invalid demo configuration (use UTC midnight and isolated standalone broker)")
	}
	// Prevent future timestamps and expired history when publishing to the test stack.
	if *address != "" && !live && (t.Before(time.Now().Add(-89*24*time.Hour)) || t.Add(time.Duration(*seconds)*time.Second).After(time.Now())) {
		return fmt.Errorf("MQTT demo timestamps must be recent and not future")
	}
	e, err := demo.New(demo.Config{Scenario: *scenario, Seed: *seed, SolarW: *solar, CapacityWh: *capacity, BatteryW: *battery, BaseW: *base})
	if err != nil {
		return err
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	enc := json.NewEncoder(os.Stdout)
	var b *publisher.Broker
	if *address != "" {
		prefix := "vatiolens/v1/" + *source
		credentials, err := publisher.LoadCredentials()
		if err != nil {
			return err
		}
		b = &publisher.Broker{Credentials: credentials, Address: *address, ClientID: *source, Topic: prefix + "/grid/telemetry", Status: prefix + "/status"}
		defer b.Close()
	}
	wall := time.Now()
	sent := 0
	for i := 0; i < *seconds; i++ {
		if *realtime {
			timer := time.NewTimer(time.Until(wall.Add(time.Duration(i+1) * time.Second)))
			select {
			case <-ctx.Done():
				timer.Stop()
				return ctx.Err()
			case <-timer.C:
			}
		}
		if ctx.Err() != nil {
			return ctx.Err()
		}
		frame := e.Next()
		if *format == "reference" {
			if err := enc.Encode(frame); err != nil {
				return err
			}
			continue
		}
		stamp := t.Add(time.Duration(i+1) * time.Second)
		p := frame.GridW
		w := aggregate.Window{Version: 1, Source: *source, Start: float64(i), End: float64(i + 1), Timestamp: &stamp, Count: 1, Mean: &p, Min: &p, Max: &p, Last: &p, Positive: math.Max(p, 0) / 3600, Negative: math.Max(-p, 0) / 3600, Coverage: 1, Fraction: 1, Quality: "valid", Sign: "unverified"}
		payload, err := windowPayload(w, *source)
		if err != nil {
			return err
		}
		if b != nil {
			if err := b.Send(payload); err != nil {
				return fmt.Errorf("demo stopped after %d confirmed windows: %w", sent, err)
			}
			sent++
		}
		if _, err := fmt.Fprintln(os.Stdout, string(payload)); err != nil {
			return err
		}
	}
	fmt.Fprintf(os.Stderr, "DEMO_SUMMARY windows=%d acked=%d scenario=%s source=%s\n", *seconds, sent, *scenario, *source)
	return nil
}
