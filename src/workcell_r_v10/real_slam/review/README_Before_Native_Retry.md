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

## Registered actual-image experiment and resource-limited follow-up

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
further unchanged native retries were launched. Both attempts and protocols are
preserved, and neither planned eight-run study is complete. The new matched
latest-vs-FIFO fault effect is therefore not an available empirical result.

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

Run from the project workspace root, with the v0.9 binary and image data present:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q workcell_r_v10/tests/test_slam_contracts.py
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.replay_contracts
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.resource_recovery_study prepare
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.resource_recovery_study run
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.resource_recovery_study score
PYTHONDONTWRITEBYTECODE=1 python -m workcell_r_v10.real_slam.verify_recovery
```

Registered outputs are immutable. The runner resumes completed matching runs and
refuses to overwrite partial or failed runs. A changed implementation or protocol
requires a separate new experiment.

Both current native attempts contain failed runs, so their `run` command now
refuses to silently retry. `score` and `verify_recovery` require all eight complete
native outputs and are not runnable as completed-study verification yet. Resolve
the resource issue and register a separate experiment before a new native run.

Packaging must not follow `inputs/rgb`, `inputs/depth`, `resource_inputs/rgb` or
`resource_inputs/depth` symlinks. Associations,
raw native logs, metrics, contracts and verification are compact. The referenced
v0.9 artifacts are prerequisites for rerunning actual tracking.
