package publisher

import (
	"errors"
	"os"
	"strings"
)

// Credentials are optional for backwards compatibility with the reference broker.
// A partial pair is always rejected; no credentials appear in CLI arguments.
type Credentials struct{ User, Password string }

func LoadCredentials() (Credentials, error) {
	user, password := os.Getenv("VATIOLENS_MQTT_USER"), os.Getenv("VATIOLENS_MQTT_PASSWORD")
	if (user == "") != (password == "") || (user != "" && strings.TrimSpace(user) == "") {
		return Credentials{}, errors.New("MQTT credentials require a nonempty VATIOLENS_MQTT_USER and VATIOLENS_MQTT_PASSWORD pair")
	}
	return Credentials{User: user, Password: password}, nil
}
