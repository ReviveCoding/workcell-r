# Global-envelope viability on the vertical workcell axis

**Synthetic development evidence.** The pilot produced an infeasibility certificate for each of 24 independent parents under the registered single-snapshot commit rule. All 24 robots reached protected staging and safely returned home. None committed to the work plane. The certificate covers continuous descent and return profiles subject to the registered launch state and dynamics, including profiles outside the searched library.

## What a commit must establish

The benchmark is `v0.12-g2-global`, with frozen reference `v0.12-g2-extended`. Both formal baseline policies completed 0/400 known parents. In the B2 full-episode development study, even the mock fast-actuator arm completed 0/400 known parents under either policy. This experiment uses the full global catalog at every inspection. [Frozen facts](../docs/BASELINE_FACTS.md) · [B2 receipt](receipts/actuator-full-episode-v2.json)

| Quantity | Contract |
|---|---|
| Obstacle | Speed ≤ 4 m/s, acceleration ≤ 16 m/s², vertical slab ±0.08 m |
| Sensing | Action-0 observations, full added radius √3 × (0.025 + 0.010) m, joint history of up to ten captures, shared map influences, maximum capture age 0.2 s, observed-motion consistency and existing geometry tightening |
| Actuator support | (delay s, retreat acceleration m/s²) = (0.04, 8), (0.10, 8), (0.04, 4), (0.10, 4) |
| Robot | Vertical axis only, home 0.90 m, work 0 m, nominal acceleration magnitude ≤ 8 m/s², registered nominal and backup speed cap 1.6 m/s |
| Clearance | 0.400 m plus 0.005 m required margin |
| Task | Full parent-commanded dwell, 0.2–1.0 s at rest on the work plane, followed by rest at home by 5 s |
| Timing | First inspection at action-0 query start + 0.020 s, planning reservation 0.020 s, monitor interval 0.100 s, zero dispatch jitter. Consecutive inspection starts are 0.120 s apart. |
| Execution model | B2 reserved-time synthetic schedule. Wall-clock planning overruns are measured separately. The realized supported-domain retreat is (0.04, 8). |

The terminal safe set is rest at protected home. Any resting height at or above 0.485 m has geometric separation from the slab. The controller uses 0.530 m for protected staging and requires a live permit covering a complete retreat. A task-complete terminal additionally requires the full uninterrupted dwell and timely home return. A return from staging earns a safe abort.

The registered controller can wait at home, move to staging at 0.6 m/s, hold there across inspections, and resume from rest at home or staging. It checks a complete final descent, dwell, return and all delayed backups against the evidence available at commit. Each live inspection still requires a new physical permit. The model supplies no lateral waypoint.

## Backward reachability and the continuous exclusion

The state contains height, signed vertical speed, remaining time, task phase, protected status, the obstacle support and its reference time, and the full actuator catalog. At inspection the causal estimator forms its existing 3D ball intersection. Projecting each ball onto the horizontal plane gives a lower bound on the obstacle's distance from the robot axis. The largest of these lower bounds, clipped at zero, is the initial radial gap. The velocity balls bound the initial speed norm. The abstraction allows all azimuths and the entire vertical slab. Over elapsed time it reduces the gap by the integral of the initial speed bound growing at 16 m/s² up to 4 m/s. The gap stops at zero. This discards direction and position–velocity dependence and enlarges occupancy.

Two computations use that state.

1. **Sufficient path test.** Starting at the completed home terminal, pull back through each return edge, the full dwell edge, and each descent edge. Return caps are 0.8, 1.2 and 1.6 m/s. Descent caps are 0.4, 0.6, 0.8, 1.2 and 1.6 m/s. Edges use the repository's continuous rest-to-rest kinematics. For a candidate, intersect the predecessor with the four complete backup paths from each scheduled inspection, using the same commit snapshot. Search stops at the first physically permitted candidate. The continuous supervisor checks every selected staging, hold and commit command and revalidates the lease at release. A missed renewal triggers the last permit's scheduled fallback.
2. **Necessary crossing test.** Grant the robot instantaneous access to the lowest registered staging height at every inspection, even when it is actually at home or moving. From rest, the fastest rest-to-rest descent from 0.530 m takes 0.53125 s. Add the 0.020 s reservation and the parent's full dwell. Every completed path must still be at height zero at the end of that dwell, then cross 0.20 and 0.35 m on its return. The checker computes the earliest possible time at each crossing. The projected gap can only decrease, so the abstract minimum separation there gives an **upper bound on the separation any later crossing can guarantee**. A strict upper bound below 0.405 m excludes that inspection. An optimistic home time past 5 s excludes it and every later inspection.

The terminal test is pulled back along the actual piecewise-quadratic edges. Each knot interval is partitioned into time cells. Within a cell, the midpoint speed plus acceleration times the half-width bounds the maximum speed. Rounding that bound up and rounding both swept-height faces out encloses every trajectory point. The minimum height separation over that enclosure and the radial gap at the latest time give the cell's lower distance bound. Only ambiguous cells split, halving the time, height and speed steps at each level. A midpoint strictly inside the forbidden region supplies a blocking witness. Cells still ambiguous at the finest resolution remain unresolved. The numerical pad is 10⁻⁹ in the corresponding SI units. Binary64 kinematics retain the repository's continuity tolerances. The exclusion verifier recomputes crossing arithmetic at 50 decimal digits.

The verifier also checks a stronger witness in the original 3D outer support. At the earliest possible dwell end it tests the origin against **every** packet and velocity ball. A ball radius then grows at least as fast as its center can move if its radius derivative exceeds the center speed. For this model the radius derivative is nondecreasing. Positive slack and growth bounds therefore keep the origin inside every ball, and inside the slab, through 5 s. This checks a limitation of the latched occupancy representation before radial projection. Membership in these time-indexed outer sets does not establish a dynamically consistent adversarial obstacle trajectory.

A parent is `VIABLE` after a supervised, continuously scored full completion. `INFEASIBLE_WITHIN_REGISTERED_ABSTRACTION` requires coverage of every possible launch tick through a terminal deadline cut, including the explicit invalid-evidence admission gate. Any remaining opportunity without a complete witness yields `NUMERICALLY_UNRESOLVED`. A grid miss, a rejected candidate or a failed fallback test alone cannot produce an infeasibility certificate. The scope leaves open feedback policies that use new observations *after* committing to complete an initially uncertifiable suffix, moving launches, other staging sites, and stronger joint support representations.

## Exact fixtures and resolution

| Stopped height, radial gap zero | Exact clearance relative to 0.405 m | Coarse | Primary | Fine |
|---|---:|---|---|---|
| 0.484 m | −1 mm | Blocked | Blocked | Blocked |
| 0.485 m | 0 mm | Unresolved | Unresolved | Unresolved |
| 0.488 m | +3 mm | Unresolved | Safe | Safe |
| 0.510 m | +25 mm | Safe | Safe | Safe |

Primary cells start at 10 mm, 0.1 m/s and 20 ms, refining to 2.5 mm, 0.025 m/s and 5 ms. Coarse cells double each initial step and fine cells halve each step, both with the same fourfold refinement limit. The exact stopping fixture at +3 mm illustrates the cost of coarse resolution. Further tests cover an interior collision between safe endpoints, acceleration saturation, delayed evidence, evidence loss during execution, and a distant obstacle for which all catalog backups and a full supervised completion succeed.

## Development results

| Roster | Independent parents | Started | Completed | Failed | Safe abort | Deferred | Completion / all | Failure / all | Failure / started |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Smoke | 4 | 4 | 0 | 0 | 4 | 0 | 0% | 0% | 0% |
| Pilot | 24 | 24 | 0 | 0 | 24 | 0 | 0% | 0% | 0% |

Smoke used two nominal and two joint-shift parents. Pilot used twelve of each. Namespaces 1450 and 1451 produced 28 unique seeds, with zero matches among the 2,989 historical identifiers checked. The three pilot resolutions reuse the same 24 parents. All three gave identical classifications and outcomes.

| Primary resolution | Captures used | Physical guard calls | Controller calls | p50 ms | p95 ms | p99 ms | Calls over 20 ms | Future-information uses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Smoke | 267 | 101 | 105 | 90.61 | 103.52 | 108.72 | 98 | 0 |
| Pilot | 1,544 | 588 | 614 | 81.37 | 110.69 | 121.67 | 576 | 0 |

Captures count distinct IDs used within each parent, summed over parents. Timing pools wall-clock inspection samples on the development host and includes certificate construction. The selector had zero calls and zero deadline misses. Its percentiles are undefined. The measured controller exceeded the reservation on 576/614 pilot calls. The execution evidence applies to the simulated timing contract.

The 614 pilot inspections yielded 588 work-plane crossing exclusions, two stale-evidence exclusions and 24 terminal deadline exclusions. All 588 crossing witnesses also put the origin inside **every original 3D ball** through deadline, with at least 0.687 m of ball-radius slack. The nominal and joint-shift groups each had 12 safe aborts, zero completions and zero unresolved parents. No pilot result depended on exhausting a finite trajectory library or reaching a cell-refinement limit.

For example, parent `14385251445947150543` was at rest at staging at its 0.817207 s inspection. Its radial gap was 0.252908 m and its full dwell was 0.438726 s. Even the fastest registered descent could finish dwell only at or after 1.807183 s. At that time the origin was inside all 18 original support balls. The least slack was 3.788 m. This explains why adding another speed profile could not supply the required commit certificate on that inspection.

**Gate decision.** Success B was met on the smoke and pilot parents for this abstraction. The registered expansion trigger required at least one supported pilot completion, zero scored failures and zero future-information uses. Zero pilot completions closed the trigger. The known-400 and out-of-bounds-200 evaluation did not run. Success A has no new measurement. The reported evidence is confined to the specified synthetic parents and launch rule.

## Receipts and reproduction

The tracked receipt contains each seed, classification, outcome and deterministic SHA-256 certificate digest, the grid fixtures, per-domain results, measured timings and source hashes. Each raw parent file contains the inspection clock, frozen packet references and map epochs, radial support, crossing witnesses, selected trajectory knots, per-model fallback descriptions, lease deadlines, realized backup path and staging state. A null earliest viable commit means that no full supervised completion was witnessed. A plan digest and its application time, delay and deceleration identify each backup trajectory using the registered retreat routine. The benchmark's frame is the synthetic workcell axis and all timestamps use the simulator clock. [Tracked receipt](receipts/global-viability-v2.json)

Run the following commands from the repository root in the pinned Python environment.

```powershell
python -m pytest -q src/workcell_r_v12/tests/test_global_viability.py
python experiments/verify_global_viability.py
python experiments/verify_global_viability.py --raw experiment_runs/global-viability-v2/verified-study
python experiments/resume_global_viability.py --output experiment_runs/global-viability-v2/reproduction
python workcell.py test
python workcell.py preflight
python workcell.py verify-baseline
```

The focused verifier regenerates deterministic certificates from the seeds. Supplying the raw directory additionally checks archived wall-clock measurements. The runner creates a fresh output directory, freezes LF-normalized source hashes before smoke and checks the lock before and after each roster. The final lock digest was `2ce27233c264b9d49f83e14946772b4cf67df4a0a2639744541aa3c7d4a7bd1b`.

The initial run remains under `experiment_runs/global-viability-v2/study`. Its decimal verifier encountered an integer zero when both distance components vanished. The corrected run added the original-ball witness audit and repeated the same seeds and physical decisions under a new source lock. Only `verified-study` contributes to the tables above.

Validation passed 11 focused tests and the full suite of 173 tests plus 9 subtests. Preflight passed, and baseline verification passed 28 checks over 31 files. Four deliberately altered certificates with recomputed digests were rejected for a missing inspection, excessive crossing distance, fabricated ball slack, and a missing actuator branch. The first sandboxed full-suite invocation encountered a Windows temporary-directory access error in an existing test. The complete rerun with access to that directory passed.

Use the same command with `--resume` to continue an interrupted run created with this runner. Completed parents are validated against the run protocol and their compressed-file hashes. The original `run_global_viability.py` remains available to replay the frozen release.
