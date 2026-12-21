// Package transport defines the opt-in TLS policy shared by all runtime clients.
package transport

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

func required(key string) (bool, error) {
	switch os.Getenv(key) {
	case "", "no":
		return false, nil
	case "yes":
		return true, nil
	default:
		return false, errors.New(key + " must be yes or no")
	}
}

func roots(path string) (*x509.CertPool, error) {
	if !filepath.IsAbs(path) {
		return nil, errors.New("TLS CA file requires an absolute path")
	}
	pem, err := os.ReadFile(path)
	if err != nil {
		return nil, errors.New("TLS CA file unreadable")
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(pem) {
		return nil, errors.New("TLS CA file contains no usable certificates")
	}
	return pool, nil
}

// MQTTConfig accepts exactly tcp:// or ssl:// with a host and numeric port.
// TLS never falls back to plaintext or system trust; it verifies the URL host.
// Re-read files on each new connection so a supervised atomic replacement of
// the trust bundle takes effect on reconnect. Existing sessions are unchanged.
func MQTTConfig(address string) (*tls.Config, error) {
	require, err := required("VATIOLENS_MQTT_REQUIRE_TLS")
	if err != nil {
		return nil, err
	}
	u, err := url.Parse(address)
	if err != nil || u.Hostname() == "" || strings.ContainsAny(u.Hostname(), ",/\\ \t\n") || u.User != nil || u.Path != "" || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || u.Opaque != "" || (u.Scheme != "tcp" && u.Scheme != "ssl") {
		return nil, errors.New("invalid MQTT URL (expected tcp:// or ssl:// with host and port)")
	}
	port, err := strconv.ParseUint(u.Port(), 10, 16)
	if err != nil || port == 0 {
		return nil, errors.New("invalid MQTT port")
	}
	ca, cert, key := os.Getenv("VATIOLENS_MQTT_CA_FILE"), os.Getenv("VATIOLENS_MQTT_CERT_FILE"), os.Getenv("VATIOLENS_MQTT_KEY_FILE")
	if u.Scheme == "tcp" {
		if require || ca != "" || cert != "" || key != "" {
			return nil, errors.New("MQTT plaintext forbidden by TLS configuration")
		}
		return nil, nil
	}
	pool, err := roots(ca)
	if err != nil {
		return nil, err
	}
	cfg := &tls.Config{MinVersion: tls.VersionTLS12, RootCAs: pool, ServerName: u.Hostname()}
	if (cert == "") != (key == "") {
		return nil, errors.New("MQTT TLS client certificate and key must be configured together")
	}
	if cert != "" {
		if !filepath.IsAbs(cert) || !filepath.IsAbs(key) {
			return nil, errors.New("MQTT TLS client files require absolute paths")
		}
		pair, err := tls.LoadX509KeyPair(cert, key)
		if err != nil {
			return nil, errors.New("MQTT TLS client certificate/key invalid or unreadable")
		}
		cfg.Certificates = []tls.Certificate{pair}
	}
	return cfg, nil
}

// ValidateSQL preserves legacy configurations unless strict mode is explicitly
// enabled. Strict mode accepts only a single PostgreSQL URL with an explicit
// verify-full policy and CA, not a DSN that could override host or TLS options.
// lib/pq performs the actual TLS handshake and hostname verification.
func ValidateSQL(address string) error {
	require, err := required("VATIOLENS_SQL_REQUIRE_TLS")
	if err != nil || !require {
		return err
	}
	u, err := url.Parse(address)
	if err != nil || (u.Scheme != "postgres" && u.Scheme != "postgresql") || u.Hostname() == "" || strings.ContainsAny(u.Hostname(), ",/\\ \t\n") || u.User == nil || u.User.Username() == "" || u.Path == "" || u.Path == "/" || u.Fragment != "" || u.Opaque != "" {
		return errors.New("strict SQL requires a PostgreSQL URL with host, user and database")
	}
	port, err := strconv.ParseUint(u.Port(), 10, 16)
	if err != nil || port == 0 {
		return errors.New("strict SQL requires an explicit numeric port")
	}
	q, err := url.ParseQuery(u.RawQuery)
	if err != nil {
		return errors.New("invalid strict SQL URL options")
	}
	for k, v := range q {
		switch k {
		case "sslmode", "sslrootcert", "connect_timeout", "application_name":
		default:
			return errors.New("unsupported strict SQL URL option")
		}
		if len(v) != 1 {
			return errors.New("duplicate strict SQL URL option")
		}
	}
	if q.Get("sslmode") != "verify-full" {
		return errors.New("strict SQL requires sslmode=verify-full")
	}
	// Disallow external libpq settings that could select another endpoint or TLS identity.
	for _, k := range []string{"PGSERVICE", "PGSERVICEFILE", "PGHOSTADDR", "PGSSLMODE", "PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGREQUIRESSL", "PGSSLNEGOTIATION", "PGSSLSNI", "PGGSSENCMODE"} {
		if os.Getenv(k) != "" {
			return errors.New("strict SQL disallows external transport overrides")
		}
	}
	_, err = roots(q.Get("sslrootcert"))
	return err
}
