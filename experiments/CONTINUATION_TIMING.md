# Continuation timing and numerical kernels

This study evaluates serial CPU acceleration while retaining the frozen physical
envelope, actuator catalog, guard algorithm and source-clock semantics.
It measures software work on the registered Windows host. No physical command,
receipt, brake onset or deterministic real-time guarantee is inferred.

## Changes

The optional arithmetic path compiles the dual coordinate update and sampled
monitor utility with Numba 0.63.1 and llvmlite 0.46.0. Fastmath and parallel
execution are disabled. The reference feasibility witness, empty-set checks and
long-double dual certificate evaluator remain unchanged. The same nonnegative
multipliers, iteration limits, multiplier cap, slab and ball supports are used.

PreparedNative owns the same two bounded caches as Prepared, with at most
32 entries per cache. Each instance belongs to one arrived snapshot. Cached
sets and distances are read-only. No evidence or permission survives into a
later snapshot. The additive ranking function preserves the original candidate
generation, shortlist, tie ordering and hysteresis; only sampled forecast
arithmetic is compiled. Forecast utility never grants permission.

## Registration and evaluation

The registration is experiments/registrations/continuation-timing-v2.json.
It seals all Python files in src and experiments, the frozen physical
configuration and dependency requirements. Evaluation refuses changed sources.

- Namespace 1830 contains focused diagnostic fixtures.
- Namespace 1831 supplies four functional parity parents.
- Namespace 1832 supplies twelve held-out timing parents, six nominal and six
  joint-shift, shared by both methods.
- Namespace 1720 was used for initial profiling only.
- Functional outputs are not used as timing qualification evidence.
- The prior certification and final-test rosters remain unused.

Whole-controller runs compare every release/path/fallback decision and terminal
outcome, with a 1e-10 m maximum permitted margin difference. Separate fresh
sensor-to-dispatch calls compare candidate order, utility and complete
actuator-catalog results. Parent order alternates reference/native and
native/reference. Warm compilation is explicit and its cost is recorded
separately; it is not hidden inside the steady-state latency estimate.

Qualification uses one execution worker and one independent software watchdog
process during watchdog probes. No native replay, heavy build or controller
experiment may run concurrently with qualification. The execution schedule
reserves that isolated interval. All misses and failed attempts remain in the results.

## Optional runtime

The pinned repository Python is used. The optional wheels are installed into
local/runtime so the shared environment is unchanged.

```powershell
python -m pip install --only-binary=:all: --no-deps --target local/runtime -r requirements-kernels.txt
python -m pytest -q src/workcell_r_v12/tests/test_continuation_kernels.py
python experiments/run_continuation_timing.py --register
python experiments/run_continuation_timing.py --stage functional --out experiment_runs/continuation-timing-v2/functional
python experiments/run_continuation_timing.py --stage qualification --out experiment_runs/continuation-timing-v2/qualification
```

Registration is committed before evaluating the registered rosters.
Output directories are exclusive and may not be reused. If a registered source
must change, retain the failed run and create a new registration version.

Numba's [official version matrix](https://numba.readthedocs.io/en/0.63.1/user/installing.html#version-support-information)
lists Python 3.10 through 3.14, NumPy 2.0 through 2.3 and llvmlite 0.46.x
for Numba 0.63.1. The current repository runtime uses Python 3.13.14 and
NumPy 2.3.5. This path requires no CUDA or GPU.

## Physical timing evidence

continuation_physical_timing.py accepts an optional
workcell-physical-dispatch-v1 manifest. Every unique trial must include clock
and calibration provenance plus planning-start, deadline, issue, receipt and
brake-onset timestamps. A referenced raw capture inside the bundle must match
the manifest values and SHA-256. Synthetic records and inconsistent clocks,
digests, repeated trials or reversed receipt/brake ordering are rejected.

Even valid measured observations remain offline evidence and issue zero
physical authorizations. Finite host or measured-device samples alone do not
establish a deterministic timing bound. With no supplied manifest the result is
BLOCKED_PHYSICAL_DISPATCH_DATA with zero observations and null latency metrics.

## Results

The registered evaluation and independent recount are complete.


### Executed evaluations

Registration v1, commit 2d786ecc3aad6452899fd0bc2c45bb3293072ef7,
preceded the four-parent functional run. It produced 105 paired decisions,
zero structural mismatches and zero observed margin differences. All four
parents safely aborted under both implementations. Its raw source-byte hashes
are retained with its outputs.

Before any held-out qualification input was evaluated, registration v2 at
commit 7177b3810d9f0de5f4e0bd7218d2a9c6b27ec1ba changed only the
source-lock representation to normalize CRLF and CR to LF. This makes the
registered source identities portable across clean checkouts. Numerical,
controller, physical-support and dataset code remained unchanged. Raw artifact
hashes still cover their original bytes.

The isolated qualification ran on 30 November 2026 from
14:45:27.4609085 to 14:46:35.8946177 UTC and exited successfully.
The twelve held-out parents generated 311 decisions per method. These decisions
are repeated observations nested within parents, not 311 independent trials.
The watchdog used the same twelve synthetic input parents.

| Measurement | Prepared reference | Serial native arithmetic |
|---|---:|---:|
| Controller p50 | 149.498 ms | 92.596 ms |
| Controller p95 | 216.536 ms | 143.768 ms |
| Controller p99 | 252.823 ms | 165.697 ms |
| Controller decisions over 20 ms | 250/311 | 230/311 |
| Fresh sensor-to-dispatch p50 | 58.593 ms | 44.170 ms |
| Fresh sensor-to-dispatch p95 | 98.263 ms | 65.041 ms |
| Fresh sensor-to-dispatch p99 | 111.428 ms | 76.292 ms |
| Fresh sensor-to-dispatch calls over 20 ms | 12/12 | 12/12 |
| Timely modeled permissions | 0/12 | 0/12 |

Controller p95 improved by 33.61 percent (1.506 times speedup).
Fresh sensor-to-dispatch p95 improved by 33.81 percent (1.511 times speedup).
The compilation warmup cost was 0.825 s, separate from the steady-state values.
Python process startup and module import are outside those latency samples.

Every paired release, path, fallback and terminal outcome agreed. The maximum
observed guard-margin difference was 0.0 m, within the registered 1e-10 m
tolerance. Both methods recorded twelve starts, zero task completions,
zero scored failures, twelve safe aborts and zero deferrals. Each recorded
299 modeled permissions, zero incomplete catalog permissions, zero future
reads and zero invalid or changed-epoch releases. This is an arithmetic
performance result, not a task-productivity improvement.

The software watchdog fired for all 12 actual slow planning calls and all
6 forced 45 ms stalls, with zero missing fallback signals. It did not fire
for the six 3 ms early completions. For actual planning, its fallback signal
arrived a median 5.083 ms and p95 10.428 ms after the nominal deadline,
with a maximum 11.737 ms lateness. Forced-stall p95 lateness was 12.615 ms.
No physical command was sent.

Decision: TIMING_NOT_PHYSICALLY_QUALIFIED. The 20 ms compute requirement still
fails, the software fallback signal is late, and physical command/receipt/brake
measurements are absent. The modeled timing reservation and physical guard
contract remain unchanged. The final test remains unused.

### Recount and artifacts

- Functional outputs: experiment_runs/continuation-timing-v1/functional
- Qualification outputs: experiment_runs/continuation-timing-v2/qualification
- Tracked receipt: experiments/receipts/continuation-timing-v2.json
- Recorded focused validation: 26 tests passed, zero skipped.
- Read-only independent recount: 199 source files, 16 sealed artifacts,
  twelve parent pairs and 311 decision pairs verified.

The independent recount checks source identities, artifact hashes, parent
membership, terminal outcomes, full-catalog permits, arrival ordering, latency
quantiles, deadline misses and watchdog counts. It does not rerun planning.

```powershell
python scripts/verify_continuation_timing.py --run experiment_runs/continuation-timing-v2/qualification
python scripts/inspect_physical_timing.py --out local/physical-timing-intake-next.json
python scripts/inspect_physical_timing.py --manifest path/to/measurement-bundle/manifest.json --out local/physical-timing-import-next.json
```

The first physical-intake call without a supplied manifest intentionally exits
2, with BLOCKED_PHYSICAL_DISPATCH_DATA, zero trials and null measured latencies.
No placeholder measurements are generated.

### Evidence required for physical timing

The existing real-actuator/PHT worktree already defines measured command
responses, complete retreat trajectories, condition metadata and device-disjoint
evaluation. That work remains the source for actuator support and PHT fitting.
This smaller entry point complements it with deadline-relative dispatch
observations and does not replace its contract.

Required external evidence includes the raw command/receipt/brake timestamps,
unique device/session/trial identities, a common calibrated clock or validated
clock mapping, clock uncertainty and instrument resolution, controller and
software versions, physical load/temperature/voltage conditions, and a measured
trajectory through braking and home return. The parser checks serialized
records and digest agreement. It cannot establish sensor provenance or issue
a physical attestation from an identifier alone.

The next computational bottlenecks are repeated trajectory state evaluation,
validated trajectory construction and repeated complete candidate/backup
checks. A development profile of the compiled path identified these residual
costs. Reducing the candidate set or weakening a guard was not used to obtain
the recorded speedup.
