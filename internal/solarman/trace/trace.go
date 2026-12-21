// Package trace records bounded structured diagnostic events, without raw values.
package trace

import (
	"encoding/json"
	"io"
	"time"
)

type Event struct {
	At             time.Time `json:"timestamp_utc"`
	Session        string    `json:"session_id"`
	Transaction    int       `json:"transaction_id,omitempty"`
	Direction      string    `json:"direction"`
	Class          string    `json:"classification"`
	Reason         string    `json:"reason,omitempty"`
	Sequence       byte      `json:"sequence"`
	LoggerSequence byte      `json:"logger_sequence"`
	Count          uint16    `json:"register_count,omitempty"`
	Start          *uint16   `json:"register_start,omitempty"`
}
type Sink func(Event) error

func JSON(w io.Writer) Sink {
	e := json.NewEncoder(w)
	return func(v Event) error { return e.Encode(v) }
}
