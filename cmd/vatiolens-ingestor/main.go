// vatiolens-ingestor subscribes to MQTT without publishing any messages.
package main

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"log"
	"os"
	"os/signal"
	"regexp"
	"syscall"
	"time"

	mqtt "github.com/eclipse/paho.mqtt.golang"
	_ "github.com/lib/pq"
	"vatiolens/internal/storage/timescale"
	"vatiolens/internal/transport"
)

var clientPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)
var topics = map[string]byte{"vatiolens/v1/+/grid/telemetry": 1, "vatiolens/v1/+/inverter/telemetry": 1}

func run(ctx context.Context) error {
	broker := os.Getenv("VATIOLENS_MQTT_URL")
	tlsConfig, e := transport.MQTTConfig(broker)
	if e != nil {
		return e
	}
	id := os.Getenv("VATIOLENS_MQTT_CLIENT_ID")
	if !clientPattern.MatchString(id) {
		return errors.New("invalid MQTT client ID")
	}
	user, password := os.Getenv("VATIOLENS_MQTT_USER"), os.Getenv("VATIOLENS_MQTT_PASSWORD")
	if (user == "") != (password == "") {
		return errors.New("incomplete MQTT credentials")
	}
	dbURL := os.Getenv("VATIOLENS_DATABASE_URL")
	if dbURL == "" {
		return errors.New("missing database URL")
	}
	if e := transport.ValidateSQL(dbURL); e != nil {
		return e
	}
	db, e := sql.Open("postgres", dbURL)
	if e != nil {
		return errors.New("invalid database configuration")
	}
	defer db.Close()
	db.SetMaxOpenConns(2)
	db.SetMaxIdleConns(1)
	db.SetConnMaxLifetime(30 * time.Minute)
	pingCtx, cancel := context.WithTimeout(ctx, 8*time.Second)
	e = db.PingContext(pingCtx)
	cancel()
	if e != nil {
		return errors.New("database unavailable")
	}
	queue := make(chan mqtt.Message, 256)
	fault := make(chan error, 1)
	fail := func(e error) {
		select {
		case fault <- e:
		default:
		}
	}
	opts := mqtt.NewClientOptions().AddBroker(broker).SetClientID(id).SetProtocolVersion(4).SetCleanSession(false).SetAutoReconnect(false).SetConnectRetry(false).SetAutoAckDisabled(true).SetOrderMatters(true).SetConnectTimeout(5 * time.Second).SetWriteTimeout(5 * time.Second).SetKeepAlive(20 * time.Second).SetPingTimeout(5 * time.Second).SetUsername(user).SetPassword(password)
	if tlsConfig != nil {
		opts.SetTLSConfig(tlsConfig)
	}
	// The handler never blocks Paho's router. A full bounded queue fails closed;
	// QoS 1 messages not acknowledged are eligible for broker redelivery.
	opts.SetDefaultPublishHandler(func(_ mqtt.Client, m mqtt.Message) {
		select {
		case queue <- m:
		default:
			fail(errors.New("MQTT queue full"))
		}
	})
	opts.SetConnectionLostHandler(func(_ mqtt.Client, _ error) { fail(errors.New("MQTT connection lost")) })
	client := mqtt.NewClient(opts)
	tok := client.Connect()
	if !tok.WaitTimeout(10*time.Second) || tok.Error() != nil {
		return errors.New("MQTT connect failed")
	}
	defer client.Disconnect(500)
	tok = client.SubscribeMultiple(topics, nil)
	if !tok.WaitTimeout(10*time.Second) || tok.Error() != nil {
		return errors.New("MQTT subscribe failed")
	}
	st, ok := tok.(*mqtt.SubscribeToken)
	if !ok {
		return errors.New("missing MQTT SUBACK")
	}
	for topic := range topics {
		if qos, ok := st.Result()[topic]; !ok || qos != 1 {
			return errors.New("MQTT subscription QoS 1 not granted")
		}
	}
	log.Print("MQTT_SUBSCRIBED qos=1 session=persistent")
	for {
		select {
		case <-ctx.Done():
			return nil
		case e := <-fault:
			return e
		default:
		}
		select {
		case <-ctx.Done():
			return nil
		case e := <-fault:
			return e
		case m := <-queue:
			r, decodeErr := timescale.Decode(m.Topic(), m.Payload())
			reason := ""
			if decodeErr != nil {
				reason = decodeErr.Error()
			}
			if m.Qos() != 1 {
				reason = "unexpected_qos"
			}
			if m.Retained() {
				reason = "retained_telemetry"
			}
			var outcome string
			for attempt := 0; attempt < 3; attempt++ {
				opCtx, cancel := context.WithTimeout(ctx, 8*time.Second)
				if reason != "" {
					e = timescale.Reject(opCtx, db, m.Topic(), m.Payload(), reason)
					outcome = "rejected"
				} else {
					outcome, e = timescale.Store(opCtx, db, r)
				}
				cancel()
				if e == nil {
					break
				}
				log.Printf("SQL_RETRY attempt=%d class=%T", attempt+1, e)
				select {
				case <-ctx.Done():
					return nil
				case e := <-fault:
					return e
				case <-time.After(time.Second):
				}
			}
			if e != nil {
				return errors.New("SQL write failed; message not acknowledged")
			}
			// The transaction has committed (including rejected/conflicting messages).
			// If the process dies before ACK, an identical replay is deduplicated.
			if m.Qos() == 1 {
				m.Ack()
			}
			if outcome != "inserted" {
				log.Printf("INGEST outcome=%s reason=%s", outcome, reason)
			}
		}
	}
}

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if e := run(ctx); e != nil {
		fmt.Fprintln(os.Stderr, "INGESTOR_STOP", e)
		os.Exit(1)
	}
}
