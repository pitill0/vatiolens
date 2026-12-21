package energy

import (
	"encoding/json"
	"math"
	"testing"
	"time"
)

func ptr(v float64) *float64 { return &v }
func fixture() (time.Time, Policy, Grid, Inverter) {
	now := time.Date(2026, 12, 11, 21, 0, 0, 0, time.UTC)
	p := Policy{GridSource: "g", InverterSource: "i", GridMaxAge: 30 * time.Second, InverterMaxAge: 120 * time.Second, MaxPairSkew: 45 * time.Second, DeadbandW: 50}
	g := Grid{Source: "g", ObservedAt: now.Add(-time.Second), Quality: "valid", SignConvention: "unverified", PowerW: ptr(100), CoverageFraction: 1}
	i := Inverter{Source: "i", ObservedAt: now.Add(-10 * time.Second), Quality: "experimental", SignConvention: "unverified", Correlation: "candidate-only", AcquisitionMode: "cooperative-live", GridW: ptr(100), BatteryW: ptr(-200), PV1W: ptr(300), PV2W: ptr(400), LoadW: ptr(600), SOC: ptr(80)}
	return now, p, g, i
}
func TestProjection(t *testing.T) {
	n, p, g, i := fixture()
	s, e := Project(n, p, g, i)
	if e != nil || !s.PairEligible || s.Grid.Direction != "unknown" || s.Battery.Direction != "unknown" || *s.PV.Raw != 700 {
		t.Fatalf("%+v %v", s, e)
	}
	p.CandidateDirections = true
	s, e = Project(n, p, g, i)
	if e != nil || s.Grid.Direction != "import" || s.Battery.Direction != "charge" || s.Grid.Interpretation != "candidate" {
		t.Fatal(s, e)
	}
	g.PowerW = ptr(-100)
	i.BatteryW = ptr(200)
	s, _ = Project(n, p, g, i)
	if s.Grid.Direction != "export" || s.Battery.Direction != "discharge" {
		t.Fatal(s)
	}
	for _, v := range []float64{-50, 0, 50} {
		g.PowerW = ptr(v)
		s, _ = Project(n, p, g, i)
		if s.Grid.Direction != "idle" {
			t.Fatal(v, s)
		}
	}
}
func TestUnusable(t *testing.T) {
	cases := []struct {
		name             string
		change           func(*Grid, *Inverter)
		fresh, interpret string
	}{
		{"missing", func(g *Grid, i *Inverter) { g.PowerW = nil }, "unavailable", "unavailable"},
		{"nan", func(g *Grid, i *Inverter) { g.PowerW = ptr(math.NaN()) }, "unavailable", "unavailable"},
		{"infinite", func(g *Grid, i *Inverter) { g.PowerW = ptr(math.Inf(1)) }, "unavailable", "unavailable"},
		{"wrong source", func(g *Grid, i *Inverter) { g.Source = "other" }, "unavailable", "unavailable"},
		{"stale", func(g *Grid, i *Inverter) { g.ObservedAt = g.ObservedAt.Add(-time.Minute) }, "stale", "candidate"},
		{"future", func(g *Grid, i *Inverter) { g.ObservedAt = g.ObservedAt.Add(2 * time.Second) }, "future", "candidate"},
		{"partial", func(g *Grid, i *Inverter) { g.Quality = "partial" }, "fresh", "unverified"},
		{"discontinuity", func(g *Grid, i *Inverter) { g.Discontinuities = 1 }, "fresh", "unverified"},
		{"low coverage", func(g *Grid, i *Inverter) { g.CoverageFraction = .79 }, "fresh", "unverified"},
		{"invalid coverage", func(g *Grid, i *Inverter) { g.CoverageFraction = math.NaN() }, "fresh", "unverified"},
		{"unexpected sign", func(g *Grid, i *Inverter) { g.SignConvention = "changed" }, "fresh", "unverified"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			n, p, g, i := fixture()
			p.CandidateDirections = true
			c.change(&g, &i)
			s, e := Project(n, p, g, i)
			if e != nil || s.PairEligible || s.Grid.Direction != "unknown" || s.Grid.Freshness != c.fresh || s.Grid.Interpretation != c.interpret {
				t.Fatal(s, e)
			}
			if _, e = json.Marshal(s); e != nil {
				t.Fatal(e)
			}
		})
	}
}
func TestPairAndInverter(t *testing.T) {
	n, p, g, i := fixture()
	p.CandidateDirections = true
	i.ObservedAt = n.Add(-70 * time.Second)
	s, _ := Project(n, p, g, i)
	if s.PairEligible || s.Battery.Freshness != "fresh" {
		t.Fatal(s)
	}
	i.ObservedAt = n.Add(-121 * time.Second)
	s, _ = Project(n, p, g, i)
	if s.PairEligible || s.Battery.Direction != "unknown" || s.Battery.Freshness != "stale" {
		t.Fatal(s)
	}
	i.ObservedAt = n
	i.PV2W = nil
	s, _ = Project(n, p, g, i)
	if s.PairEligible || s.PV.Raw != nil {
		t.Fatal(s)
	}
	i.PV2W = ptr(0)
	i.SOC = ptr(101)
	s, _ = Project(n, p, g, i)
	if !s.PairEligible || s.SOC.Interpretation != "unverified" {
		t.Fatal(s)
	}
	i.AcquisitionMode = "other"
	s, _ = Project(n, p, g, i)
	if s.PairEligible || s.Battery.Direction != "unknown" {
		t.Fatal(s)
	}
}
func TestPolicy(t *testing.T) {
	n, p, g, i := fixture()
	p.DeadbandW = 0
	if _, e := Project(n, p, g, i); e == nil {
		t.Fatal("invalid policy accepted")
	}
}
