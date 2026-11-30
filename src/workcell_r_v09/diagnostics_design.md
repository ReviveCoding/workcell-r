# Workcell-R v0.9 diagnostic and certification design

## Status and ownership

These modules implement the planned query controls, independent-factor generators,
actuator intervention study and policy-level certification. They import v0.8
without editing it. The root experiment harness owns preregistration, source
freezing, data creation order, final test counts and saved results.

The 25 tests in `test_diagnostics.py` are development/behavioral tests. Their
passing status is not a performance certificate. No final held-out study was
run while these helper modules were being developed.

## Interfaces

`query_diagnostics(episode, config=None, include_traces=False)` returns `rows`,
`matched_content_checks`, `timing_scope` and `clock_scope`. The eight rows are:

| Name | Observation bank | Start time | Charged query |
|---|---|---|---|
| fixed_reuse | Original cache and common stream | reuse dispatch | 0 |
| reuse_wait_reinterpret | Original cache and common stream | reinterpret dispatch | 0 |
| reinterpret | Reinterpreted cache and common stream | reinterpret dispatch | 0.05 |
| reinterpret_content_hidden | Original cache and common stream | reinterpret dispatch | 0.05 |
| reuse_wait_fresh | Original cache and common stream | fresh dispatch | 0 |
| fresh | Reinterpreted cache, fresh response and common stream | fresh dispatch | 0.30 |
| fresh_response_hidden | Reinterpreted cache and common stream | fresh dispatch | 0.30 |
| fresh_all_query_content_hidden | Original cache and common stream | fresh dispatch | 0.30 |

For matched content controls, the acquired response is hidden but its latency
and charge are retained. A valid original packet remains available. Capture
timestamps are not changed. No future response enters a control decision.

Immediate reuse versus delayed reuse is the total effect of waiting, including
the altered common-stream arrivals and physical scene state. It is not claimed
to isolate clock passage from all information changes. The same-start contrasts
isolate response content under the fixed 0.1 s monitor and the v0.8 guard.

The controller receives no nominal-risk model or initial hazard schedule in
these contrasts. A result of equal physical paths therefore does not establish
the same invariance for risk-gated or hazard-adaptive policies.

Host computation is measured but does not change this compatibility simulation
clock. A reused measurement is explicitly marked when identical physical
policy rows share one simulation. Causal computation delay belongs to the new
v0.9 controller experiments and must be reported separately.

For the main new-controller certification, a fixed reserved computation budget
can be part of the declared simulation clock. Certification then depends on
that timing assumption. Measured wall-clock overruns on a shared host belong to
a separate feasibility/stress report: host load can correlate episodes, and a
policy that branches on those measurements does not automatically satisfy the
main i.i.d. model. At computation start t, inputs are the packets arrived by t;
the result becomes usable at t+B with the corresponding increased observation
age. Packets arriving during B cannot be inserted retrospectively into the
already-computed result. Physical-system release remains unsupported if the
measured workload cannot meet the declared budget.

`actuator_factorial(episode, action=0, include_traces=False, repaired=True)`
returns eight rows: actual delay in {0.04, 0.10} seconds crossed with actual
retreat acceleration in {8, 4} m/s², each using fixed or exactly matched declared
bounds. `repaired=False` returns the four fixed-declaration rows.

All rows keep the same obstacle, observations, start, dwell and nominal plan.
The nominal approach acceleration remains 8 m/s² even when the declared retreat
acceleration is changed. This avoids a hidden change of the nominal path.

The matched declaration is an intervention with known simulated plant values.
It is not an online PHT estimate, and one matched trajectory does not certify an
interval of possible delay/brake values against a moving obstacle.

`evaluate_fixed_plan` returns v0.8-style results including the physical robot
trajectory and trace. `compact_result` removes those arrays and adds parent,
group, cost and physical-plan hashes for a tabular harness.

## Independent factors and pairing

`make_factor_episode(seed, base_domain='joint_shift', factor='baseline',
with_labels=False)` preserves the original independent path, map, query and
stream RNGs and their draw order. Runtime labels and truth diagnostics are
never observation features.

| Factor | Change from the base domain |
|---|---|
| baseline | Exactly the old known-domain generation |
| speed_only | Speed saturation 4 m/s; constant drift/recovery speed scale 2.8; acceleration remains the base-domain limit |
| acceleration_only | Acceleration saturation 16 m/s²; speed saturation and constant-speed scale remain baseline |
| motion_only | The original out-of-bounds motion generator, including speed and acceleration |
| sensor_only | Measurement and correction-cue noise doubled; bias, quality/view, map and arrival times held |
| latency_only | Common-stream latency doubled; cache/fresh availability, positions and noise held |
| all_environment | Out-of-bounds motion and doubled sensor noise; base-domain view and latency retained |

For joint_shift as the base, all_environment reproduces the original v0.8
out-of-bounds path and observation bank before actuator changes. The new
latency-only factor is a separate challenge, not a description of the old
stress intervention. In particular, motion_only changes two physical limits;
speed_only and acceleration_only are provided when those must be isolated.

Factors are generated from all registered parents. No case is selected after
observing failure. A factor can have no effect on a particular stationary or
constant-speed case, which is retained in the results.

`independent_episode_seeds(study_seed, stage, count)` allocates disjoint integer
ID ranges for development, training, calibration, certification, two known
tests, stress and diagnostics. IDs alone do not establish statistical
independence. The harness must also preserve independent generation and the
registered population mixture. Different policies within one parent remain
paired observations, not independent experiments.

## IUT certification

`certify_iut_family` accepts binary [N,P] execution/failure matrices, fixed group
masks, candidate names, and independent parent IDs. Optional completion arrays
and paired comparator arrays add completion superiority. Cost arrays require a
predeclared support `(lo, hi)`. They add the registered mean-cost limit, paired
cost superiority, or both. All supplied conditions must pass.

For one frozen policy, each group tests whether executed-episode failure risk
is at least alpha. With n executions and k failures, the exact p-value is
`BinomialCDF(k; n, alpha)`. Zero execution gives p=1 and upper bound=1. A minimum
execution rule can conservatively reject additional groups.

The policy risk p-value is the maximum group p-value. If one group null is
true, acceptance of every group is contained in rejection of that true null.
Thus no independence of groups is required and no extra group multiplicity
factor is necessary for this all-groups claim. A Bonferroni allocation remains
between the P policy candidates. Displayed per-group numerical bounds are not
claimed to have simultaneous coverage across all groups.

Completion compares paired binary outcomes. Under no population improvement,
the win probability among discordant episodes is at most one half. The exact
one-sided binomial tail for wins is valid after conditioning on discordance.
Ties add no information; no discordance gives p=1.

For costs, the implementation uses the scaled Maurer–Pontil empirical Bernstein
bound for i.i.d. bounded episodes:

\[
U_\delta=\bar L+\sqrt{2s^2\log(2/\delta)/n}
+\frac{7(b-a)\log(2/\delta)}{3(n-1)}.
\]

Here s² is the unbiased sample variance and [a,b] is fixed before certification.
For paired cost differences the support is [a-b,b-a]. The p-value inverts the
same upper bound, is rounded upward numerically, and the decision requires the
upper bound to be strictly below the registered threshold. A one-unit sample
has the vacuous bound and cannot establish a strict improvement.

The support must cover every possible outcome under registered query, retry,
computation and monitor caps. Substituting the observed minimum/maximum would
invalidate the bound. Observed support violations are hard errors.

The maximum p-value across risk, completion and cost components forms the
joint policy test. Conservative extra rejection occurs if a physical failure
is observed without execution. This does not silently put such failures in the
selected-risk denominator or create a new population guarantee.

The caller must affirm policies/groups frozen, independent units, and a future
population matching certification. Repeated IDs or missing assumptions prevent
acceptance. Tests for distinct fitted models must be reported separately;
pooling their rows does not certify one deployed model.

At alpha=0.05 and run-level delta=0.01, zero-failure execution requirements are
184 for the old 120-comparison numerical bound, 131 for eight IUT candidates,
and 90 for one candidate fixed before certification. These are risk-component
requirements only. Completion and cost can still prevent joint acceptance.

## References

- Berger and Hsu, Bioequivalence Trials, Intersection–Union Tests and Equivalence Confidence Sets, Theorem 1: https://doi.org/10.1214/ss/1032280304
- Angelopoulos et al., Learn then Test: https://arxiv.org/abs/2110.01052
- Maurer and Pontil, Empirical Bernstein Bounds and Sample Variance Penalization, Theorem 4: https://arxiv.org/abs/0907.3740

## Registered diagnostic runner

The separate `diagnostic_study.py` CLI freezes its explicit configuration before
generation and accepts the root protocol with `--protocol`. It checks source
hashes before and after each study, writes raw CSV rows, diagnostic checks and
paired descriptive effects, and retains a checksum-backed completion record.
Previously completed stages can be reused only after their bytes are verified.

The registered run is 1901 and provenance stage codes are 71 through 77. Counts
are 120 query parents in each of three domains; 240 joint_shift actuator
parents; 120 joint_shift parents paired across seven environment factors;
20 constructed same-prefix branch pairs; and 120 joint_shift parents under the
fixed passive-channel processing pause [0,1). Environment factors use fixed
reuse and fresh policies. An explicit environment-plus-actuator composite is
also retained. These populations are not merged into policy certification.

Development smoke uses run 1999 and two parents per subsection. The output
marks the run as development. It is a schema/execution check and is not the
registered result. Timing summaries include the 95th percentile across parents
of each parent's maximum guard-call duration; this is not a percentile over
all individual guard calls.
