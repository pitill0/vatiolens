package webui

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"time"
	"vatiolens/internal/energy"
)

const maxBody = 2 << 20

var errAPI = errors.New("upstream unavailable or invalid response")

func token(key []byte, now time.Time) string {
	enc := base64.RawURLEncoding.EncodeToString
	h := enc([]byte(`{"alg":"HS256","typ":"JWT"}`))
	b, _ := json.Marshal(map[string]any{"role": "vatiolens_api_reader", "aud": "vatiolens-api", "exp": now.Add(5 * time.Minute).Unix()})
	msg := h + "." + enc(b)
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(msg))
	return msg + "." + enc(mac.Sum(nil))
}
func (s *Server) get(ctx context.Context, path string, q url.Values, dst any) error {
	u := *s.c.API
	u.Path = path
	u.RawPath = ""
	u.RawQuery = q.Encode()
	r, e := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
	if e != nil {
		return errAPI
	}
	r.Header.Set("Authorization", "Bearer "+token(s.c.JWT, time.Now()))
	r.Header.Set("Accept", "application/json")
	resp, e := s.c.Client.Do(r)
	if e != nil {
		return errAPI
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return errAPI
	}
	b, e := io.ReadAll(io.LimitReader(resp.Body, maxBody+1))
	if e != nil || len(b) > maxBody || json.Unmarshal(b, dst) != nil {
		return errAPI
	}
	return nil
}

type meta struct {
	Source     string    `json:"source_id"`
	ObservedAt time.Time `json:"observed_at"`
	ObservedNS string    `json:"observed_ns"`
	ReceivedAt time.Time `json:"received_at"`
	Quality    string    `json:"quality"`
	Sign       string    `json:"sign_convention"`
}
type gridDTO struct {
	meta
	Power           *float64 `json:"power_mean_w"`
	Coverage        *float64 `json:"coverage_fraction"`
	Discontinuities *int     `json:"discontinuities"`
}
type inverterDTO struct {
	meta
	Correlation string   `json:"correlation"`
	Mode        string   `json:"acquisition_mode"`
	Grid        *float64 `json:"grid_w"`
	Battery     *float64 `json:"battery_w"`
	PV1         *float64 `json:"pv1_w"`
	PV2         *float64 `json:"pv2_w"`
	Load        *float64 `json:"load_w"`
	SOC         *float64 `json:"battery_soc_pct"`
}

func validMeta(m meta, source string) bool {
	if m.Source != source || m.ObservedAt.IsZero() || m.ReceivedAt.IsZero() {
		return false
	}
	_, e := strconv.ParseInt(m.ObservedNS, 10, 64)
	return e == nil
}

type latest struct {
	Grid           *gridDTO     `json:"grid"`
	Inverter       *inverterDTO `json:"inverter"`
	GridStatus     string       `json:"grid_status"`
	InverterStatus string       `json:"inverter_status"`
	FetchedAt      time.Time    `json:"fetched_at"`
}

func (s *Server) fetchLatest(ctx context.Context) (any, error) {
	p := s.c.Policy
	v := latest{GridStatus: "unavailable", InverterStatus: "unavailable"}
	var g []gridDTO
	var i []inverterDTO
	q := func(source string) url.Values { return url.Values{"source_id": {"eq." + source}, "limit": {"1"}} }
	// Sequential, bounded fetches. Partial failure is explicit; never substitute.
	if e := s.get(ctx, "/grid_latest", q(p.GridSource), &g); e != nil {
		v.GridStatus = "upstream_error"
	} else if len(g) == 1 && validMeta(g[0].meta, p.GridSource) {
		v.Grid = &g[0]
		v.GridStatus = "ok"
	} else if len(g) != 0 {
		v.GridStatus = "invalid"
	}
	if e := s.get(ctx, "/inverter_latest", q(p.InverterSource), &i); e != nil {
		v.InverterStatus = "upstream_error"
	} else if len(i) == 1 && validMeta(i[0].meta, p.InverterSource) {
		v.Inverter = &i[0]
		v.InverterStatus = "ok"
	} else if len(i) != 0 {
		v.InverterStatus = "invalid"
	}
	v.FetchedAt = time.Now().UTC()
	return v, nil
}
func (s *Server) projection(v latest) (any, error) {
	g := energy.Grid{}
	i := energy.Inverter{}
	if x := v.Grid; x != nil {
		g = energy.Grid{Source: x.Source, ObservedAt: x.ObservedAt, Quality: x.Quality, SignConvention: x.Sign, PowerW: x.Power, CoverageFraction: -1, Discontinuities: -1}
		if x.Coverage != nil {
			g.CoverageFraction = *x.Coverage
		}
		if x.Discontinuities != nil {
			g.Discontinuities = *x.Discontinuities
		}
	}
	if x := v.Inverter; x != nil {
		i = energy.Inverter{Source: x.Source, ObservedAt: x.ObservedAt, Quality: x.Quality, SignConvention: x.Sign, Correlation: x.Correlation, AcquisitionMode: x.Mode, GridW: x.Grid, BatteryW: x.Battery, PV1W: x.PV1, PV2W: x.PV2, LoadW: x.Load, SOC: x.SOC}
	}
	now := time.Now().UTC()
	p, e := energy.Project(now, s.c.Policy, g, i)
	if e != nil {
		return nil, e
	}
	return struct {
		Latest                latest          `json:"latest"`
		Energy                energy.Snapshot `json:"energy"`
		Now                   time.Time       `json:"now"`
		Candidate             bool            `json:"candidate_directions"`
		Combined              bool            `json:"combined_flow"`
		GridSource            string          `json:"grid_source"`
		InverterSource        string          `json:"inverter_source"`
		GridMaxAgeSeconds     float64         `json:"grid_max_age_seconds"`
		InverterMaxAgeSeconds float64         `json:"inverter_max_age_seconds"`
	}{v, p, now, s.c.Policy.CandidateDirections, p.PairEligible && s.c.Policy.CandidateDirections, s.c.Policy.GridSource, s.c.Policy.InverterSource, s.c.Policy.GridMaxAge.Seconds(), s.c.Policy.InverterMaxAge.Seconds()}, nil
}

// Raw bucket/daily data stays provisional. Fixed time profiles and source IDs;
// no user-supplied upstream paths, filters, SQL or URLs.
type history struct {
	From          time.Time         `json:"from"`
	To            time.Time         `json:"to"`
	BucketSeconds int               `json:"bucket_seconds"`
	Grid          []json.RawMessage `json:"grid"`
	Inverter      []json.RawMessage `json:"inverter"`
}

func (s *Server) fetchHistory(ctx context.Context, hours int) (any, error) {
	secs := 300
	if hours == 1 {
		secs = 60
	}
	if hours == 168 {
		secs = 900
	}
	to := time.Now().UTC().Truncate(time.Duration(secs) * time.Second)
	from := to.Add(-time.Duration(hours) * time.Hour)
	v := history{From: from, To: to, BucketSeconds: secs, Grid: []json.RawMessage{}, Inverter: []json.RawMessage{}}
	for _, x := range []struct {
		path, source string
		dst          *[]json.RawMessage
	}{{"/rpc/grid_buckets", s.c.Policy.GridSource, &v.Grid}, {"/rpc/inverter_buckets", s.c.Policy.InverterSource, &v.Inverter}} {
		q := url.Values{"p_source": {x.source}, "p_from": {from.Format(time.RFC3339)}, "p_to": {to.Format(time.RFC3339)}, "p_bucket_seconds": {strconv.Itoa(secs)}}
		if e := s.get(ctx, x.path, q, x.dst); e != nil || *x.dst == nil || len(*x.dst) > 1000 || !objects(*x.dst) {
			return nil, errAPI
		}
	}
	return v, nil
}
func (s *Server) fetchDaily(ctx context.Context) (any, error) {
	now := time.Now().In(s.zone)
	from := now.AddDate(0, 0, -6).Format("2006-01-02")
	to := now.AddDate(0, 0, 1).Format("2006-01-02")
	rows := []json.RawMessage{}
	q := url.Values{"p_source": {s.c.Policy.InverterSource}, "p_from": {from}, "p_to": {to}}
	if e := s.get(ctx, "/rpc/inverter_daily", q, &rows); e != nil || rows == nil || len(rows) > 7 || !objects(rows) {
		return nil, errAPI
	}
	return struct {
		From string            `json:"from"`
		To   string            `json:"to"`
		Rows []json.RawMessage `json:"rows"`
	}{from, to, rows}, nil
}

func objects(rows []json.RawMessage) bool {
	for _, r := range rows {
		var m map[string]json.RawMessage
		if json.Unmarshal(r, &m) != nil || m == nil {
			return false
		}
	}
	return true
}
