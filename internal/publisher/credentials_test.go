package publisher

import (
	"os"
	"testing"
)

func TestLoadCredentials(t *testing.T) {
	for _, c := range []struct {
		user, password string
		valid          bool
	}{
		{"", "", true}, {"edge", "secret with spaces", true}, {"edge", "", false}, {"", "secret", false}, {" ", "secret", false},
	} {
		t.Setenv("VATIOLENS_MQTT_USER", c.user)
		t.Setenv("VATIOLENS_MQTT_PASSWORD", c.password)
		got, err := LoadCredentials()
		if (err == nil) != c.valid {
			t.Fatal("credential pair validation failed")
		}
		if err == nil && (got.User != c.user || got.Password != c.password) {
			t.Fatal("credential pair changed")
		}
	}
}

// Explicit isolated runtime test. It exercises the common publisher used by both collectors.
func TestAuthenticatedBrokerIntegration(t *testing.T) {
	addr := os.Getenv("VATIOLENS_EDGE_TEST_BROKER")
	if addr == "" {
		t.Skip("no isolated broker")
	}
	c, err := LoadCredentials()
	if err != nil || c.User == "" {
		t.Fatal("test credentials absent")
	}
	topic := os.Getenv("VATIOLENS_EDGE_TEST_TOPIC")
	status := os.Getenv("VATIOLENS_EDGE_TEST_STATUS")
	payload := os.Getenv("VATIOLENS_EDGE_TEST_PAYLOAD")
	if topic == "" || status == "" || payload == "" {
		t.Fatal("missing fixture")
	}
	bad := Broker{Address: addr, ClientID: "edge-auth-negative", Topic: topic, Status: status, Credentials: Credentials{User: c.User, Password: c.Password + "-wrong"}}
	if err = bad.Send([]byte(payload)); err == nil {
		bad.Close()
		t.Fatal("invalid credentials accepted")
	}
	bad.Close()
	good := Broker{Address: addr, ClientID: "edge-auth-positive", Topic: topic, Status: status, Credentials: c}
	defer good.Close()
	if err = good.Send([]byte(payload)); err != nil {
		t.Fatal("authenticated publish failed")
	}
}
