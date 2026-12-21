package timescale

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strconv"
	"strings"
)

// Store uses parameterized values and compile-time table/column allowlists.
// An identical replay is harmless. Conflicting content under the same identity
// is quarantined without replacing the original record.
func Store(ctx context.Context, db *sql.DB, r Record) (string, error) {
	fields := gridFields
	switch r.Table {
	case "grid_telemetry":
	case "inverter_telemetry":
		fields = inverterFields
	default:
		return "", errors.New("unknown_table")
	}
	cols := []string{"observed_at", "observed_ns", "timestamp_utc", "source_id", "message_id", "schema_version", "topic", "payload_sha256", "payload"}
	args := []any{r.ObservedAt, r.ObservedNS, r.Timestamp, r.Source, r.ID, 1, r.Topic, r.Hash, r.Payload}
	for _, f := range fields {
		cols = append(cols, f.name)
		args = append(args, r.Fields[f.name])
	}
	placeholders := make([]string, len(cols))
	for i := range cols {
		placeholders[i] = "$" + strconv.Itoa(i+1)
	}
	placeholders[8] += "::jsonb"
	tx, e := db.BeginTx(ctx, nil)
	if e != nil {
		return "", e
	}
	defer tx.Rollback()
	q := "INSERT INTO telemetry." + r.Table + " (" + strings.Join(cols, ",") + ") VALUES (" + strings.Join(placeholders, ",") + ") ON CONFLICT (observed_at,source_id,message_id) DO NOTHING"
	result, e := tx.ExecContext(ctx, q, args...)
	if e != nil {
		return "", e
	}
	n, e := result.RowsAffected()
	if e != nil {
		return "", e
	}
	outcome := "inserted"
	if n == 0 {
		var hash string
		e = tx.QueryRowContext(ctx, "SELECT payload_sha256 FROM telemetry."+r.Table+" WHERE observed_at=$1 AND source_id=$2 AND message_id=$3", r.ObservedAt, r.Source, r.ID).Scan(&hash)
		if e != nil {
			return "", e
		}
		if hash == r.Hash {
			outcome = "duplicate"
		} else {
			outcome = "conflict"
			if e = reject(ctx, tx, r.Topic, r.Hash, "identity_conflict"); e != nil {
				return "", e
			}
		}
	} else if n != 1 {
		return "", fmt.Errorf("unexpected insert count")
	}
	if e = tx.Commit(); e != nil {
		return "", e
	}
	return outcome, nil
}

func reject(ctx context.Context, tx *sql.Tx, topic, hash, reason string) error {
	// Hash the topic as well for invalid/oversized topic input; avoid arbitrary strings in diagnostics.
	_, e := tx.ExecContext(ctx, `INSERT INTO telemetry.rejected_messages(topic_sha256,payload_sha256,reason) VALUES($1,$2,$3) ON CONFLICT DO NOTHING`, Hash([]byte(topic)), hash, reason)
	return e
}

// Reject records only bounded reason codes and hashes, never raw invalid data.
func Reject(ctx context.Context, db *sql.DB, topic string, raw []byte, reason string) error {
	tx, e := db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if e = reject(ctx, tx, topic, Hash(raw), reason); e != nil {
		return e
	}
	return tx.Commit()
}
