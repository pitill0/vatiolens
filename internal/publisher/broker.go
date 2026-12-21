package publisher

import (
	"errors"
	"fmt"
	mqtt "github.com/eclipse/paho.mqtt.golang"
	"os"
	"time"
	"vatiolens/internal/transport"
)

type Broker struct {
	Address, ClientID, Topic, Status string
	Credentials                      Credentials
	client                           mqtt.Client
}

func Acknowledged(t mqtt.Token) error {
	if !t.WaitTimeout(4 * time.Second) {
		return errors.New("MQTT acknowledgement timeout")
	}
	return t.Error()
}
func (b *Broker) Close() {
	if b.client != nil {
		if b.client.IsConnected() {
			if e := Acknowledged(b.client.Publish(b.Status, 1, true, `{"state":"offline","scope":"publisher"}`)); e != nil {
				fmt.Fprintln(os.Stderr, "MQTT_OFFLINE_UNCONFIRMED", e)
			}
		}
		b.client.Disconnect(100)
		b.client = nil
	}
}
func (b *Broker) Send(p []byte) error {
	if b.client == nil || !b.client.IsConnected() {
		b.Close()
		tlsConfig, err := transport.MQTTConfig(b.Address)
		if err != nil {
			return err
		}
		opts := mqtt.NewClientOptions().AddBroker(b.Address).SetClientID(b.ClientID).SetProtocolVersion(4).SetCleanSession(true).SetAutoReconnect(false).SetConnectRetry(false).SetConnectTimeout(3*time.Second).SetWriteTimeout(3*time.Second).SetKeepAlive(10*time.Second).SetPingTimeout(3*time.Second).SetWill(b.Status, `{"state":"offline","scope":"publisher"}`, 1, true)
		if tlsConfig != nil {
			opts.SetTLSConfig(tlsConfig)
		}
		if b.Credentials.User != "" {
			opts.SetUsername(b.Credentials.User).SetPassword(b.Credentials.Password)
		}
		b.client = mqtt.NewClient(opts)
		if err := Acknowledged(b.client.Connect()); err != nil {
			b.Close()
			return err
		}
		if err := Acknowledged(b.client.Publish(b.Status, 1, true, `{"state":"online","scope":"publisher"}`)); err != nil {
			b.Close()
			return err
		}
		fmt.Fprintln(os.Stderr, "MQTT_CONNECTED", b.Address)
	}
	if err := Acknowledged(b.client.Publish(b.Topic, 1, false, p)); err != nil {
		b.Close()
		return err
	}
	return nil
}
