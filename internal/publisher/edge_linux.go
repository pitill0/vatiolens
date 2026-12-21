//go:build linux

package publisher

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"time"
	"vatiolens/internal/publisher/durable"
)

// EdgeQueue keeps volatile mode as the default. Durable mode uses a separate
// disk worker and never waits for disk or network in the acquisition callback.
type EdgeQueue struct {
	durable           *durable.Queue
	q                 chan []byte
	done              chan Stats
	cancel            context.CancelFunc
	received, dropped int
}

func StartEdge(c durable.Config, scope string, capacity int, send func([]byte) error, closeBroker, onFault func()) (*EdgeQueue, error) {
	e := &EdgeQueue{}
	if c.Dir != "" {
		q, err := durable.Start(c, scope, capacity, send, closeBroker, onFault)
		if err != nil {
			return nil, err
		}
		e.durable = q
		return e, nil
	}
	ctx, cancel := context.WithCancel(context.Background())
	e.cancel = cancel
	e.q = make(chan []byte, capacity)
	e.done = make(chan Stats, 1)
	go func() { s := Drain(ctx, e.q, send, time.Second); closeBroker(); e.done <- s }()
	return e, nil
}
func (b *Broker) SpoolScope() string {
	raw, _ := json.Marshal([]string{b.Address, b.Topic, b.ClientID})
	return string(raw)
}
func (e *EdgeQueue) Offer(p []byte) {
	if e.durable != nil {
		e.durable.Offer(p)
		return
	}
	e.received++
	if !Offer(e.q, p) {
		e.dropped++
		fmt.Fprintf(os.Stderr, "MQTT_DROP total=%d\n", e.dropped)
	}
}
func (e *EdgeQueue) Finish(timeout time.Duration, requireSample bool) error {
	if e.durable != nil {
		s, err := e.durable.Finish(timeout)
		fmt.Fprintf(os.Stderr, "SPOOL_SUMMARY initial=%d received=%d persisted=%d stage_dropped=%d full_dropped=%d fault_dropped=%d uncertain=%d acked=%d retries=%d pending=%d bytes=%d max_persist_us=%d\n", s.Initial, s.Received, s.Persisted, s.StageDropped, s.FullDropped, s.FaultDropped, s.Uncertain, s.Acked, s.Retries, s.Pending, s.PendingBytes, s.MaxPersist.Microseconds())
		if requireSample && s.Received == 0 {
			return errors.Join(err, errors.New("no new telemetry windows"))
		}
		return err
	}
	close(e.q)
	timer := time.AfterFunc(timeout, e.cancel)
	s := <-e.done
	timer.Stop()
	e.cancel()
	missing := e.received - e.dropped - s.Acked
	fmt.Fprintf(os.Stderr, "MQTT_SUMMARY received=%d acked=%d dropped=%d unconfirmed=%d retries=%d\n", e.received, s.Acked, e.dropped, missing, s.Retries)
	if (requireSample && e.received == 0) || e.dropped != 0 || missing != 0 {
		return errors.New("MQTT delivery incomplete")
	}
	return nil
}
