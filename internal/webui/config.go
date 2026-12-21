package webui

import (
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
	"vatiolens/internal/energy"
)

var sourceID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`)

type Config struct {
	Listen, TLSCert, TLSKey string
	API                     *url.URL
	Client                  *http.Client
	JWT                     []byte
	User                    string
	PasswordHash            [32]byte
	Policy                  energy.Policy
}

func secret(path string, min int) ([]byte, error) {
	if path == "" {
		return nil, errors.New("secret file required")
	}
	f, e := os.Open(path)
	if e != nil {
		return nil, errors.New("cannot open secret file")
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Size() > 4096 || st.Mode().Perm()&0007 != 0 || st.Mode().Perm()&0020 != 0 {
		return nil, errors.New("secret file must be regular, bounded and private")
	}
	b, e := io.ReadAll(io.LimitReader(f, 4097))
	if e != nil {
		return nil, errors.New("cannot read secret file")
	}
	b = []byte(strings.TrimRight(string(b), "\r\n"))
	if len(b) < min || len(b) > 4096 || strings.ContainsAny(string(b), "\r\n\x00") {
		return nil, errors.New("invalid secret length or content")
	}
	return b, nil
}
func LoadConfig() (Config, error) {
	var c Config
	env := func(k, d string) string {
		if x := os.Getenv(k); x != "" {
			return x
		}
		return d
	}
	boolEnv := func(k string) (bool, error) { return strconv.ParseBool(env(k, "false")) }
	c.Listen = env("VATIOLENS_WEB_LISTEN", "127.0.0.1:8080")
	c.TLSCert = os.Getenv("VATIOLENS_WEB_TLS_CERT")
	c.TLSKey = os.Getenv("VATIOLENS_WEB_TLS_KEY")
	local, e := boolEnv("VATIOLENS_WEB_ALLOW_HTTP")
	if e != nil {
		return c, e
	}
	h, _, e := net.SplitHostPort(c.Listen)
	if e != nil || h == "" {
		return c, errors.New("explicit listen address required")
	}
	if (c.TLSCert == "") != (c.TLSKey == "") {
		return c, errors.New("both TLS files required")
	}
	if c.TLSCert == "" && !local {
		return c, errors.New("TLS required unless private HTTP explicitly enabled")
	}
	c.API, e = url.Parse(os.Getenv("VATIOLENS_WEB_API_URL"))
	if e != nil || c.API.Hostname() == "" || c.API.User != nil || c.API.RawQuery != "" || c.API.Fragment != "" || (c.API.Path != "" && c.API.Path != "/") || c.API.Opaque != "" || c.API.ForceQuery {
		return c, errors.New("invalid API origin")
	}
	plain, e := boolEnv("VATIOLENS_WEB_ALLOW_API_HTTP")
	if e != nil {
		return c, e
	}
	if c.API.Scheme != "https" && !(plain && c.API.Scheme == "http") {
		return c, errors.New("upstream HTTPS required unless private HTTP explicitly enabled")
	}
	c.JWT, e = secret(os.Getenv("VATIOLENS_WEB_JWT_FILE"), 32)
	if e != nil {
		return c, e
	}
	pw, e := secret(os.Getenv("VATIOLENS_WEB_PASSWORD_FILE"), 16)
	if e != nil {
		return c, e
	}
	c.PasswordHash = sha256.Sum256(pw)
	if string(pw) == string(c.JWT) {
		return c, errors.New("separate browser password and JWT secret required")
	}
	c.User = env("VATIOLENS_WEB_USER", "viewer")
	if !sourceID.MatchString(c.User) {
		return c, errors.New("invalid web user")
	}
	c.Policy.GridSource = os.Getenv("VATIOLENS_WEB_GRID_SOURCE")
	c.Policy.InverterSource = os.Getenv("VATIOLENS_WEB_INVERTER_SOURCE")
	if !sourceID.MatchString(c.Policy.GridSource) || !sourceID.MatchString(c.Policy.InverterSource) {
		return c, errors.New("explicit valid source IDs required")
	}
	for _, x := range []struct {
		k, d string
		p    *time.Duration
	}{{"GRID_MAX_AGE", "30s", &c.Policy.GridMaxAge}, {"INVERTER_MAX_AGE", "120s", &c.Policy.InverterMaxAge}, {"MAX_PAIR_SKEW", "45s", &c.Policy.MaxPairSkew}} {
		*x.p, e = time.ParseDuration(env("VATIOLENS_WEB_"+x.k, x.d))
		if e != nil || *x.p > time.Hour {
			return c, fmt.Errorf("invalid %s", x.k)
		}
	}
	c.Policy.DeadbandW, e = strconv.ParseFloat(env("VATIOLENS_WEB_DEADBAND_W", "50"), 64)
	if e != nil {
		return c, e
	}
	c.Policy.CandidateDirections, e = boolEnv("VATIOLENS_WEB_CANDIDATE_DIRECTIONS")
	if e != nil {
		return c, e
	}
	if e = c.Policy.Validate(); e != nil {
		return c, e
	}
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.Proxy = nil
	tr.MaxConnsPerHost = 4
	tr.MaxIdleConnsPerHost = 4
	tr.TLSClientConfig = &tls.Config{MinVersion: tls.VersionTLS12}
	if path := os.Getenv("VATIOLENS_WEB_API_CA"); path != "" {
		pem, e := os.ReadFile(path)
		if e != nil {
			return c, errors.New("cannot read API CA")
		}
		pool := x509.NewCertPool()
		if !pool.AppendCertsFromPEM(pem) {
			return c, errors.New("invalid API CA")
		}
		tr.TLSClientConfig.RootCAs = pool
	}
	c.Client = &http.Client{Transport: tr, Timeout: 7 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	return c, nil
}
