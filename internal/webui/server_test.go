package webui

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
	"vatiolens/internal/energy"
)

const pw = "test-browser-password-not-production"
const jwt = "test-upstream-secret-not-production"

func fixture(t *testing.T, mode string) (*Server, *atomic.Int32) {
	t.Helper()
	var calls atomic.Int32
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		parts := strings.Split(strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer "), ".")
		if len(parts) != 3 {
			t.Error("missing token")
			w.WriteHeader(401)
			return
		}
		mac := hmac.New(sha256.New, []byte(jwt))
		mac.Write([]byte(parts[0] + "." + parts[1]))
		if base64.RawURLEncoding.EncodeToString(mac.Sum(nil)) != parts[2] {
			t.Error("invalid JWT")
		}
		b, _ := base64.RawURLEncoding.DecodeString(parts[1])
		var claims struct {
			Role, Aud string
			Exp       int64
		}
		_ = json.Unmarshal(b, &claims)
		if claims.Role != "vatiolens_api_reader" || claims.Aud != "vatiolens-api" || claims.Exp <= time.Now().Unix() || claims.Exp > time.Now().Add(time.Hour).Unix() {
			t.Error("invalid claims")
		}
		now := time.Now().UTC().Add(-time.Second)
		if mode == "stale" {
			now = now.Add(-time.Hour)
		}
		ts := now.Format(time.RFC3339Nano)
		source := "grid-test"
		if r.URL.Path == "/inverter_latest" {
			source = "inv-test"
		}
		if r.URL.Path == "/grid_latest" && mode == "wrong" {
			source = "other"
		}
		if r.URL.Path == "/grid_latest" && mode == "failed" {
			w.WriteHeader(503)
			return
		}
		if r.URL.Path == "/grid_latest" || r.URL.Path == "/inverter_latest" {
			if r.URL.Query().Get("limit") != "1" {
				t.Error("unbounded")
			}
			if r.URL.Path == "/grid_latest" && r.URL.Query().Get("source_id") != "eq.grid-test" {
				t.Error("source filter")
			}
			if r.URL.Path == "/inverter_latest" && r.URL.Query().Get("source_id") != "eq.inv-test" {
				t.Error("source filter")
			}
		}
		common := fmt.Sprintf(`"source_id":%q,"observed_at":%q,"received_at":%q,"observed_ns":"1760000000000000001","sign_convention":"unverified"`, source, ts, ts)
		switch r.URL.Path {
		case "/grid_latest":
			fmt.Fprintf(w, `[{%s,"quality":"valid","power_mean_w":123,"coverage_fraction":1,"discontinuities":0}]`, common)
		case "/inverter_latest":
			fmt.Fprintf(w, `[{%s,"quality":"experimental","correlation":"candidate-only","acquisition_mode":"cooperative-live","grid_w":123,"battery_w":-250,"pv1_w":100,"pv2_w":200,"load_w":173,"battery_soc_pct":76}]`, common)
		case "/rpc/grid_buckets", "/rpc/inverter_buckets":
			q := r.URL.Query()
			if q.Get("p_source") == "" || q.Get("p_from") == "" || q.Get("p_to") == "" || q.Get("p_bucket_seconds") == "" {
				t.Error("missing bucket bounds")
			}
			fmt.Fprint(w, `[]`)
		case "/rpc/inverter_daily":
			if r.URL.Query().Get("p_source") != "inv-test" {
				t.Error("source")
			}
			fmt.Fprint(w, `[]`)
		default:
			t.Error("unexpected upstream route")
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(up.Close)
	u, _ := url.Parse(up.URL)
	s, e := New(Config{API: u, Client: up.Client(), JWT: []byte(jwt), User: "viewer", PasswordHash: sha256.Sum256([]byte(pw)), Policy: energy.Policy{GridSource: "grid-test", InverterSource: "inv-test", GridMaxAge: 30 * time.Second, InverterMaxAge: 120 * time.Second, MaxPairSkew: 45 * time.Second, DeadbandW: 50, CandidateDirections: mode != "disabled"}})
	if e != nil {
		t.Fatal(e)
	}
	return s, &calls
}
func request(s *Server, method, path string, auth bool, site string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, nil)
	if auth {
		r.SetBasicAuth("viewer", pw)
	}
	if site != "" {
		r.Header.Set("Sec-Fetch-Site", site)
	}
	w := httptest.NewRecorder()
	s.ServeHTTP(w, r)
	return w
}
func TestSecurityAndRoutes(t *testing.T) {
	s, c := fixture(t, "")
	for _, x := range []struct {
		method, path string
		auth         bool
		site         string
		code         int
	}{{"GET", "/", false, "", 401}, {"GET", "/app.js", false, "", 401}, {"POST", "/api/live", true, "", 405}, {"GET", "/api/live", true, "cross-site", 403}, {"GET", "/api/history?hours=1000", true, "", 400}, {"GET", "/api/history?hours=1&hours=24", true, "", 400}, {"GET", "/api/history?hours=1&url=x", true, "", 400}, {"GET", "/api/history?hours=1;bad", true, "", 400}, {"GET", "/api/live?source=other", true, "", 400}, {"GET", "/rpc/grid_buckets", true, "", 404}} {
		w := request(s, x.method, x.path, x.auth, x.site)
		if w.Code != x.code {
			t.Fatalf("%s got %d", x.path, w.Code)
		}
	}
	if c.Load() != 0 {
		t.Fatal("unauthorized upstream fetch")
	}
	for _, p := range []string{"/", "/app.js", "/style.css", "/api/history?hours=168", "/api/daily"} {
		w := request(s, "GET", p, true, "")
		if w.Code != 200 || strings.Contains(w.Body.String(), jwt) || w.Header().Get("Cache-Control") != "no-store, private" || w.Header().Get("Content-Security-Policy") == "" {
			t.Fatalf("bad response %s", p)
		}
	}
}
func TestBrandAsset(t *testing.T) {
	s, c := fixture(t, "")
	for _, x := range []struct {
		path string
		auth bool
		code int
	}{
		{"/vatiolens-logo.png", false, 401},
		{"/vatiolens-logo-light.png", false, 401},
		{"/vatiolens-logo-light.png?x=1", true, 400},
		{"/favicon.png", false, 401},
		{"/favicon.png?x=1", true, 400},
		{"/vatiolens-logo.png?x=1", true, 400},
		{"/not-an-asset.png", true, 404},
	} {
		if w := request(s, "GET", x.path, x.auth, ""); w.Code != x.code {
			t.Fatalf("%s: %d", x.path, w.Code)
		}
	}
	for _, path := range []string{"/vatiolens-logo.png", "/vatiolens-logo-light.png"} {
		w := request(s, "GET", path, true, "")
		if w.Code != 200 || w.Header().Get("Content-Type") != "image/png" ||
			!strings.HasPrefix(w.Body.String(), "\x89PNG\r\n\x1a\n") ||
			w.Header().Get("Cache-Control") != "no-store, private" ||
			w.Header().Get("X-Content-Type-Options") != "nosniff" {
			t.Fatalf("invalid brand asset response: %s", path)
		}
	}
	if w := request(s, "GET", "/", true, ""); !strings.Contains(w.Body.String(), `src="/vatiolens-logo.png" alt="VatioLens"`) {
		t.Fatal("missing accessible brand image")
	}
	if w := request(s, "GET", "/favicon.png", true, ""); w.Code != 200 || w.Header().Get("Content-Type") != "image/png" || !strings.HasPrefix(w.Body.String(), "\x89PNG\r\n\x1a\n") {
		t.Fatal("invalid favicon response")
	}
	if w := request(s, "GET", "/", true, ""); !strings.Contains(w.Body.String(), `href="/favicon.png"`) {
		t.Fatal("missing favicon link")
	}
	if c.Load() != 0 {
		t.Fatal("brand asset fetched upstream")
	}
}
func TestProjection(t *testing.T) {
	for _, mode := range []string{"", "stale", "wrong", "failed", "disabled"} {
		t.Run(mode, func(t *testing.T) {
			s, _ := fixture(t, mode)
			w := request(s, "GET", "/api/live", true, "")
			if w.Code != 200 {
				t.Fatal(w.Code)
			}
			var v struct {
				Energy   energy.Snapshot
				Combined bool `json:"combined_flow"`
				Latest   latest
			}
			if e := json.Unmarshal(w.Body.Bytes(), &v); e != nil {
				t.Fatal(e)
			}
			if v.Combined != (mode == "") {
				t.Fatalf("combined=%v mode=%s", v.Combined, mode)
			}
			if mode == "" && (v.Energy.Grid.Direction != "import" || v.Energy.Battery.Direction != "charge" || v.Latest.Grid.ObservedNS != "1760000000000000001") {
				t.Fatal(w.Body.String())
			}
			if mode == "wrong" || mode == "failed" {
				if v.Energy.Grid.Raw != nil || v.Latest.Inverter == nil {
					t.Fatal("wrong source or partial response")
				}
			}
			if mode == "stale" && v.Energy.Grid.Freshness != "stale" {
				t.Fatal("stale")
			}
		})
	}
}
func TestSingleFlight(t *testing.T) {
	s, c := fixture(t, "")
	var wg sync.WaitGroup
	for range 12 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if w := request(s, "GET", "/api/live", true, ""); w.Code != 200 {
				t.Error(w.Code)
			}
		}()
	}
	wg.Wait()
	if c.Load() != 2 {
		t.Fatalf("upstream fanout %d", c.Load())
	}
}
