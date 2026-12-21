// Package timescale implements the storage-independent MQTT v1 decoding and SQL adapter.
package timescale

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

const MaxPayload = 65536

var sourcePattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)
var idPattern = regexp.MustCompile(`^[0-9a-f]{64}$`)
var timestampPattern = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$`)

type field struct {
	name     string
	kind     byte
	nullable bool
}

var gridFields = []field{
	{"power_mean_w", 'f', true}, {"power_min_w", 'f', true}, {"power_max_w", 'f', true}, {"power_last_w", 'f', true},
	{"positive_energy_estimate_wh", 'f', false}, {"negative_energy_estimate_wh", 'f', false}, {"coverage_s", 'f', false}, {"coverage_fraction", 'f', false},
	{"window_start_elapsed_s", 'f', false}, {"window_end_elapsed_s", 'f', false}, {"sample_count", 'i', false}, {"discontinuities", 'i', false},
	{"quality", 's', false}, {"sign_convention", 's', false},
}
var inverterFields = []field{
	{"battery_a", 'f', false}, {"battery_charge_daily_kwh", 'f', false}, {"battery_discharge_daily_kwh", 'f', false}, {"battery_soc_pct", 'f', false},
	{"battery_temp_c", 'f', false}, {"battery_v", 'f', false}, {"battery_w", 'f', false}, {"grid_bought_daily_kwh", 'f', false},
	{"grid_hz", 'f', false}, {"grid_sold_daily_kwh", 'f', false}, {"grid_v", 'f', false}, {"grid_w", 'f', false},
	{"inverter_w", 'f', false}, {"load_daily_kwh", 'f', false}, {"load_w", 'f', false}, {"pv1_w", 'f', false}, {"pv2_w", 'f', false}, {"pv_daily_kwh", 'f', false},
	{"quality", 's', false}, {"correlation", 's', false}, {"sign_convention", 's', false}, {"acquisition_mode", 's', false},
}

// Record keeps the source's exact timestamp and raw JSON, alongside typed columns.
// ObservedAt is explicitly truncated to PostgreSQL's microsecond resolution.
type Record struct {
	Table, Source, ID, Timestamp, Topic, Hash string
	ObservedAt                                time.Time
	ObservedNS                                int64
	Payload                                   string
	Fields                                    map[string]any
}

func Hash(raw []byte) string { s := sha256.Sum256(raw); return hex.EncodeToString(s[:]) }

// validSurrogates prevents the Go JSON decoder from silently replacing lone UTF-16
// surrogate escapes that PostgreSQL JSONB would reject. Escaped backslashes are skipped.
func validSurrogates(raw []byte) bool {
	for i := 0; i < len(raw); i++ {
		if raw[i] != '\\' {
			continue
		}
		i++
		if i >= len(raw) {
			return false
		}
		if raw[i] != 'u' {
			continue
		}
		if i+4 >= len(raw) {
			return false
		}
		n, e := strconv.ParseUint(string(raw[i+1:i+5]), 16, 16)
		if e != nil {
			return false
		}
		i += 4
		if n >= 0xDC00 && n <= 0xDFFF {
			return false
		}
		if n >= 0xD800 && n <= 0xDBFF {
			if i+6 >= len(raw) || raw[i+1] != '\\' || raw[i+2] != 'u' {
				return false
			}
			low, e := strconv.ParseUint(string(raw[i+3:i+7]), 16, 16)
			if e != nil || low < 0xDC00 || low > 0xDFFF {
				return false
			}
			i += 6
		}
	}
	return true
}

func object(raw []byte) (map[string]json.RawMessage, error) {
	// Reject duplicate members, including nested objects: JSONB must not silently overwrite them.
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	var walk func(int) error
	walk = func(depth int) error {
		if depth > 32 {
			return errors.New("json_depth")
		}
		t, e := d.Token()
		if e != nil {
			return errors.New("invalid_json")
		}
		switch t {
		case json.Delim('{'):
			seen := map[string]bool{}
			for d.More() {
				k, e := d.Token()
				if e != nil {
					return errors.New("invalid_json")
				}
				key, ok := k.(string)
				if !ok || seen[key] || strings.ContainsRune(key, 0) {
					return errors.New("invalid_json_key")
				}
				seen[key] = true
				if e = walk(depth + 1); e != nil {
					return e
				}
			}
			if _, e = d.Token(); e != nil {
				return errors.New("invalid_json")
			}
		case json.Delim('['):
			for d.More() {
				if e = walk(depth + 1); e != nil {
					return e
				}
			}
			if _, e = d.Token(); e != nil {
				return errors.New("invalid_json")
			}
		default:
			if s, ok := t.(string); ok && strings.ContainsRune(s, 0) {
				return errors.New("invalid_json_string")
			}
			if n, ok := t.(json.Number); ok {
				f, e := n.Float64()
				if e != nil || math.IsNaN(f) || math.IsInf(f, 0) {
					return errors.New("invalid_json_number")
				}
			}
		}
		return nil
	}
	if !json.Valid(raw) || !utf8.Valid(raw) || !validSurrogates(raw) {
		return nil, errors.New("invalid_json")
	}
	if e := walk(0); e != nil {
		return nil, e
	}
	var out map[string]json.RawMessage
	if e := json.Unmarshal(raw, &out); e != nil || out == nil {
		return nil, errors.New("invalid_object")
	}
	return out, nil
}

func stringValue(raw json.RawMessage) (string, error) {
	var s string
	if len(raw) == 0 || raw[0] != '"' || json.Unmarshal(raw, &s) != nil || s == "" || len(s) > 256 || strings.ContainsRune(s, 0) {
		return "", errors.New("invalid_string")
	}
	return s, nil
}

func value(raw json.RawMessage, f field) (any, error) {
	if len(raw) == 0 {
		return nil, errors.New("missing_field")
	}
	if bytes.Equal(raw, []byte("null")) {
		if f.nullable {
			return nil, nil
		}
		return nil, errors.New("null_field")
	}
	switch f.kind {
	case 's':
		return stringValue(raw)
	case 'i':
		return strconv.ParseInt(string(raw), 10, 64)
	case 'f':
		n, e := strconv.ParseFloat(string(raw), 64)
		if e != nil || math.IsNaN(n) || math.IsInf(n, 0) {
			return nil, errors.New("invalid_number")
		}
		return n, nil
	}
	return nil, errors.New("invalid_field_type")
}

// Decode accepts only the v1 topic and matching source. Unknown top-level fields
// are retained in payload for audit, but never alter the fixed SQL column mapping.
func Decode(topic string, raw []byte) (Record, error) {
	var r Record
	if len(raw) == 0 || len(raw) > MaxPayload {
		return r, errors.New("payload_size")
	}
	parts := strings.Split(topic, "/")
	if len(parts) != 5 || parts[0] != "vatiolens" || parts[1] != "v1" || parts[4] != "telemetry" || !sourcePattern.MatchString(parts[2]) || (parts[3] != "grid" && parts[3] != "inverter") {
		return r, errors.New("invalid_topic")
	}
	p, e := object(raw)
	if e != nil {
		return r, e
	}
	r.Source, e = stringValue(p["source_id"])
	if e != nil || r.Source != parts[2] {
		return r, errors.New("source_mismatch")
	}
	r.ID, e = stringValue(p["message_id"])
	if e != nil || !idPattern.MatchString(r.ID) {
		return r, errors.New("invalid_message_id")
	}
	if string(p["schema_version"]) != "1" {
		return r, errors.New("unsupported_schema_version")
	}
	r.Timestamp, e = stringValue(p["timestamp_utc"])
	if e != nil || !timestampPattern.MatchString(r.Timestamp) {
		return r, errors.New("invalid_timestamp")
	}
	t, e := time.Parse(time.RFC3339Nano, r.Timestamp)
	if e != nil || t.Year() < 2020 || t.Year() > 2100 {
		return r, errors.New("invalid_timestamp")
	}
	r.ObservedAt = t.UTC().Truncate(time.Microsecond)
	r.ObservedNS = t.UnixNano()
	fields := gridFields
	nested := p
	if parts[3] == "inverter" {
		fields = inverterFields
		nested, e = object(p["values"])
		if e != nil {
			return r, errors.New("invalid_values")
		}
	}
	r.Fields = make(map[string]any, len(fields))
	for _, f := range fields {
		src := p
		if parts[3] == "inverter" && f.kind == 'f' {
			src = nested
		}
		v, e := value(src[f.name], f)
		if e != nil {
			return r, fmt.Errorf("invalid_%s", f.name)
		}
		r.Fields[f.name] = v
	}
	if parts[3] == "grid" {
		n := r.Fields
		if n["window_end_elapsed_s"].(float64) <= n["window_start_elapsed_s"].(float64) || n["sample_count"].(int64) < 0 || n["discontinuities"].(int64) < 0 || n["coverage_fraction"].(float64) < 0 || n["coverage_fraction"].(float64) > 1 || n["coverage_s"].(float64) < 0 || n["positive_energy_estimate_wh"].(float64) < 0 || n["negative_energy_estimate_wh"].(float64) < 0 {
			return r, errors.New("invalid_grid_window")
		}
	}
	r.Table = parts[3] + "_telemetry"
	r.Topic = topic
	r.Hash = Hash(raw)
	r.Payload = string(raw)
	return r, nil
}
