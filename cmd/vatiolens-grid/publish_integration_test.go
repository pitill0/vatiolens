package main

import (
	"encoding/json"
	"fmt"
	mqtt "github.com/eclipse/paho.mqtt.golang"
	"os"
	"testing"
	"time"
	"vatiolens/internal/publisher"
)

func TestBrokerIntegration(t *testing.T) {
	addr := os.Getenv("VATIOLENS_TEST_BROKER")
	if addr == "" {
		t.Skip("no test broker configured")
	}
	source := fmt.Sprintf("test014-%x", time.Now().UnixNano())
	prefix := "vatiolens/v1/" + source
	b := publisher.Broker{Address: addr, ClientID: "p" + source, Topic: prefix + "/grid/telemetry", Status: prefix + "/status"}
	sub := mqtt.NewClient(mqtt.NewClientOptions().AddBroker(addr).SetClientID("s" + source).SetProtocolVersion(4).SetCleanSession(true).SetAutoReconnect(false).SetConnectTimeout(3 * time.Second).SetWriteTimeout(3 * time.Second))
	if err := publisher.Acknowledged(sub.Connect()); err != nil {
		t.Fatal(err)
	}
	defer sub.Disconnect(100)
	defer func() {
		if err := publisher.Acknowledged(sub.Publish(b.Status, 1, true, "")); err != nil {
			t.Error("retained status cleanup", err)
		}
	}()
	defer b.Close()
	messages := make(chan string, 8)
	if err := publisher.Acknowledged(sub.Subscribe(prefix+"/#", 1, func(_ mqtt.Client, m mqtt.Message) {
		select {
		case messages <- m.Topic() + " " + string(m.Payload()):
		default:
		}
	})); err != nil {
		t.Fatal(err)
	}
	raw := fmt.Sprintf(`{"schema_version":1,"source_id":%q,"window_start_elapsed_s":0,"window_end_elapsed_s":1,"timestamp_utc":"2026-12-03T11:00:00Z","sample_count":9,"sign_convention":"unverified","coverage_fraction":1}`, source)
	p, err := payload([]byte(raw), source)
	if err != nil {
		t.Fatal(err)
	}
	if err = b.Send(p); err != nil {
		t.Fatal(err)
	}
	b.Close()
	want := map[string]bool{b.Status + ` {"state":"online","scope":"publisher"}`: false, b.Topic + " " + string(p): false, b.Status + ` {"state":"offline","scope":"publisher"}`: false}
	timeout := time.After(5 * time.Second)
	for n := 0; n < 3; {
		select {
		case got := <-messages:
			if seen, ok := want[got]; ok && !seen {
				want[got] = true
				n++
			}
		case <-timeout:
			t.Fatal("missing messages", want)
		}
	}
	var env envelope
	if err = json.Unmarshal(p, &env); err != nil || env.MessageID == "" {
		t.Fatal("bad envelope", err)
	}
	t.Log("BROKER_QOS1_TELEMETRY_STATUS=PASS")
}
