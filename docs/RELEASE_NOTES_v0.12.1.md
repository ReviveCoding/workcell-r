# Workcell-R v0.12.1 research prerelease

Date: 2026-11-30.

This release distributes the November 30 research checkpoint with revised
documentation and environment validation. It preserves the recorded experiment
outcomes, their source identities, and their limitations. The distribution tag
does not constitute a new experimental evaluation.

## Native RGB-D replay

A producer publication defect could change capture identity when map creation
replaced the current frame. The corrected path preserves the submitted image
identity and publishes an invalid pose for a replaced frame. The original
mismatch check remains active.

The original crash case completed with all 577 inputs retained. The subsequent
corrected-binary matrix completed all 60 runs with return code 0, and every run
passed raw packet, identity, clock, input-conservation, and artifact audits.
The matrix covers two TUM RGB-D scenes, blackout durations of 0, 0.5, and 2 s,
five queue/decode configurations, and two repetitions.

| FIFO comparison | Synchronous decode | Asynchronous decode |
|---|---:|---:|
| Runs | 12 | 12 |
| Processed / registered inputs | 7,026 / 7,026 | 7,026 / 7,026 |
| Mean fresh-valid availability | 64.27% | 94.31% |
| Median run-level publication-age p95 | 404.24 ms | 49.47 ms |

Fresh-valid availability requires a valid online pose with capture age at most
200 ms on a 50 ms decision grid. The availability gain is 30.04 percentage points.
These are descriptive paired results across repeated conditions from two scenes.
They do not establish
general accuracy superiority or performance across sixty independent
environments. The earlier binary's 25 successful runs are excluded.

Accuracy is scored within observed map segments. Separate segment alignment
can hide inter-map drift and does not establish a continuous physical task
frame. Complete producer qualification and independently measured task-frame
anchors remain unavailable.

Evidence: [native report](NATIVE_CONTINUATION_20261130.md) and
[numerical receipt](NATIVE_CONTINUATION_RESULTS_20261130.json).

## Numerical performance

Optional serial kernels reduced controller p95 from 216.536 ms to 143.768 ms,
a 33.61% reduction, across 311 paired decisions from twelve held-out synthetic
parents. Every recorded release, path, fallback, and terminal outcome matched
the reference. The observed maximum guard-margin difference was zero.
Compilation warmup, approximately 0.825 s, was recorded separately.

The 20 ms computation requirement remains unmet: 230/311 optimized decisions
exceeded it. Fresh sensor-to-dispatch p95 fell from 98.263 ms to 65.041 ms,
but all twelve calls exceeded 20 ms. The independent software watchdog signaled
fallback for all twelve slow planning calls and six forced stalls; its observed
deadline lateness prevents a deterministic timing claim. Physical command
receipt and brake-onset measurements remain unavailable.

This is a measured arithmetic improvement in the reference controller. It is
not an observed increase in task completion or a measured speedup of the new
brake/hold/resume candidate.

Evidence: [timing report](../experiments/CONTINUATION_TIMING.md) and
[receipt](../experiments/receipts/continuation-timing-v2.json).

## Controller feasibility

The causal brake/hold/resume candidate retains the full declared motion and
actuator envelope, 0.4 m clearance plus 0.005 m margin, complete dwell, and
return to rest at home within 5 s. It replans from the executed state and grants
motion only after the full supervisor and current evidence checks pass.

Both the candidate and its paired baseline completed 0/16 known pilot tasks,
with zero scored failures and sixteen safe aborts each. The candidate completed
1/4 out-of-bounds tasks; that result did not open the formal advancement gate.
The frozen global benchmark remains 0/400 for F0 and 0/400 for FEXP. F1/F2
selector development remains gated on global feasibility.

A separate saved-record diagnostic constructed admissible obstacle continuations
for 48 sampled fast-task and fixed-backup plans. Every sampled plan had a
catalog-model continuation violating the 0.4 m modeled separation requirement.
The diagnostic concerns those plans and modeled separation, not observed
physical contact or an impossibility proof for every controller.

The older MA-T and MAST results, 72/400 and 76/400 completed tasks, remain
development counterfactuals under changed assumptions. Both recorded 24/200
out-of-bounds failures.

Evidence: [control report](CONTINUATION_CONTROL_20261130.md),
[baseline facts](BASELINE_FACTS.md), and [claim boundaries](CLAIM_BOUNDARIES.md).

## Verification

The recorded integrated checkpoint passed 230 tests and 9 subtests, frozen
baseline verification, and environment preflight. Native publication checks,
the assertion-enabled queue check, and the raw replay audits are documented
separately. Source and frozen-baseline preservation checks also passed.

Those counts describe the research checkpoint. Checks run on this distribution
have their own execution records; this release note does not substitute a
historical receipt for current validation.

Evidence: [consolidated results](CONTINUATION_20261130_RESULTS.md) and
[independent review](CONTINUATION_20261130_REVIEW.md).

## Prerequisites and included material

Python 3.12 and 3.13 are supported. The recorded Windows validation used
Python 3.13.14. The optional compiled path requires Numba 0.63.1 and llvmlite
0.46.0. Native replay additionally requires a compatible Linux C++ build
environment, the pinned ORB-SLAM3 dependencies, vocabulary, and original
TUM RGB-D inputs.

The source distribution contains source, frozen baseline results, reports, and
selected receipts. A separate release evidence export contains the selected raw
continuation files listed in its manifest. Full original archives, RGB-D images,
native executables, and external dependencies remain external. Original registered
Git histories and complete evidence remain in the existing local research
checkpoint. Historical commits named in the reports are not promised as
downloadable objects in this distribution. See
[distribution contents and provenance](DISTRIBUTION.md).

Historical reproduction requires the matching registered source, environment,
and input hashes. New studies must register the current source and use a fresh
output directory. See the [README](../README.md),
[contribution rules](../CONTRIBUTING.md), and
[checkpoint recovery guide](CONTINUATION_20261130_RECOVERY.md).
