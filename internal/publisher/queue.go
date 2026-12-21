// Package publisher separates ingestion from potentially slow network operations.
package publisher

import (
	"context"
	"time"
)

type Stats struct{ Acked, Unconfirmed, Retries int }

// Drain retries the same immutable payload until acknowledged or cancelled.
// A single in-flight message preserves order. Enqueue never waits for the broker.
func Drain(ctx context.Context, queue <-chan []byte, send func([]byte) error, retry time.Duration) Stats {
	var s Stats
	for {
		select {
		case <-ctx.Done():
			return s
		case p, ok := <-queue:
			if !ok {
				return s
			}
			for {
				if ctx.Err() != nil {
					s.Unconfirmed++
					return s
				}
				if err := send(p); err == nil {
					s.Acked++
					break
				}
				s.Retries++
				timer := time.NewTimer(retry)
				select {
				case <-ctx.Done():
					timer.Stop()
					s.Unconfirmed++
					return s
				case <-timer.C:
				}
			}
		}
	}
}

func Offer(queue chan<- []byte, p []byte) bool {
	select {
	case queue <- p:
		return true
	default:
		return false
	}
}
