//go:build linux

package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"
	"vatiolens/internal/aggregate"
	"vatiolens/internal/publisher"
	"vatiolens/internal/publisher/durable"
	"vatiolens/internal/transport"
)

// runPipeline owns aggregation; publication workers run concurrently.
// Acquisition cancellation precedes queue closure and bounded drain.
func runPipeline(ctx context.Context, engine *aggregate.Engine, source string, capacity int, drain time.Duration, acquireSamples func(context.Context, func(liveSample) error) error, send func([]byte) error, closeBroker func()) error {
	return runPipelineConfigured(ctx, engine, source, capacity, drain, acquireSamples, send, closeBroker, durable.Config{}, "")
}

func runPipelineConfigured(ctx context.Context, engine *aggregate.Engine, source string, capacity int, drain time.Duration, acquireSamples func(context.Context, func(liveSample) error) error, send func([]byte) error, closeBroker func(), config durable.Config, scope string) error {
	ctx, stop := context.WithCancel(ctx)
	defer stop()
	if config.Dir == "" {
		originalSend := send
		send = func(p []byte) error {
			err := originalSend(p)
			if err != nil {
				fmt.Fprintln(os.Stderr, "MQTT_RETRY", err)
			}
			return err
		}
	}
	q, err := publisher.StartEdge(config, scope, capacity, send, closeBroker, stop)
	if err != nil {
		return err
	}
	received, samples := 0, 0
	emit := func(ws []aggregate.Window) error {
		for _, w := range ws {
			p, err := windowPayload(w, source)
			if err != nil {
				return err
			}
			received++
			q.Offer(p)
		}
		return nil
	}
	err = acquireSamples(ctx, func(s liveSample) error {
		// Match the existing float32 JSON representation without encoding a sample.
		power, e := strconv.ParseFloat(strconv.FormatFloat(float64(s.Power), 'g', -1, 32), 64)
		if e != nil {
			return e
		}
		ws, e := engine.Add(aggregate.Sample{Elapsed: s.Elapsed, Power: power, Session: s.Session, UTC: &s.Timestamp})
		if e != nil {
			return e
		}
		samples++
		return emit(ws)
	})
	if err == nil {
		err = emit(engine.Finish())
	}
	fmt.Fprintf(os.Stderr, "AGGREGATE samples=%d windows=%d\n", samples, received)
	return errors.Join(err, q.Finish(drain, true))
}

func edgeEnv(key, fallback string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return fallback
}

func runtimeRun(args []string) error {
	f := flag.NewFlagSet("run", flag.ContinueOnError)
	dev := f.String("device", os.Getenv("VATIOLENS_SERIAL_DEVICE"), "serial device")
	duration := f.Duration("duration", 0, "zero means until signal")
	width := f.Duration("window", time.Second, "window width")
	gap := f.Duration("max-gap", 500*time.Millisecond, "maximum integration interval")
	source := f.String("source", edgeEnv("VATIOLENS_SOURCE_ID", "grid-meter-01"), "source identifier")
	address := f.String("broker", os.Getenv("VATIOLENS_MQTT_BROKER"), "MQTT broker URL")
	client := f.String("client-id", edgeEnv("VATIOLENS_MQTT_CLIENT_ID", "vatiolens-grid-01"), "MQTT client ID")
	capacity := f.Int("queue", 120, "maximum waiting windows")
	drain := f.Duration("drain-timeout", 20*time.Second, "retry period after acquisition stops")
	if err := f.Parse(args); err != nil {
		return err
	}
	if _, err := transport.MQTTConfig(*address); err != nil {
		return err
	}
	if !safeID.MatchString(*source) || !safeID.MatchString(*client) || *capacity < 1 || *capacity > 10000 || *drain <= 0 || *drain > 5*time.Minute || *dev == "" || *duration < 0 || f.NArg() != 0 {
		return errors.New("invalid runtime configuration")
	}
	if time.Now().Year() < 2020 {
		return errors.New("clock not initialized")
	}
	engine, err := aggregate.New(*width, *gap, *source)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if *duration > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, *duration)
		defer cancel()
	}
	prefix := "vatiolens/v1/" + *source
	credentials, err := publisher.LoadCredentials()
	if err != nil {
		return err
	}
	b := publisher.Broker{Credentials: credentials, Address: *address, ClientID: *client, Topic: prefix + "/grid/telemetry", Status: prefix + "/status"}
	config, err := durable.ConfigFromEnv()
	if err != nil {
		return err
	}
	return runPipelineConfigured(ctx, engine, *source, *capacity, *drain, func(ctx context.Context, emit func(liveSample) error) error { return acquire(ctx, *dev, emit) }, b.Send, b.Close, config, b.SpoolScope())
}
