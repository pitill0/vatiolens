package demo

import (
	"math"
	"testing"
)

func TestDay(t *testing.T) {
	for _, s := range []string{"sunny", "cloudy", "high-consumption", "winter"} {
		t.Run(s, func(t *testing.T) {
			c := Config{s, 42, 5000, 10000, 2500, 250}
			a, _ := New(c)
			b, _ := New(c)
			prev := 5000.
			imported, exported := 0., 0.
			for i := 0; i < 86400; i++ {
				f := a.Next()
				if f != b.Next() {
					t.Fatal("not deterministic")
				}
				if f.SOCWh < 0 || f.SOCWh > c.CapacityWh || math.Abs(f.BatteryW) > c.BatteryW+1e-8 || math.Abs(f.GridW+f.SolarW-f.LoadW-f.BatteryW) > 1e-8 || math.Abs(f.SOCWh-prev-f.BatteryW/3600) > 1e-8 {
					t.Fatalf("invalid frame %+v", f)
				}
				if i < 6*3600 && f.SolarW != 0 {
					t.Fatal("night solar")
				}
				prev = f.SOCWh
				imported += math.Max(f.GridW, 0)
				exported += math.Max(-f.GridW, 0)
			}
			if imported == 0 {
				t.Fatal("no imports")
			}
			if s == "sunny" && exported == 0 {
				t.Fatal("no exports")
			}
		})
	}
}
func TestInvalid(t *testing.T) {
	if _, e := New(Config{}); e == nil {
		t.Fatal("accepted invalid config")
	}
}
