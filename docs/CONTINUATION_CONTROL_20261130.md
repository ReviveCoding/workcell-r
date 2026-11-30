# Workcell-R causal control continuation

Date: November 30, 2026.
Study: causal-brake-resume-v1.
Registration commit: 6d47fcd37e43be99fa1cd5868ae2c9a8190aa80a.
Starting checkpoint: 4212a6c87674e5a82e7d34fdf6619f095f94f29e.

## Result

The new controller implemented and exercised physical braking holds, causal
replanning and resumption. It completed 0 of 16 known pilot tasks, matching the
paired rolling_joint baseline. Both policies safely aborted all 16 known tasks
in the realized evaluation. The registered feasibility gate remained closed;
formal development and F1/F2 selection were not started.

The out-of-bounds diagnostic completed 1 of 4 tasks with the new controller and
0 of 4 with the baseline. That separate distribution does not qualify a known
candidate or establish robustness.

## Algorithm

The existing controller holds its selected task trajectory after commitment.
The continuation permits a new bounded-acceleration task suffix at each lease,
starting from the current position and velocity and preserving the executable
prefix. Candidate profiles use the same permitted speeds. A causal linear
forecast ranks profiles by predicted full-task clearance and completion time.
This forecast is used only for ranking.

When all immediate task suffixes are denied, the controller tests a physical
braking maneuver followed by a 0.36 second hold and a complete task suffix.
Each replacement path must independently pass the existing full-catalog guard
and the live context check. The next inspection can shorten the remaining
hold only by obtaining another permit. Once the work plane is reached, full
continuous dwell and the return trajectory are retained.

The controller still receives only observations, task start and required dwell.
No true obstacle trajectory, future packet, case label or realized outcome is
available to its decisions.

## Registered physical and timing contract

| Quantity | Value |
|---|---|
| Obstacle speed and acceleration | 4 m/s and 16 m/s^2 |
| Obstacle vertical slab | 0.08 m |
| Actuator delay/deceleration catalog | (0.04,8), (0.10,8), (0.04,4), (0.10,4) |
| Sensor support | Full frozen inflation |
| Clearance and required additional margin | 0.4 m and 0.005 m |
| Nominal acceleration and maximum speed | 8 m/s^2 and 1.6 m/s |
| Planning budget and monitor interval | 20 ms and 100 ms |
| Task completion | Full requested dwell, then rest at home by 5 s |

The performance study models the declared timing budget. Measured wall-clock
cost is reported separately. Neither arm is qualified for physical real-time
execution by this study.

## Samples and source identity

Smoke used namespace 1840 with one parent from each of nominal, joint_shift and
out_of_bounds. The pilot used namespace 1841 with eight nominal, eight
joint_shift and four out_of_bounds parents. Each parent was evaluated with
both policies. There were 23 independent parents and 46 paired trajectories
across smoke and pilot.

Potential formal parents in namespace 1842 were reserved before execution but
were not run. The seed audit checked 3,043 observed/historical IDs and 10,800
other reserved IDs. It found zero collisions. All registered source hashes
remained stable through terminal completion.

Raw results:
experiment_runs/continuation-control-1841-v1/

Tracked evidence:
experiments/receipts/continuation-control-1841-receipt.json
experiments/receipts/continuation-control-1841-registration.json
experiments/receipts/continuation-control-1841-independent.json

## Known pilot results

| Measure | rolling_joint | brake_resume |
|---|---:|---:|
| Independent parents | 16 | 16 |
| Started | 16 | 16 |
| Completed | 0 | 0 |
| Failed | 0 | 0 |
| Safe abort | 16 | 16 |
| Deferred | 0 | 0 |
| Full-catalog mismatches | 0 | 0 |
| Invalid/changed releases | 0 | 0 |
| Future-information uses | 0 | 0 |
| Failures across evaluated actual actuator models | 0 | 0 |
| Supervisor guard calls | 3,685 | 3,648 |
| Released permits | 385 | 353 |
| Braking-hold permits | 0 | 241 |
| Task suffix replans after task phase began | 0 | 0 |
| Candidate lease backup paths checked against realized motion | Not collected | 1,412 |
| Realized violations in those candidate backup paths | Not collected | 0 |

The candidate's 241 braking-hold permits demonstrate that the added action was
exercised. They did not produce any complete known task. Its final known aborts
were clearance-bound rejections. The original baseline finished its known
episodes at the available/deadline boundary.

The pilot's 3,689 sampled support checks found zero excesses. This sample result
does not establish universal support validity or zero physical risk.

## Out-of-bounds diagnostic

| Measure | rolling_joint | brake_resume |
|---|---:|---:|
| Independent parents | 4 | 4 |
| Completed | 0 | 1 |
| Failed | 0 | 0 |
| Safe abort | 4 | 3 |
| Deferred | 0 | 0 |
| Braking-hold permits | 0 | 60 |
| Task suffix replans | 0 | 10 |
| Candidate lease backup paths checked | Not collected | 428 |
| Realized backup violations | Not collected | 0 |

The single completion is parent 7112528103557005780. It remains diagnostic
evidence on the registered out-of-bounds distribution. No in-support
advancement or robustness claim is based on it.

## Timing measurements

These are descriptive measurements from the paired development execution on a
shared host, not an isolated timing qualification.

| Known pilot controller time | rolling_joint | brake_resume |
|---|---:|---:|
| Median | 306.962 ms | 347.451 ms |
| p95 | 538.716 ms | 549.573 ms |
| p99 | 594.868 ms | 616.011 ms |
| Maximum | 742.299 ms | 692.316 ms |
| Inspections exceeding 20 ms | 332 | 318 |

The measured computation remains materially larger than the modeled 20 ms
budget. The separate timing continuation must be assessed on its own frozen
inputs and acceptance criteria.

## Verification

Seventeen focused tests passed. They cover physically continuous plan changes,
bounded speed and acceleration, complete dwell and home return, the unchanged
deadline, deferred behavior without evidence, full-catalog completion in a far
scene, and exact preproved fallback after invalid newest evidence.

The independent saved-record audit passed with:

- 23 independent parents and 46 policy trajectories.
- 1,143 inspections and 1,094 permits.
- 534 executable-prefix checks.
- 45 fixed fallback deadline checks.
- Maximum observed lease drift 8.881784197001252e-16 seconds.
- Zero source or parent-identity mismatches.

The full integrated test suite, baseline verification and preflight are recorded
separately by the continuation checkpoint workflow.

An independent code review found no blocking issue in the executed pilot or
obstruction admissibility. It identified a future-only runner gap: formal data
would not have received independent readback if the gate opened. The separate
post-study commit 9b289f1 now validates smoke, pilot and formal together if formal
runs, checking cross-phase parent disjointness and saving formal-independent.json.
This does not rerun or relabel the current study, and does not change the controller.

The executed source remains registration commit 6d47fcd. Reconstruct that source
from Git when checking the recorded hashes, for example:
git show 6d47fcd37e43be99fa1cd5868ae2c9a8190aa80a:experiments/run_continuation_control.py
The current runner intentionally differs because of the later audit safeguard.
The receipt's source_locked flag describes the original launch-to-completion
interval, not a comparison against files modified after study completion.

## Full-envelope obstruction diagnostic

The separate post-hoc protocol was registered in f072fe0. It does not modify
or feed information into the completed controller study. The analyzer's only
post-registration fix, 1d3a7f8, casts a sensor miss count from NumPy to a Python
integer for JSON serialization. Selection and physical calculations are unchanged.
The final independent verifier is committed in 13ffc04.

All 16 known candidate trajectories reached a minimum height of 0.53 m, the
staging plane. None progressed below staging. The diagnostic sampled the first,
middle and last braking-hold inspection per parent, exactly 48 launches, and
tested the existing fastest full-task profile at 1.6 m/s in both directions.
It found a physically admissible collision continuation for all 48 sampled
plans under at least one member of the full actuator catalog.

| Backup delay and deceleration | Collision witnesses / sampled launches |
|---|---:|
| 0.04 s, 8 m/s^2 | 21 / 48 |
| 0.10 s, 8 m/s^2 | 48 / 48 |
| 0.04 s, 4 m/s^2 | 48 / 48 |
| 0.10 s, 4 m/s^2 | 48 / 48 |
| All actuator paths | 165 / 192 |

Each adversarial continuation copies the exact obstacle position and velocity
history through inspection, then moves radially to rest at the origin using
speed at most 4 m/s and acceleration at most 16 m/s^2. The vertical coordinate
stays in the unchanged slab. The independent verifier reads the serialized
trajectory rather than using its constructor. It passed all 48 witnesses with
zero exact-past error, zero sensor-support misses, zero construction exclusions
and all 48 sampled plans rejected by the causal supervisor. It also verified
the complete deterministic sample set, the executable robot prefix, nominal
motion limits, full continuous dwell and rest at home by the original deadline.

For each witness, the saved evidence contains its complete obstacle and robot
trajectories. The final audit contains every model's minimum clearance margin,
time of that minimum, first violation, fallback application time and home time.
The original failed JSON artifact and both earlier audit versions are retained.

These witnesses demonstrate a physical obstruction for the selected task and
fallback plans. Reducing conservatism in a reachable-set calculation cannot
make these same plans safe against every admissible continuation. This does
not rule out other policies, other speeds, other launch states or every real
workcell. It is numerical evidence with explicit tolerances, not a formal proof
of floating-point arithmetic or physical-system certification. It does not
alter the failed known-pilot gate.

Raw diagnostic evidence:
experiment_runs/continuation-control-1841-v1/obstruction-v2.json
experiment_runs/continuation-control-1841-v1/obstruction-independent-v4.json
experiment_runs/continuation-control-1841-v1/obstruction-attempts.json

Tracked diagnostic evidence:
experiments/receipts/continuation-control-1841-obstruction.json.gz
experiments/receipts/continuation-control-1841-obstruction-independent.json
experiments/receipts/continuation-control-1841-obstruction-attempts.json

### Diagnostic execution record

The successful analyzer ran on Windows 11, build 26300, with Python 3.13.14,
one worker and OMP, MKL and OpenBLAS thread counts all set to one. Its host
start and end were 2026-11-30 14:52:34.119570 UTC and 14:52:34.736329 UTC.
The final independent verifier ran from 14:56:12.270068 UTC to
14:56:13.656467 UTC on the same date. The authorized native SLAM study was
running concurrently, so these durations carry no isolated timing claim.

The first analyzer attempt exited with code 1 because a NumPy integer could
not be serialized. Its partial obstruction.json is preserved. The corrected
analyzer and initial verifier exited with code 0, as did the later verifier
with added sample, task-prefix and complete per-model time checks. This was a
serialization and audit-detail correction, without changing the pilot outcome,
adversary family or sample selection.

## Current decision

Retain the frozen baseline and all negative results. The brake/hold/resume
candidate is a verified development implementation without known productivity
improvement. No formal study, selector training, physical qualification or
release performance claim was opened by this experiment.
