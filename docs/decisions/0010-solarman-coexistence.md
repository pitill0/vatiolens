# ADR 0010: Transparent bounded Solarman coexistence

Status: experimental design; bounded live cooperative acceptance and later recovery implemented. Universal coexistence remains unverified.

The 035C2 and 035C3 experiments show broadcast responses across TCP clients, including a silent connection. No third-party configuration changes or mandatory proxy are allowed. A sequence and response length are fingerprints, not proof of request ownership; a same-sequence same-count response can be indistinguishable.

The independent observer and cooperative packages implement a bounded single-cycle candidate: observe for at most 100 seconds or three complete known fingerprints; choose direct candidate, cooperative candidate or blocked. Require a conservative predicted quiet budget, use randomized sequence selection avoiding observed values, two read-only ranges (3/107, 150/42), absolute request and cycle deadlines, and finite frame budgets. Unknown, incomplete or contended cycles fail closed. Control frames are recorded but never answered. No retry or publication is implemented in this block. Silence is not proof of exclusivity. The known pattern is specific to the observed HA profile, not a universal discovery algorithm.

Trace events contain local session and transaction IDs, classification and wire sequence fields. They do not prove ownership. The caller must provide a nonblocking sink; persistent logging/rotation and terminal failure reporting remain future work. Candidate snapshots must not be published until the live coexistence policy is validated. Existing HA must remain unchanged. No automatic restart loop is acceptable after recovery budgets are exhausted.

The historical single-cycle scope above was extended by the persistent runtime and bounded recovery. See [inverter resilience](../inverter-resilience.md) and [current status](../current-status.md); candidate-only correlation, strict guards and finite budgets remain mandatory.
