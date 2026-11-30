# Native RGB-D continuation, 2026-11-30

## Purpose and scope

Complete the previously interrupted two-scene native replay study after fixing a producer publication defect. This is development evidence from public RGB-D sequences. It does not qualify a physical workcell, task coordinate frame, or all concurrent ORB-SLAM3 map writers.

The preserved predecessor completed 25 native runs and failed on attempt 26, fr2_desk_fault2000ms_sync_fifo_r0, with return code -6 and producer capture mismatch after creation of a new map. Its protocol and raw output remain unchanged.

## Root cause

The publication callback ran at the end of Tracking::Track while holding its original source-map update lock. The callback read frame ID and capture time from mCurrentFrame. CreateMapInAtlas replaces that object with a default Frame before returning, and the pinned Frame default constructor does not initialize those identity fields. The callback therefore read an identity that no longer belonged to the submitted image, including potentially uninitialized values.

The correction preserves the image identity at entry. A lazy identity accessor does not inspect a replaced frame. A reset publishes the original request identity with pose_valid false. The original producer capture mismatch check remains active. Additional runtime assertions reject nonmonotone publication sequence and any valid pose lacking consistent frame identity, a current source map, or the source-map lock.

The publication records request frame ID and capture time, frame replacement, frame identity consistency, source-map identity, source-map revision, and source-map-current status. The invalid packet retains the source map under which the tracking operation ran. It does not attach an old pose to the newly created map.

## Reset and lifetime review

The pinned Tracking::Track body has no direct assignment to mCurrentFrame. Its CreateMapInAtlas calls perform the relevant default-frame replacement. The flag mbCreatedMap is set false before the source-map lock and true by CreateMapInAtlas. System::Reset and System::ResetActiveMap only schedule flags under the reset mutex. Their reset work runs at the next System tracking entry. Atlas::CreateNewMap retains the previous map as a stored map rather than deleting it during the callback.

This focused review does not establish that every map writer and external entry point satisfies the producer contract. actual_ORB_atomic_qualification remains false.

## Frozen experiment design

- Two independent scenes: TUM fr1_xyz and fr2_desk.
- Twenty-second clips, using associations built from actual RGB and depth timestamps.
- Blackout starts at 10 seconds and lasts 0, 0.5, or 2 seconds.
- Five queue/decode configurations: synchronous FIFO, synchronous latest, asynchronous FIFO, asynchronous latest, and asynchronous freshness/gap scheduling.
- Two repetitions, with the first order forward and the second reversed.
- Sixty runs in one matrix, with one native process at a time.
- Decoded queue capacity 3, unchanged freshness and gap parameters.
- Ground truth is read only during post-run scoring.
- A separate replay of the original crash case must exercise a frame replacement and pass consistency audits before the matrix starts.

Every run uses the corrected binary. The predecessor's 25 successful runs are not pooled with corrected runs. Build, shared-library, source, patch, input, protocol, and output hashes are recorded. Each completed run is copied to its E-drive evidence directory before the next begins.

## Evaluation

Online pose accuracy is scored independently within each contiguous observed map segment. Each segment uses an offline rigid SE3 alignment with unit scale. One-second relative-pose pairs never cross map-segment boundaries. The report retains all segment metrics and combines squared errors using their scored observation counts. This avoids fitting one transformation across unrelated map origins. Per-map alignment can hide inter-map translation or rotation drift, so it does not establish continuity of a global world frame. Accuracy must be read alongside segment counts, map resets, retained and valid capture coverage, and the separate task-readiness status.

Policies are also compared on their exact shared valid capture-index intersection for the same scene, blackout, and repetition. The alignment remains an evaluation gauge; it does not recover the task frame.

Temporal metrics include publication age, decision-grid freshness, first and sustained fresh-valid recovery, release-to-decode delay, decoded-to-tracking delay, tracking time, decoded queue high-water mark, released-input backlog, retention/drop counts, and post-clip drain. Recovery observed after the registered clip is right-censored.

Operational records include explicit frame replacements, observed map transitions and revision changes, map-creation messages, and logged relocalization attempts and successes. Task-frame readiness is not evaluated because producer qualification and independently measured physical anchors are absent.

The independent raw audit checks request capture identity, sequence continuity, map/frame fields, CSV-to-packet pose agreement, artifact identities, clock causality, conservation of retained and dropped input IDs, summary counts, decoded capacity, and per-file hashes.

## Validation and results

Focused Python checks pass 10/10. They cover disconnected-map scoring, exclusion of cross-map relative-pose pairs, map-ID returns, recovery censoring, empty valid intersections, nonfinite metrics, input conservation with drops, and rejected timestamp, sequence, pose, and reset-valid inconsistencies.

The C++ publication self-test exercises lazy rejection of a replaced frame, mismatched frame ID and timestamp, scope-exit ordering under a source lock, and concurrent immutable-copy observation. These tests cover the helper contract rather than all ORB-SLAM3 concurrency.

The completed matrix and numerical results are reported below and in the compact result receipt.

The corrected native build passed the assertion-enabled C++ publication self-test. Its first Release queue self-test completed, but its assert-based checks were disabled by NDEBUG; the explicit assertion-enabled queue rerun subsequently passed after the matrix completed. Its executable SHA-256 is 9bc91e31d628f7e6830303da18f297d3e3f39a460140d3aa00221e080b5a090c. The first link attempt failed because the explicit dependency link path was absent; that failed receipt and log are preserved. Linking with the recorded deps/lib path completed successfully without recompiling or changing the producer sources.

The original crash case completed with return code 0 on the unchanged 577-row association file. It processed all 577 inputs, produced 485 valid online poses, and exercised one frame replacement and one map transition. All immutable-packet and raw-clock consistency checks passed. The replay is a separate regression and is not pooled into the comparison matrix.

The native source bundle, exact generated patch, build recipe, executable, producer shared library, 89 resolved non-system runtime dependencies, vocabulary, and package manifest are preserved under experiment_runs/native-build-20261130. System libraries and a compatible Linux environment are still required.

## Completed sixty-run comparison

All 60 registered corrected-binary runs completed with return code 0, and all 60 raw packet/count/clock/artifact audits passed. The 35,130 sensor-input opportunities are repeated observations from two scenes. They are not 35,130 independent environments. The separate crash regression is excluded.

The table averages freshness over twelve runs per policy and reports the median of the twelve run-level 95th-percentile ages and within-map RMSEs. Coverage uses valid online poses divided by all registered input pairs.

| Decode / queue | Fresh-valid decisions | Publication age p95 median (ms) | Within-map ATE median (m) | Within-map 1s RPE translation median (m) | Valid input coverage | Frame replacements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sync / fifo | 64.271% | 404.240 | 0.0111 | 0.0159 | 94.819% | 2 |
| sync / latest | 94.438% | 68.125 | 0.0113 | 0.0159 | 89.098% | 2 |
| async / fifo | 94.312% | 49.472 | 0.0110 | 0.0158 | 94.819% | 2 |
| async / latest | 94.521% | 49.404 | 0.0111 | 0.0161 | 94.634% | 2 |
| async / fresh_gap | 94.604% | 48.355 | 0.0111 | 0.0162 | 94.734% | 2 |

Per-fault results below average four runs per row, covering two scenes and two repetitions.

| Blackout (ms) | Decode / queue | Fresh-valid decisions | Publication age p95 median (ms) | Within-map ATE median (m) | Map segments | Frame replacements |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0 | sync / fifo | 47.625% | 1659.225 | 0.0110 | 4 | 0 |
| 0 | sync / latest | 99.688% | 77.182 | 0.0115 | 4 | 0 |
| 0 | async / fifo | 99.750% | 56.645 | 0.0110 | 4 | 0 |
| 0 | async / latest | 99.750% | 50.607 | 0.0110 | 4 | 0 |
| 0 | async / fresh_gap | 99.750% | 47.052 | 0.0112 | 4 | 0 |
| 500 | sync / fifo | 79.375% | 231.038 | 0.0112 | 4 | 0 |
| 500 | sync / latest | 96.688% | 67.061 | 0.0113 | 4 | 0 |
| 500 | async / fifo | 97.188% | 45.992 | 0.0110 | 4 | 0 |
| 500 | async / latest | 97.125% | 48.621 | 0.0114 | 4 | 0 |
| 500 | async / fresh_gap | 97.188% | 50.867 | 0.0112 | 4 | 0 |
| 2000 | sync / fifo | 65.812% | 296.781 | 0.0110 | 6 | 2 |
| 2000 | sync / latest | 86.938% | 53.529 | 0.0110 | 6 | 2 |
| 2000 | async / fifo | 86.000% | 45.291 | 0.0110 | 6 | 2 |
| 2000 | async / latest | 86.688% | 49.404 | 0.0112 | 6 | 2 |
| 2000 | async / fresh_gap | 86.875% | 53.913 | 0.0110 | 6 | 2 |

All per-run and per-map results, scored-count denominators, shared-capture intersections, backlog quantiles, and recovery outcomes remain in evaluation.json. The [compact numerical receipt](NATIVE_CONTINUATION_RESULTS_20261130.json) preserves summary values and artifact hashes.

No physical task-ready rate is reported. Producer qualification and external physical anchors remain absent. The map-segment alignment and logged event counts cannot establish global-map continuity or task-frame recovery.

### Host timing scope

The matrix ran on a shared host with one native process at a time. A single-worker control diagnostic overlapped at 14:52:34.119570–14:52:34.736329 UTC, and its final independent verifier ran at 14:56:12.270068–14:56:13.656467 UTC on 2026-11-30. A related validation/analysis process had a reported wall duration of 6.55 seconds, and earlier validation refinements may also overlap. Exact before/after Linux load values are retained per native run. These records do not establish equal host load or isolated deployment latency.

### Interpretation

Asynchronous FIFO is the clearest improvement in this study: it retains every input, as synchronous FIFO does, while increasing mean fresh-valid availability from 64.2708% to 94.3125%, a descriptive paired gain of 30.0417 percentage points across twelve repeated conditions. The median run-level publication-age p95 fell from 404.240 ms to 49.472 ms. Both policies processed all 7,026 registered inputs and produced 6,662 valid online poses. Their median within-map accuracy is similar; this study does not establish an accuracy improvement.

Asynchronous fresh_gap has mean fresh-valid availability 94.6042%, compared with 94.5208% for asynchronous latest. The 0.0833-percentage-point difference is small, while fresh_gap drops 20 inputs and latest drops 5. This evidence does not support automatic promotion of fresh_gap as uniformly superior.

Across all sixty runs, the audit covers 35,130 input pairs, 34,713 processed pairs, 417 dropped pairs, and 32,889 valid online poses. There are 70 observed map segments and 10 explicit frame replacements, with two replacements per queue/decode configuration. The logs report 31 successful relocalization messages. These counts describe the recorded replays and do not qualify a recovered physical task frame.

### Final assertion-enabled validation

After the entire matrix, the original queue fixture was compiled with /usr/bin/g++ -std=c++17 -O2 -UNDEBUG -pthread and completed successfully. Its output reports six queue configurations, exception propagation, source-scope ordering, and consistent synthetic packet reads. The compile and execution return codes are both zero; the test executable and output hashes are preserved in native-postmatrix-validation-20261130/queue_assertions_receipt.json. The replay wrapper hash was identical before and after this test.

A separate test-only commit adds -UNDEBUG to the CMake queue self-test target for future Release builds. The initial Release queue receipt remains classified as execution-only. This change occurred after the frozen source verification and does not alter the binary or the sixty experiment results. All full ORB map-writer and physical qualification flags remain false.
