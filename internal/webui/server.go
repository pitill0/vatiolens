package webui

import (
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"embed"
	"encoding/json"
	"io/fs"
	"net/http"
	"net/url"
	"sync"
	"time"
	_ "time/tzdata"
)

//go:embed static/*
var assets embed.FS

type cache struct {
	mu  sync.Mutex
	at  time.Time
	v   any
	err error
}

func (c *cache) load(ttl time.Duration, fetch func(context.Context) (any, error)) (any, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if time.Since(c.at) < ttl {
		return c.v, c.err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	c.v, c.err = fetch(ctx)
	c.at = time.Now()
	return c.v, c.err
}

type Server struct {
	c             Config
	zone          *time.Location
	slots         chan struct{}
	latest, daily cache
	hist          map[string]*cache
	static        fs.FS
}

func New(c Config) (*Server, error) {
	if e := c.Policy.Validate(); e != nil {
		return nil, e
	}
	zone, e := time.LoadLocation("Europe/Madrid")
	if e != nil {
		return nil, e
	}
	files, e := fs.Sub(assets, "static")
	if e != nil {
		return nil, e
	}
	return &Server{c: c, zone: zone, slots: make(chan struct{}, 24), hist: map[string]*cache{"1": {}, "24": {}, "168": {}}, static: files}, nil
}
func writeJSON(w http.ResponseWriter, status int, v any) {
	b, e := json.Marshal(v)
	if e != nil {
		http.Error(w, "response error", 500)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_, _ = w.Write(b)
}
func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Cache-Control", "no-store, private")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("Cross-Origin-Resource-Policy", "same-origin")
	h.Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
	if r.Method != http.MethodGet {
		h.Set("Allow", "GET")
		http.Error(w, "method not allowed", 405)
		return
	}
	if site := r.Header.Get("Sec-Fetch-Site"); site != "" && site != "same-origin" && site != "none" {
		http.Error(w, "cross-origin request", 403)
		return
	}
	if r.Header.Get("Origin") != "" {
		http.Error(w, "origin header not permitted", 403)
		return
	}
	u, p, ok := r.BasicAuth()
	hash := sha256.Sum256([]byte(p))
	uh := sha256.Sum256([]byte(u))
	expected := sha256.Sum256([]byte(s.c.User))
	if !ok || subtle.ConstantTimeCompare(hash[:], s.c.PasswordHash[:])&subtle.ConstantTimeCompare(uh[:], expected[:]) != 1 {
		h.Set("WWW-Authenticate", `Basic realm="VatioLens", charset="UTF-8"`)
		http.Error(w, "authentication required", 401)
		return
	}
	select {
	case s.slots <- struct{}{}:
		defer func() { <-s.slots }()
	default:
		http.Error(w, "busy", 503)
		return
	}
	if r.URL.Path != "/api/history" && r.URL.RawQuery != "" {
		http.Error(w, "unexpected query", 400)
		return
	}
	var v any
	var e error
	switch r.URL.Path {
	case "/api/live":
		var x any
		x, e = s.latest.load(5*time.Second, s.fetchLatest)
		if e == nil {
			v, e = s.projection(x.(latest))
		}
	case "/api/history":
		q, err := url.ParseQuery(r.URL.RawQuery)
		if err != nil {
			http.Error(w, "invalid query", 400)
			return
		}
		if len(q) != 1 || len(q["hours"]) != 1 {
			http.Error(w, "invalid range", 400)
			return
		}
		key := q.Get("hours")
		c, ok := s.hist[key]
		if !ok {
			http.Error(w, "invalid range", 400)
			return
		}
		hours := map[string]int{"1": 1, "24": 24, "168": 168}[key]
		v, e = c.load(60*time.Second, func(ctx context.Context) (any, error) { return s.fetchHistory(ctx, hours) })
	case "/api/daily":
		v, e = s.daily.load(60*time.Second, s.fetchDaily)
	case "/", "/app.js", "/style.css", "/vatiolens-logo.png", "/vatiolens-logo-light.png", "/favicon.png":
		name := r.URL.Path[1:]
		if name == "" {
			name = "index.html"
		}
		b, err := fs.ReadFile(s.static, name)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		h.Set("Content-Type", map[string]string{"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8", "style.css": "text/css; charset=utf-8", "vatiolens-logo.png": "image/png", "vatiolens-logo-light.png": "image/png", "favicon.png": "image/png"}[name])
		_, _ = w.Write(b)
		return
	default:
		http.NotFound(w, r)
		return
	}
	if e != nil {
		writeJSON(w, 502, map[string]string{"error": "data unavailable"})
		return
	}
	writeJSON(w, 200, v)
}
