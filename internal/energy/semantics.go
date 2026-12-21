// Package energy projects raw readings into an explicitly provisional display
// contract. It does not certify physical direction or change stored telemetry.
package energy

import (
	"fmt"
	"math"
	"time"
)

// Policy is installation-specific; enabling candidate direction is an explicit
// operator decision, not an inference from the source ID or a fresh reading.
type Policy struct {
	GridSource, InverterSource              string
	GridMaxAge, InverterMaxAge, MaxPairSkew time.Duration
	DeadbandW                               float64
	CandidateDirections                     bool
}

func (p Policy) Validate() error {
	if p.GridSource == "" || p.InverterSource == "" || p.GridSource == p.InverterSource {
		return fmt.Errorf("distinct source IDs required")
	}
	if p.GridMaxAge <= 0 || p.InverterMaxAge <= 0 || p.MaxPairSkew <= 0 {
		return fmt.Errorf("positive age and skew limits required")
	}
	if !finite(p.DeadbandW) || p.DeadbandW <= 0 {
		return fmt.Errorf("positive finite deadband required")
	}
	return nil
}

// Grid and Inverter are presentation inputs, not replacements for the API DTOs.
// A nil measurement is missing, never zero.
type Grid struct {
	Source                  string
	ObservedAt              time.Time
	Quality, SignConvention string
	PowerW                  *float64
	CoverageFraction        float64
	Discontinuities         int
}
type Inverter struct {
	Source                                                string
	ObservedAt                                            time.Time
	Quality, SignConvention, Correlation, AcquisitionMode string
	GridW, BatteryW, PV1W, PV2W, LoadW, SOC               *float64
}

type Reading struct {
	Raw            *float64  `json:"raw"`
	Source         string    `json:"source"`
	ObservedAt     time.Time `json:"observed_at"`
	Quality        string    `json:"quality"`
	Freshness      string    `json:"freshness"`      // fresh, stale, unavailable, future
	Interpretation string    `json:"interpretation"` // candidate, unverified, unavailable
	Direction      string    `json:"direction"`      // unknown, idle, import, export, charge, discharge
}
type Snapshot struct {
	Grid         Reading `json:"grid"`
	InverterGrid Reading `json:"inverter_grid"`
	Battery      Reading `json:"battery"`
	PV           Reading `json:"pv"`
	Load         Reading `json:"load"`
	SOC          Reading `json:"soc"`
	PairEligible bool    `json:"pair_eligible"` // temporal/quality gate only, never certification
}

func finite(v float64) bool { return !math.IsNaN(v) && !math.IsInf(v, 0) }
func clean(v *float64) *float64 {
	if v == nil || !finite(*v) {
		return nil
	}
	x := *v
	return &x
}
func sum(a, b *float64) *float64 {
	if clean(a) == nil || clean(b) == nil {
		return nil
	}
	x := *a + *b
	return clean(&x)
}
func reading(now time.Time, source, expected string, at time.Time, quality string, value *float64, maxAge time.Duration, acceptable bool) Reading {
	r := Reading{Raw: clean(value), Source: source, ObservedAt: at, Quality: quality, Freshness: "unavailable", Interpretation: "unavailable", Direction: "unknown"}
	if source != expected {
		r.Raw = nil
		return r
	}
	if at.IsZero() || r.Raw == nil {
		return r
	}
	age := now.Sub(at)
	switch {
	case age < 0:
		r.Freshness = "future"
	case age > maxAge:
		r.Freshness = "stale"
	default:
		r.Freshness = "fresh"
	}
	r.Interpretation = "unverified"
	if acceptable {
		r.Interpretation = "candidate"
	}
	return r
}
func usable(r Reading) bool { return r.Freshness == "fresh" && r.Interpretation == "candidate" }
func direction(r *Reading, deadband float64, positive, negative string) {
	if !usable(*r) {
		return
	}
	switch {
	case *r.Raw > deadband:
		r.Direction = positive
	case *r.Raw < -deadband:
		r.Direction = negative
	default:
		r.Direction = "idle"
	}
}

// Project never emits a verified physical claim. Directions require explicit
// opt-in; the pair gate additionally requires bounded timestamp skew.
func Project(now time.Time, p Policy, g Grid, i Inverter) (Snapshot, error) {
	if err := p.Validate(); err != nil {
		return Snapshot{}, err
	}
	if now.IsZero() {
		return Snapshot{}, fmt.Errorf("reference time required")
	}
	gOK := g.Quality == "valid" && g.SignConvention == "unverified" && g.Discontinuities == 0 && finite(g.CoverageFraction) && g.CoverageFraction >= 0.8 && g.CoverageFraction <= 1
	iOK := i.Quality == "experimental" && i.SignConvention == "unverified" && i.Correlation == "candidate-only" && i.AcquisitionMode == "cooperative-live"
	inv := func(v *float64, ok bool) Reading {
		return reading(now, i.Source, p.InverterSource, i.ObservedAt, i.Quality, v, p.InverterMaxAge, iOK && ok)
	}
	s := Snapshot{Grid: reading(now, g.Source, p.GridSource, g.ObservedAt, g.Quality, g.PowerW, p.GridMaxAge, gOK), InverterGrid: inv(i.GridW, true), Battery: inv(i.BatteryW, true), PV: inv(sum(i.PV1W, i.PV2W), i.PV1W != nil && i.PV2W != nil && *i.PV1W >= 0 && *i.PV2W >= 0), Load: inv(i.LoadW, i.LoadW != nil && *i.LoadW >= 0), SOC: inv(i.SOC, i.SOC != nil && *i.SOC >= 0 && *i.SOC <= 100)}
	skew := g.ObservedAt.Sub(i.ObservedAt)
	if skew < 0 {
		skew = -skew
	}
	s.PairEligible = usable(s.Grid) && usable(s.InverterGrid) && usable(s.Battery) && usable(s.PV) && usable(s.Load) && skew <= p.MaxPairSkew
	if p.CandidateDirections {
		direction(&s.Grid, p.DeadbandW, "import", "export")
		direction(&s.InverterGrid, p.DeadbandW, "import", "export")
		direction(&s.Battery, p.DeadbandW, "discharge", "charge")
	}
	return s, nil
}
