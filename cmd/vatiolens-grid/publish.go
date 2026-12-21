package main

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"regexp"
	"syscall"
	"time"
	"vatiolens/internal/aggregate"
	"vatiolens/internal/publisher"
	"vatiolens/internal/transport"
)

var safeID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)

type envelope struct {
	aggregate.Window
	MessageID string `json:"message_id"`
}

func payload(line []byte, source string) ([]byte, error) {
	var w aggregate.Window
	if err := json.Unmarshal(line, &w); err != nil {
		return nil, err
	}
	return windowPayload(w, source)
}

func windowPayload(w aggregate.Window, source string) ([]byte, error) {
	if w.Version != 1 || w.Source != source || w.Timestamp == nil || w.Timestamp.IsZero() || w.Timestamp.Year() < 2020 || w.End <= w.Start || w.Count < 0 || w.Fraction < 0 || w.Fraction > 1 || w.Positive < 0 || w.Negative < 0 || w.Sign != "unverified" {
		return nil, errors.New("invalid live telemetry window")
	}
	// Preserve the aggregate fields and identify retries deterministically.
	canonical, err := json.Marshal(w)
	if err != nil {
		return nil, err
	}
	sum := sha256.Sum256(canonical)
	return json.Marshal(envelope{w, hex.EncodeToString(sum[:])})
}

func publishRun(args []string) error {
	f := flag.NewFlagSet("publish", flag.ContinueOnError)
	address := f.String("broker", "", "MQTT broker URL (required)")
	source := f.String("source", "grid-meter-01", "source identifier")
	client := f.String("client-id", "vatiolens-grid-01", "unique MQTT client ID")
	capacity := f.Int("queue", 120, "maximum waiting windows; drop newest on overflow")
	drain := f.Duration("drain-timeout", 20*time.Second, "maximum retry period after EOF")
	if err := f.Parse(args); err != nil {
		return err
	}
	if *address == "" {
		return errors.New("--broker is required")
	}
	if _, err := transport.MQTTConfig(*address); err != nil {
		return err
	}
	if !safeID.MatchString(*source) || !safeID.MatchString(*client) || *capacity < 1 || *capacity > 10000 || *drain <= 0 || *drain > 5*time.Minute || f.NArg() != 0 {
		return errors.New("invalid publisher configuration")
	}
	prefix := "vatiolens/v1/" + *source
	credentials, err := publisher.LoadCredentials()
	if err != nil {
		return err
	}
	b := publisher.Broker{Credentials: credentials, Address: *address, ClientID: *client, Topic: prefix + "/grid/telemetry", Status: prefix + "/status"}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	q := make(chan []byte, *capacity)
	done := make(chan publisher.Stats, 1)
	go func() {
		s := publisher.Drain(ctx, q, func(p []byte) error {
			e := b.Send(p)
			if e != nil {
				fmt.Fprintln(os.Stderr, "MQTT_RETRY", e)
			}
			return e
		}, time.Second)
		b.Close()
		done <- s
	}()
	// Signal cancellation must also wake a scanner blocked on stdin.
	go func() { <-ctx.Done(); _ = os.Stdin.Close() }()
	scan := bufio.NewScanner(os.Stdin)
	scan.Buffer(make([]byte, 4096), 64*1024)
	received, dropped := 0, 0
	var inputErr error
	for scan.Scan() {
		p, e := payload(scan.Bytes(), *source)
		if e != nil {
			inputErr = e
			break
		}
		received++
		if !publisher.Offer(q, p) {
			dropped++
		}
	}
	if inputErr == nil && ctx.Err() == nil {
		inputErr = scan.Err()
	}
	close(q)
	timer := time.AfterFunc(*drain, cancel)
	defer timer.Stop()
	s := <-done
	missing := received - dropped - s.Acked
	fmt.Fprintf(os.Stderr, "MQTT_SUMMARY received=%d acked=%d dropped=%d unconfirmed=%d retries=%d\n", received, s.Acked, dropped, missing, s.Retries)
	if inputErr != nil {
		return inputErr
	}
	if received == 0 || dropped != 0 || missing != 0 {
		return errors.New("MQTT delivery incomplete")
	}
	return nil
}
