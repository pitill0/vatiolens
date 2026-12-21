// Package demo models a synthetic household with a lossless AC energy balance.
package demo

import (
	"fmt"
	"math"
	"math/rand"
)

type Config struct {
	Scenario                            string
	Seed                                int64
	SolarW, CapacityWh, BatteryW, BaseW float64
}
type Frame struct {
	Second   int     `json:"second"`
	SolarW   float64 `json:"solar_w"`
	LoadW    float64 `json:"load_w"`
	BatteryW float64 `json:"battery_w"`
	GridW    float64 `json:"grid_w"`
	SOCWh    float64 `json:"soc_wh"`
}
type Engine struct {
	c      Config
	rng    *rand.Rand
	soc    float64
	second int
}

func New(c Config) (*Engine, error) {
	switch c.Scenario {
	case "sunny", "cloudy", "high-consumption", "winter":
	default:
		return nil, fmt.Errorf("unknown scenario")
	}
	for _, v := range []float64{c.SolarW, c.CapacityWh, c.BatteryW, c.BaseW} {
		if math.IsNaN(v) || math.IsInf(v, 0) || v <= 0 || v > 1e7 {
			return nil, fmt.Errorf("invalid capacity or power")
		}
	}
	return &Engine{c: c, rng: rand.New(rand.NewSource(c.Seed)), soc: c.CapacityWh * .5}, nil
}

// Next returns a one-second piecewise constant interval. Positive battery power
// charges storage; positive grid power imports energy. No conversion losses modeled.
func (e *Engine) Next() Frame {
	h := float64(e.second%86400) / 3600
	sunrise, sunset, scale := 7., 19., 1.
	if e.c.Scenario == "winter" {
		sunrise, sunset, scale = 8.5, 17.5, .65
	}
	solar := 0.
	if h > sunrise && h < sunset {
		solar = e.c.SolarW * scale * math.Sin(math.Pi*(h-sunrise)/(sunset-sunrise))
	}
	if e.c.Scenario == "cloudy" {
		solar *= .35 + .65*math.Pow(math.Sin(h*11), 2)
	}
	load := e.c.BaseW * (.9 + .2*e.rng.Float64())
	if h >= 7 && h < 9 {
		load += 1200
	}
	if h >= 13 && h < 14 {
		load += 1800
	}
	if h >= 19 && h < 22 {
		load += 1000
	}
	if e.c.Scenario == "high-consumption" {
		load *= 2.5
	}
	surplus := solar - load
	battery := math.Min(math.Max(surplus, -math.Min(e.c.BatteryW, e.soc*3600)), math.Min(e.c.BatteryW, (e.c.CapacityWh-e.soc)*3600))
	e.soc = math.Max(0, math.Min(e.c.CapacityWh, e.soc+battery/3600))
	f := Frame{e.second, solar, load, battery, load + battery - solar, e.soc}
	e.second++
	return f
}
