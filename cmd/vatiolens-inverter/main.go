package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"os"
	"os/signal"
	"regexp"
	"strconv"
	"syscall"
	"time"
	edge "vatiolens/internal/edge/inverter"
	"vatiolens/internal/publisher"
	"vatiolens/internal/publisher/durable"
	"vatiolens/internal/solarman/cooperative"
	"vatiolens/internal/solarman/trace"
	"vatiolens/internal/transport"
)

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}
func run() error {
	if len(os.Args) != 1 {
		return errors.New("configuration via VATIOLENS_* environment variables")
	}
	addr := os.Getenv("VATIOLENS_LOGGER_ADDRESS")
	serial, e := strconv.ParseUint(os.Getenv("VATIOLENS_LOGGER_SERIAL"), 10, 32)
	if e != nil || serial == 0 {
		return errors.New("invalid logger serial")
	}
	h, port, e := net.SplitHostPort(addr)
	pn, pe := strconv.ParseUint(port, 10, 16)
	if e != nil || h == "" || pe != nil || pn == 0 {
		return errors.New("invalid logger address")
	}
	broker := os.Getenv("VATIOLENS_MQTT_BROKER")
	if _, e := transport.MQTTConfig(broker); e != nil {
		return e
	}
	source := env("VATIOLENS_SOURCE_ID", "inverter-01")
	client := env("VATIOLENS_MQTT_CLIENT_ID", "vatiolens-"+source)
	id := regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)
	if !id.MatchString(source) || !id.MatchString(client) || time.Now().Year() < 2020 {
		return errors.New("invalid identity or clock")
	}
	if os.Getenv("VATIOLENS_ACCEPT_CANDIDATE") != "yes" {
		return errors.New("explicit VATIOLENS_ACCEPT_CANDIDATE=yes required")
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	prefix := "vatiolens/v1/" + source
	credentials, err := publisher.LoadCredentials()
	if err != nil {
		return err
	}
	b := publisher.Broker{Credentials: credentials, Address: broker, ClientID: client, Topic: prefix + "/inverter/telemetry", Status: prefix + "/status"}
	config, err := durable.ConfigFromEnv()
	if err != nil {
		return err
	}
	ctx, stopAcquisition := context.WithCancel(ctx)
	defer stopAcquisition()
	q, err := publisher.StartEdge(config, b.SpoolScope(), 120, b.Send, b.Close, stopAcquisition)
	if err != nil {
		return err
	}
	err = edge.RunPersistent(ctx, edge.PersistentConfig{Config: edge.Config{Source: source, Attempts: 3, Backoff: 5 * time.Second}, MaxBackoff: 2 * time.Minute, TimingCooldown: 2 * time.Minute}, func(ctx context.Context, emit func(cooperative.Result) error) (int, error) {
		d := net.Dialer{Timeout: 5 * time.Second}
		c, e := d.DialContext(ctx, "tcp", addr)
		if e != nil {
			return 0, fmt.Errorf("%w: %w", edge.ErrConnectUnavailable, e)
		}
		return cooperative.RunSeries(ctx, c, uint32(serial), 1, cooperative.Default(), func(v trace.Event) error {
			if v.Direction == "state" {
				return trace.JSON(os.Stderr)(v)
			}
			return nil
		}, 60, time.Now().Add(30*time.Minute), emit)
	}, func(p []byte) error {
		q.Offer(p)
		return nil
	}, func(s string) { fmt.Fprintln(os.Stderr, s) })
	return errors.Join(err, q.Finish(20*time.Second, false))
}
func main() {
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}
