# Causal brake, hold and resume continuation

Registered date: 2026-11-30.
Version: causal-brake-resume-v1.
Benchmark: v0.12-g2-global.
Starting source: priority-g2 commit 4212a6c.

## Question

Can a controller replace a previously committed downward trajectory with a
continuous braking hold and later resume, while improving complete task
execution under the unchanged global physical envelope?

The preceding rolling controller retains its fixed task trajectory after
commitment. It aborts when a later lease denies that trajectory. This study
adds physically continuous replanning and a separately guarded braking hold.
The existing causal position and velocity support is retained.

## Invariants

Obstacle speed 4 m/s, acceleration 16 m/s^2, vertical slab 0.08 m.
Full actuator catalog: (0.04 s, 8), (0.10 s, 8), (0.04 s, 4), (0.10 s, 4).
Full frozen sensor inflation. Clearance 0.4 m plus required margin 0.005 m.
Nominal acceleration 8 m/s^2, speed at most 1.6 m/s.
Planning budget 0.02 s, monitor interval 0.1 s.
Full requested dwell at rest at the work plane and rest at home by 5 s.
No physical actuator, detector or producer qualification is inferred.

## Candidate

Keep the executable prefix through the current release time. From its actual
planned position and velocity, construct bounded-acceleration complete task
suffixes using the existing speed profiles. Rank suffixes by the minimum
causal constant-velocity forecast clearance minus 0.05 times completion delay.
Forecasts are utility only. Only the existing supervisor can authorize a path.

If no immediate task suffix receives a permit, test a continuous brake at
8 m/s^2 followed by a 0.36 s hold and a complete task suffix. Reconsider this
hold at the next normal inspection. The hold does not extend a permit:
every release must pass the full four-model guard and live context check.
After actual task arrival, retain the continuous dwell and return plan.

## Arms and samples

Paired baseline: rolling_joint from the frozen priority source.
Candidate: brake_resume.

Smoke namespace 1840: one parent per nominal, joint_shift and out_of_bounds.
Pilot namespace 1841: eight nominal, eight joint_shift, four out_of_bounds.
Potential formal development namespace 1842: 200 parents per known domain.
Reserved support audit namespace 1843. No selection or final-test parents.

Seeds are derived by the existing seed_for(namespace, domain, index) function.
Parent IDs must be distinct from frozen baseline IDs, earlier registered
actuator IDs, earlier global/priority namespaces, earlier numeric result files,
and the contemporaneous timing reservations 1830 to 1833.
No parent is selected based on realized case, outcome or trajectory.

## Locked decision and evaluation

Commit code, tests and this registration before evaluation. Record exact
registration HEAD and SHA-256 source identities before execution. Refuse
tracked source modifications. Preserve source identities after execution.

A candidate can enter formal development only if it completes at least one
known pilot task, with zero known realized failures under every actuator
model, zero future-information uses, full catalog coverage, zero invalid or
changed releases, zero observed support violations, and a passing independent
recount. Out-of-bounds performance is reported separately and cannot justify
an in-support claim. F1/F2 remain blocked without a formal candidate.

The execution study models the registered timing budget. It records measured
wall-clock timing as diagnostic evidence. A controller that exceeds the budget
is not promoted as a real-time system even if modeled completion improves.

## Audit and negative outcomes

The controller receives only observations, task start and required dwell.
Truth is accessed only after control for continuous clearance, realized
fallback scoring and support auditing. Check complete dwell and home return,
all four realized fallback branches, each candidate permit's four backup
paths, source stability, parent identity, and a readback recount.

Report started, completed, failed, safe_abort, deferred; all-parent and started
failure denominators; guard counts and observations; p50/p95/p99, maximum and
20 ms exceedances; full-envelope and evidence scope.

If the pilot gate fails, do not repeat seeds or alter thresholds. Retain
negative results and derive the remaining obstruction from recorded guard
rejections and progress, without asserting global physical impossibility.
