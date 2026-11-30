# Workcell-R v0.10 SLAM recovery and task-frame validity

This track improves the connection between online SLAM output and downstream
task permission. It preserves the v0.9 source, binary, data and results.

## Implemented contracts

`contracts.py` provides a causal native `online.csv` reader, a task-frame
lifecycle gate, explicit external registration bindings, and recovery metrics.

The gate accepts a task pose only when the latest publication is available,
tracking is OK, the capture is fresh, the map snapshot is unchanged, an atomic
pose-map producer contract is present by default, and a current independently
validated task-frame transform binds the exact map revision and lifecycle epoch.

Invalid tracking, stale data, map identity/revision changes and expired bindings
revoke permission. A later OK pose does not silently restore the previous binding.
No identity transform is invented after a map reset. Evaluation ground truth is
not an accepted binding source. A caller supplying a registration must own the
independent evidence behind it; this API does not prove that evidence is correct.

The existing native producer samples map counters before and after tracking.
These are diagnostics, not atomic pose-map evidence. Its publications therefore
carry `atomic_pose_map=False`. The default gate blocks them from task permission.
An explicit `require_atomic=False` mode is available for diagnostic replay and
labels successful decisions `diagnostic_snapshot_only`. It is not hardware
authorization or a safety guarantee.

No independent workcell registration is provided in the public RGB-D dataset.
Actual-study task-frame readiness is consequently zero, even if fresh tracking
recovers. The software contract is implemented and tested; real registration and
atomic producer integration remain external measurement dependencies.

## Registered actual-image experiment and preserved failed attempts

`recovery_study.py` uses the same frozen instrumented official ORB-SLAM3 native
binary as v0.9. It actually decodes and tracks TUM freiburg2_desk images.

- Same 30-second input clip and 10-second blackout onset for both fault lengths.
- RGB and depth become zero during a 0.5-second or 2-second interval.
- FIFO and latest-at-service-start queues each run twice.
- Queue and fault-length order are reversed in the second repeat.
- Capture timestamps, original camera settings and SLAM algorithms are unchanged.
- No viewer is opened. Images are reused read-only through symlinks.
- The protocol and source/input/binary hashes are saved before the first run.

The first 30-second FIFO run ended with SIGKILL after 238.967 seconds. Its protocol,
partial native outputs and failure receipt remain in `results`. It did not produce
the normal completion metadata or final trajectory, so it is not counted as a
completed experiment. High shared-host load was observed, but the exact kill
cause was not established; unavailable OOM counters are not evidence of OOM.

`resource_recovery_study.py` registers a separate 20-second clip in
`resource_results`. The blackout onset, lengths, queue policies, binary, camera
settings and order reversal remain identical. The reduction is a resource-bound
adaptation after a failed run, not a successful-result-selected time window.
The failed original run is not pooled into the follow-up's metrics. Missing
recovery within the shorter observation interval remains censored.

The first 20-second follow-up run also ended with SIGKILL, after 38.874 seconds,
immediately after vocabulary loading and during Atlas initialization. No online
pose log or completion metadata was produced. The cause is not established. No
further unchanged native retries were launched in those resource conditions.
Both attempts and protocols are preserved as incomplete experiments.

## Completed native retry after a documented resource change

Available host memory subsequently rose from about 1.34 GB to over 5 GB and
observed load average fell from roughly 28–33 to 5.8. `resource_retry.py` records
that change, freezes a separate protocol and reuses the exact registered
20-second physical/evaluation plan. It changes only the output/provenance and
the description of shared-host execution. It does not change the binary,
camera settings, input window, blackout, queue policy, order or metric thresholds.
Cgroup limits were unavailable, so absence of a restrictive cgroup was not proved.

The retry enforces a 3.5 GB available-memory preflight guard, a 0.6 GB running
guard and stop-on-first-failure. All eight native runs completed in
`resource_retry_results`, with zero retry failures. The two earlier failed
attempts remain separate. The full original-workspace verifier passes 27,025
checks. Runtime was 25.437–31.360 seconds per process; minimum sampled available
memory was 4.59 GB. A streamed parent study ran concurrently, so this is not a
dedicated-host performance claim.

For the 0.5-second fault, latest recovers its first fresh pose after 0.056571 and
0.059360 seconds. FIFO resumes OK tracking but has no fresh recovery through
the recorded end in either repeat. For the 2-second fault, all four runs start
a new map. Latest improves whole-window fresh coverage, but its first fresh
recovery is not earlier than FIFO. The task-frame gate remains closed in all
runs because independent registration and atomic pose-map evidence are absent.

Freshness is not an accuracy win: on common capture timestamps, latest has
slightly larger online translational RPE in all four comparisons. Global ATE
after the 2-second fault is about 0.9 m and includes map-reset discontinuity.
The Korean report gives all per-repeat frame, freshness, ATE and RPE results.

The implemented gate is separately verified by 18 focused unit tests and replay
of 15,150 previously measured publications from all ten v0.9 real SLAM streams.
This replay passes 30,340 checks and is explicitly identified as reuse of existing
measurements. It does not count as a new native SLAM experiment.

The outcome distinguishes first OK publication, first fresh OK publication,
first fresh publication with unchanged map snapshot, and externally registered
task-frame readiness. Missing recovery events are right censored at the observed
stream end. First recovery does not imply sustained recovery.

The eight runs describe one public scene. They do not estimate independent-scene
success probability, mobile performance, real detector quality, or physical
robot safety. The two repetitions do not eliminate shared-host load differences.
There is no matched no-fault control, so absolute blackout damage is not isolated.

Online and final ATE/RPE are scored separately. FIFO/latest common-timestamp
comparisons use identical capture timestamps and GT associations, but each
trajectory gets its own fixed-scale SE(3) alignment. GT is read only after native
tracking. Global ATE spans any map resets and therefore also reflects failures
to maintain the original coordinate frame; it is not purely within-map drift.

## Commands

Run the following audits from a disposable extracted workspace root, keeping
`workcell_r_v09` and `workcell_r_v10` as siblings. They need the small included
logs, reference poses and source files, not images or the native executable:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q workcell_r_v10/tests/test_slam_contracts.py
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.replay_contracts
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.verify_recovery_logs_portable
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.rescore_accuracy_portable
```

The original receipts remain in the package. Run audits in a disposable copy:
each writes its own receipt in the corresponding result directory.

The portable raw audit returns `RAW_LOG_PASS`; it explicitly lists absent
external native prerequisites and never reports native reexecution as verified.
Its check count can differ from the original-workspace run because excluded
external assets cannot be hashed. The portable accuracy audit returns
`ACCURACY_RECOMPUTATION_PASS`: 541 checks over 32 per-run and common-timestamp
metric blocks, with zero numeric difference in this environment. It recomputes
online/final ATE/RPE from the saved poses and official evaluation-only GT using
the hash-checked frozen v0.9 evaluator. It is score reproducibility, not an
independent implementation of ATE/RPE or a new tracking experiment.

The four commands were also executed in an isolated temporary relocation
containing only 171 inventory-listed regular files. All passed. That relocation
retained the native executable as an explicitly unverified external prerequisite;
it did not contain the original RGB/depth images or vocabulary. The original
receipts were untouched. `portable_validation/verification.json` preserves this
check and its exact input-inventory snapshot; the final inventory additionally
includes these validation receipts.

The stronger original-workspace check also verifies frozen native prerequisites:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.verify_recovery --results-dir workcell_r_v10/real_slam/resource_retry_results
```

It requires the original asset paths and is not an image-free portable command.
Frozen protocols and command receipts retain their absolute paths as provenance.
Do not edit them to force missing-source checks to pass. Registered outputs are
immutable; failed/partial runs cannot be silently overwritten. A new tracking
run needs restored images, a matching native executable and dependencies, and a
separate registration/output directory.

Packaging must not follow `inputs/rgb`, `inputs/depth`, `resource_inputs/rgb` or
`resource_inputs/depth` symlinks. Associations,
raw native logs, metrics, contracts and verification are compact. The referenced
v0.9 artifacts are prerequisites for rerunning actual tracking. The exact portable
input inventory is `workcell_r_v10/results/slam_portable_inputs.json`, or
`../results/slam_portable_inputs.json` relative to this directory.
