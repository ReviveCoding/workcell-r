# Next research plan

## Decision rule

Do not invest in F1/F2 selection until at least one candidate satisfies the formal global G2 feasibility gate or an independently qualified operational benchmark is established.

## Status after the November 30 continuation

The registered brake/hold/resume pilot remained at 0/16 known completion.
Forty-eight sampled fast-task and fixed-backup plans have admissible physical
collision counterexamples. A tighter calculation alone cannot safely admit
those same plans. Further control work must change the executable path,
launch state or backup while retaining the benchmark, or supply independent
physical evidence for a separately qualified operational contract.

Serial arithmetic optimization reduced held-out controller p95 by 33.61%, but
230/311 decisions still exceeded 20 ms. Physical command receipt and brake-onset
measurements remain required alongside whole-path computation qualification.

Native capture identity has been corrected and checked through actual frame
replacement. Native replay metrics and map-specific scoring remain distinct
from complete producer qualification and measured task-frame anchors.

The current source, negative results, raw evidence hashes and recovery commands
are recorded in [the continuation checkpoint](CONTINUATION_20261130_RESULTS.md).
The research tracks below remain applicable; selector development stays gated.

## Track A: margin attribution

Goal: quantify how much each assumption contributes to the first clearance rejection and final outcome.

Counterfactual components:

- motion envelope
- actuator catalog
- sensor support
- planning and monitor timing
- geometry lower-bound approximation
- map and frame uncertainty

Deliverable:

- paired per-parent margin waterfall
- first-reject reason and time
- terminal outcome
- no policy behavior changes in the first diagnostic version

## Track B: actuator qualification

Goal: replace the full actuator catalog only when one-sided physical evidence supports a smaller set.

Required evidence:

- command request, receipt, and application timestamps
- load, temperature, voltage, current, and state information where available
- measured retreat or braking trajectory
- one-sided upper bound for delay
- one-sided lower bound for retreat deceleration
- validity period and out-of-support fallback

PHT may provide a utility or state representation. It may not directly provide physical authorization without attestation.

## Track C: operational and fault envelopes

Goal: define an operational envelope with an observable and qualified transition into the fault envelope.

Required elements:

- access-zone or mode-transition detector
- maximum detection delay
- operational motion support
- fault motion support
- complete backup from every admitted state
- transition audit trail

Simply replacing 4/16 with 2.5/8 is prohibited.

## Track D: global-envelope viability control

Goal: find a completed trajectory without narrowing the global envelope.

Candidate methods:

- backward reachable or viability set
- certified staging states
- commit windows for final descent, dwell, and return
- multiple retreat destinations
- phase-specific speed and acceleration
- protected wait and resume

## Track E: actual SLAM and object support

Goal: replace synthetic geometry with measured, synchronized evidence.

Required evaluation:

- online pose freshness
- ATE and RPE where ground truth exists
- map reset, relocalization, and merge events
- task-frame binding
- actual detector and depth residuals
- 3D support coverage and volume
- effect on completion, false permission, and unnecessary abort

## Track F: release study

After a feasible candidate exists:

1. freeze the candidate library
2. freeze physical and timing contracts
3. separate train, selection, calibration, certification, and final test parents
4. run F1 absolute HGB and F2 factorized opportunity/VOI
5. compare completion, risk, resource use, and timing
6. retain negative results
