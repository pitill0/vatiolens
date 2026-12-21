//go:build linux

package publisher

import (
	"bufio"
	"errors"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"
	"vatiolens/internal/publisher/durable"
)

// A subprocess used only by the disposable central-reference.example.invalid gate. Never contact an
// arbitrary broker: the harness requires a loopback listener and explicit opt-in.
func TestDurableMQTTProcess(t *testing.T) {
	mode := os.Getenv("VATIOLENS_SPOOL_TEST_MODE")
	if mode == "" {
		t.Skip("disposable MQTT process only")
	}
	addr := os.Getenv("VATIOLENS_SPOOL_TEST_ADDRESS")
	host, port, addressErr := net.SplitHostPort(strings.TrimPrefix(addr, "tcp://"))
	pn, portErr := strconv.ParseUint(port, 10, 16)
	if !strings.HasPrefix(addr, "tcp://") || addressErr != nil || host != "127.0.0.1" || portErr != nil || pn == 0 {
		t.Fatal("loopback broker required")
	}
	kind := os.Getenv("VATIOLENS_SPOOL_TEST_KIND")
	source := "grid-meter-01"
	if kind == "inverter" {
		source = "inverter-01"
	} else if kind != "grid" {
		t.Fatal("invalid kind")
	}
	config, e := durable.ConfigFromEnv()
	if e != nil || config.Dir == "" {
		t.Fatal("spool configuration")
	}
	creds, e := LoadCredentials()
	if e != nil || creds.User != "vatiolens-"+kind {
		t.Fatal("credentials")
	}
	prefix := "vatiolens/v1/" + source
	b := Broker{Address: addr, ClientID: "vatiolens-spool-test-" + kind, Topic: prefix + "/" + kind + "/telemetry", Status: prefix + "/status", Credentials: creds}
	var attempts atomic.Int64
	var confirmed int
	var fault atomic.Bool
	q, e := StartEdge(config, b.SpoolScope(), 120, func(p []byte) error {
		if mode == "partial" && confirmed == 5 {
			// The preceding five callbacks returned nil and Drain advanced its prefix.
			// Block before the sixth send until the external harness SIGKILLs us.
			if e := os.WriteFile(os.Getenv("VATIOLENS_SPOOL_TEST_READY"), []byte("ready\n"), 0600); e != nil {
				fault.Store(true)
				return e
			}
			time.Sleep(2 * time.Minute)
			return errors.New("expected external SIGKILL")
		}
		err := b.Send(p)
		if err != nil {
			attempts.Add(1)
		} else {
			confirmed++
		}
		return err
	}, b.Close, func() { fault.Store(true) })
	if e != nil {
		t.Fatal(e)
	}
	switch mode {
	case "store":
		scan := bufio.NewScanner(os.Stdin)
		scan.Buffer(make([]byte, 4096), 65536)
		n := 0
		for scan.Scan() {
			q.Offer(scan.Bytes())
			n++
		}
		if scan.Err() != nil || n == 0 {
			t.Fatal("input")
		}
		deadline := time.Now().Add(45 * time.Second)
		for time.Now().Before(deadline) {
			if fault.Load() {
				t.Fatal("persistence fault")
			}
			if q.durable.Committed() == n && attempts.Load() > 0 {
				if e = os.WriteFile(os.Getenv("VATIOLENS_SPOOL_TEST_READY"), []byte("ready\n"), 0600); e != nil {
					t.Fatal(e)
				}
				time.Sleep(2 * time.Minute)
				t.Fatal("expected external SIGKILL")
			}
			time.Sleep(25 * time.Millisecond)
		}
		t.Fatal("offline persistence timeout")
	case "partial":
		if config.Format != "segment" {
			t.Fatal("segment required")
		}
		// No new offers; the callback above blocks before sending the sixth.
		time.Sleep(2 * time.Minute)
		t.Fatal("expected external SIGKILL")
	case "replay":
		if e = q.Finish(90*time.Second, false); e != nil {
			t.Fatal(e)
		}
		files, e := filepath.Glob(filepath.Join(config.Dir, "*.msg"))
		segs, se := filepath.Glob(filepath.Join(config.Dir, "*.seg"))
		active, ae := filepath.Glob(filepath.Join(config.Dir, "*.open"))
		if e != nil || se != nil || ae != nil || len(files)+len(segs)+len(active) != 0 || fault.Load() {
			t.Fatal(errors.New("replay did not empty spool"))
		}
	default:
		t.Fatal("invalid mode")
	}
}
