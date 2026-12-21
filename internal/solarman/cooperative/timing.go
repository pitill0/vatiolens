package cooperative

import (
	"fmt"
	"time"
)

// A timing anomaly permits bounded skips, never a weaker correlation policy.
// A new complete three-cycle window is required before transmission resumes.
type timingRecovery struct {
	skipped int
	started time.Time
}

func (r *timingRecovery) evaluate(d Decision, now time.Time, budget time.Duration) (bool, error) {
	if !r.started.IsZero() && !now.Before(r.started.Add(budget)) {
		return false, fmt.Errorf("timing recovery deadline exhausted")
	}
	if d.Mode == "cooperative-candidate" {
		*r = timingRecovery{}
		return false, nil
	}
	if d.Reason != "unstable period" && d.Reason != "insufficient quiet budget" {
		return false, fmt.Errorf("%s", d.Reason)
	}
	if r.skipped == 0 {
		r.started = now
	}
	if r.skipped >= 3 {
		return false, fmt.Errorf("timing recovery skip budget exhausted: %s", d.Reason)
	}
	r.skipped++
	return true, nil
}
