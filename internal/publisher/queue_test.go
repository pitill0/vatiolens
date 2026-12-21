package publisher

import (
	"context"
	"errors"
	"reflect"
	"testing"
	"time"
)

func TestBoundedQueue(t *testing.T) {
	q := make(chan []byte, 2)
	if !Offer(q, []byte("1")) || !Offer(q, []byte("2")) || Offer(q, []byte("3")) {
		t.Fatal("wrong capacity")
	}
	close(q)
	var got []string
	s := Drain(context.Background(), q, func(p []byte) error { got = append(got, string(p)); return nil }, time.Millisecond)
	if s.Acked != 2 || !reflect.DeepEqual(got, []string{"1", "2"}) {
		t.Fatal(s, got)
	}
}
func TestRetryPreservesPayload(t *testing.T) {
	q := make(chan []byte, 1)
	Offer(q, []byte("same"))
	close(q)
	var got []string
	s := Drain(context.Background(), q, func(p []byte) error {
		got = append(got, string(p))
		if len(got) == 1 {
			return errors.New("offline")
		}
		return nil
	}, time.Millisecond)
	if s.Acked != 1 || s.Retries != 1 || !reflect.DeepEqual(got, []string{"same", "same"}) {
		t.Fatal(s, got)
	}
}
func TestCancel(t *testing.T) {
	q := make(chan []byte, 1)
	Offer(q, []byte("x"))
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	s := Drain(ctx, q, func([]byte) error { cancel(); return errors.New("offline") }, time.Hour)
	if s.Acked != 0 || s.Unconfirmed != 1 {
		t.Fatal(s)
	}
}
