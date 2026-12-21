package transport

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"testing"
	"time"
)

type authority struct {
	cert *x509.Certificate
	key  *ecdsa.PrivateKey
	pem  []byte
}

func issue(t *testing.T, parent *authority, role string, expired bool) (authority, tls.Certificate) {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	serial, err := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 120))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Now()
	tpl := &x509.Certificate{SerialNumber: serial, Subject: pkix.Name{CommonName: role}, NotBefore: now.Add(-time.Hour), NotAfter: now.Add(time.Hour), BasicConstraintsValid: true, KeyUsage: x509.KeyUsageDigitalSignature}
	if expired {
		tpl.NotBefore = now.Add(-2 * time.Hour)
		tpl.NotAfter = now.Add(-time.Hour)
	}
	signer, issuer := key, tpl
	if parent == nil {
		tpl.IsCA = true
		tpl.KeyUsage |= x509.KeyUsageCertSign
	} else {
		signer, issuer = parent.key, parent.cert
	}
	if role == "server" {
		tpl.DNSNames = []string{"broker.test"}
		tpl.IPAddresses = []net.IP{net.ParseIP("127.0.0.1")}
		tpl.ExtKeyUsage = []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}
	}
	if role == "client" {
		tpl.ExtKeyUsage = []x509.ExtKeyUsage{x509.ExtKeyUsageClientAuth}
	}
	der, err := x509.CreateCertificate(rand.Reader, tpl, issuer, &key.PublicKey, signer)
	if err != nil {
		t.Fatal(err)
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		t.Fatal(err)
	}
	return authority{cert, key, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})}, tls.Certificate{Certificate: [][]byte{der}, PrivateKey: key}
}
func put(t *testing.T, path string, data []byte) {
	t.Helper()
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
}
func clean(t *testing.T) {
	t.Helper()
	for _, k := range []string{"VATIOLENS_MQTT_REQUIRE_TLS", "VATIOLENS_MQTT_CA_FILE", "VATIOLENS_MQTT_CERT_FILE", "VATIOLENS_MQTT_KEY_FILE", "VATIOLENS_SQL_REQUIRE_TLS", "PGSERVICE", "PGSERVICEFILE", "PGHOSTADDR", "PGSSLMODE", "PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGREQUIRESSL", "PGSSLNEGOTIATION", "PGSSLSNI", "PGGSSENCMODE"} {
		t.Setenv(k, "")
	}
}
func handshake(t *testing.T, client, server *tls.Config, pass bool) {
	t.Helper()
	a, b := net.Pipe()
	defer a.Close()
	defer b.Close()
	deadline := time.Now().Add(2 * time.Second)
	_ = a.SetDeadline(deadline)
	_ = b.SetDeadline(deadline)
	result := make(chan error, 1)
	go func() { e := tls.Server(b, server).Handshake(); _ = b.Close(); result <- e }()
	e := tls.Client(a, client).Handshake()
	_ = a.Close()
	se := <-result
	if (e == nil && se == nil) != pass {
		t.Fatalf("handshake expected %v, client=%v server=%v", pass, e, se)
	}
}
func TestMQTTPolicy(t *testing.T) {
	clean(t)
	if c, e := MQTTConfig("tcp://127.0.0.1:1883"); e != nil || c != nil {
		t.Fatal("legacy tcp", e)
	}
	for _, u := range []string{"ssl://broker.test:8883", "tls://broker.test:8883", "tcp://broker.test", "tcp://broker.test:0", "tcp://broker.test:65536", "tcp://u:p@broker.test:1883", "tcp://broker.test:1883?", "tcp://broker.test:1883/path", "tcp://broker.test:1883#x"} {
		if _, e := MQTTConfig(u); e == nil {
			t.Errorf("accepted %s", u)
		}
	}
	t.Setenv("VATIOLENS_MQTT_REQUIRE_TLS", "yes")
	if _, e := MQTTConfig("tcp://broker.test:1883"); e == nil {
		t.Fatal("downgrade")
	}
	t.Setenv("VATIOLENS_MQTT_REQUIRE_TLS", "maybe")
	if _, e := MQTTConfig("tcp://broker.test:1883"); e == nil {
		t.Fatal("invalid flag")
	}
	t.Setenv("VATIOLENS_MQTT_REQUIRE_TLS", "no")
	t.Setenv("VATIOLENS_MQTT_CA_FILE", "/missing-vatiolens-ca")
	if _, e := MQTTConfig("tcp://broker.test:1883"); e == nil {
		t.Fatal("ignored TLS configuration")
	}
	if _, e := MQTTConfig("ssl://broker.test:8883"); e == nil {
		t.Fatal("missing CA accepted")
	}
	path := filepath.Join(t.TempDir(), "ca.pem")
	put(t, path, []byte("invalid pem"))
	t.Setenv("VATIOLENS_MQTT_CA_FILE", path)
	if _, e := MQTTConfig("ssl://broker.test:8883"); e == nil {
		t.Fatal("invalid CA accepted")
	}
}
func TestMQTTHandshakeAndRotation(t *testing.T) {
	clean(t)
	dir := t.TempDir()
	ca := filepath.Join(dir, "ca.pem")
	old, _ := issue(t, nil, "old-ca", false)
	next, _ := issue(t, nil, "new-ca", false)
	_, oldServer := issue(t, &old, "server", false)
	_, newServer := issue(t, &next, "server", false)
	_, expired := issue(t, &old, "server", true)
	put(t, ca, old.pem)
	t.Setenv("VATIOLENS_MQTT_REQUIRE_TLS", "yes")
	t.Setenv("VATIOLENS_MQTT_CA_FILE", ca)
	cfg := func(host string) *tls.Config {
		t.Helper()
		c, e := MQTTConfig("ssl://" + host + ":8883")
		if e != nil {
			t.Fatal(e)
		}
		if c.InsecureSkipVerify || c.MinVersion != tls.VersionTLS12 {
			t.Fatal("unsafe policy")
		}
		return c
	}
	srv := func(c tls.Certificate) *tls.Config {
		return &tls.Config{Certificates: []tls.Certificate{c}, MinVersion: tls.VersionTLS12}
	}
	handshake(t, cfg("broker.test"), srv(oldServer), true)
	handshake(t, cfg("127.0.0.1"), srv(oldServer), true)
	handshake(t, cfg("wrong.test"), srv(oldServer), false)
	handshake(t, cfg("broker.test"), srv(expired), false)
	handshake(t, cfg("broker.test"), srv(newServer), false)
	legacy := srv(oldServer)
	legacy.MinVersion = tls.VersionTLS10
	legacy.MaxVersion = tls.VersionTLS11
	handshake(t, cfg("broker.test"), legacy, false)
	// Atomic replacement, overlap, then remove the retired CA. No live sessions are modified.
	rotate := func(data []byte) {
		put(t, ca+".new", data)
		if e := os.Rename(ca+".new", ca); e != nil {
			t.Fatal(e)
		}
	}
	rotate(append(append([]byte{}, old.pem...), next.pem...))
	handshake(t, cfg("broker.test"), srv(oldServer), true)
	handshake(t, cfg("broker.test"), srv(newServer), true)
	rotate(next.pem)
	handshake(t, cfg("broker.test"), srv(newServer), true)
	handshake(t, cfg("broker.test"), srv(oldServer), false)
	// Explicit client identity; no automatic client certificate selection from the host.
	client, _ := issue(t, &next, "client", false)
	certPath, keyPath := filepath.Join(dir, "client.pem"), filepath.Join(dir, "client.key")
	put(t, certPath, client.pem)
	keyDER, e := x509.MarshalECPrivateKey(client.key)
	if e != nil {
		t.Fatal(e)
	}
	put(t, keyPath, pem.EncodeToMemory(&pem.Block{Type: "EC PRIVATE KEY", Bytes: keyDER}))
	mutual := srv(newServer)
	mutual.ClientAuth = tls.RequireAndVerifyClientCert
	mutual.ClientCAs = x509.NewCertPool()
	mutual.ClientCAs.AddCert(next.cert)
	handshake(t, cfg("broker.test"), mutual, false)
	t.Setenv("VATIOLENS_MQTT_CERT_FILE", certPath)
	if _, e := MQTTConfig("ssl://broker.test:8883"); e == nil {
		t.Fatal("partial identity")
	}
	t.Setenv("VATIOLENS_MQTT_KEY_FILE", keyPath)
	handshake(t, cfg("broker.test"), mutual, true)
	put(t, keyPath, []byte("bad key"))
	if _, e := MQTTConfig("ssl://broker.test:8883"); e == nil {
		t.Fatal("bad key accepted")
	}
}
func TestSQLPolicy(t *testing.T) {
	clean(t)
	if e := ValidateSQL("host=legacy sslmode=disable"); e != nil {
		t.Fatal(e)
	}
	t.Setenv("VATIOLENS_SQL_REQUIRE_TLS", "yes")
	root, _ := issue(t, nil, "ca", false)
	path := filepath.Join(t.TempDir(), "ca.pem")
	put(t, path, root.pem)
	base := "postgresql://writer:fake@db.test:5432/vatiolens?"
	query := "sslmode=verify-full&sslrootcert=" + url.QueryEscape(path)
	if e := ValidateSQL(base + query + "&connect_timeout=5&application_name=ingestor"); e != nil {
		t.Fatal(e)
	}
	for _, s := range []string{"host=db sslmode=verify-full", base + "sslmode=disable", base + "sslmode=require", base + "sslmode=verify-ca", base + "sslmode=verify-full", base + query + "&sslmode=disable", base + query + "&host=evil", base + query + "&service=other", base + query + "&sslkey=/tmp/key", base + "sslmode=verify-full&sslrootcert=relative.pem", "postgresql://writer@db.test,other:5432/vatiolens?" + query, "postgresql://writer@db.test/vatiolens?" + query} {
		if e := ValidateSQL(s); e == nil {
			t.Errorf("accepted unsafe strict SQL URL: %s", s)
		}
	}
	t.Setenv("PGSSLMODE", "disable")
	if e := ValidateSQL(base + query); e == nil {
		t.Fatal("environment override accepted")
	}
	t.Setenv("PGSSLMODE", "")
	put(t, path, []byte("bad CA"))
	if e := ValidateSQL(base + query); e == nil {
		t.Fatal("bad CA accepted")
	}
}
