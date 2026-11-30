# Contributing to Workcell-R

The research objective is to improve verified workcell completion while
preserving explicit physical, timing, evidence, and evaluation contracts.
Read [baseline facts](docs/BASELINE_FACTS.md),
[claim boundaries](docs/CLAIM_BOUNDARIES.md), and the
[research plan](docs/NEXT_RESEARCH_PLAN.md) before changing experiment behavior.

## Preserve the benchmark

The canonical baseline is `v0.12-g2-extended`.

| Contract | Value |
|---|---|
| Obstacle speed | At most 4 m/s |
| Obstacle acceleration | At most 16 m/s² |
| Actuator delay/deceleration catalog | (0.04 s, 8 m/s²), (0.10 s, 8 m/s²), (0.04 s, 4 m/s²), (0.10 s, 4 m/s²) |
| Sensor support | Full frozen inflation |
| Clearance and additional margin | 0.4 m and 0.005 m |
| Task | Full dwell, followed by return to rest at home within 5 s |

F0 and FEXP each completed 0/400 known tasks in the formal global evaluation.
The MA-T and MAST development counterfactuals completed 72/400 and 76/400 under
different assumptions; both recorded 24/200 out-of-bounds failures. These
results are distinct from physical qualification and release evidence.

Keep the following rules when developing a candidate:

1. Preserve the physical envelope, clearance, margin, deadline, dwell, and
   home-return semantics under the same benchmark identifier. A narrower
   operational contract requires independent qualification evidence and a
   distinct benchmark identity.
2. Keep learned confidence, PHT scores, ABC residuals, and conformal intervals
   separate from physical authorization. Statistical evidence alone cannot
   shrink the deterministic support checked by the supervisor.
3. Preserve capture, availability, and recomputation times; map epochs; frame
   identity; provenance; actuator assumptions; and permission expiry.
4. Keep negative results and failed attempts. Do not delete or relabel outcomes
   to improve reported metrics.
5. Count independent parents separately from policy rows, frames, decisions,
   and repeated runs. Report known and out-of-bounds populations separately.
6. Evaluate out-of-bounds outcomes at case level before making a robustness
   claim. Zero observed failures is not a zero-risk guarantee.
7. Validate freshness, map consistency, and physical task-frame registration
   separately from SLAM tracking status.

## Register before evaluating

Freeze the candidate, dependency requirements, physical and timing settings,
sample definitions, comparison policies, endpoints, and advancement rule before
launching its evaluation. Check historical and reserved parent identifiers for
overlap. Use a new output directory and retain every earlier attempt.

Record the exact source identity and artifact hashes. A repair after evaluation
starts needs an explicit account of the affected results and a new registration
when required by the protocol. A later maintenance or distribution change does
not retroactively change the source identity of a completed study.

Historical registration commits and complete raw archives are preserved in the
original local research checkpoint. This distribution has its own history.
Do not assume that a historical commit named in a receipt can be checked out
from this repository. Obtain the matching checkpoint for historical reproduction,
or register a new study against the current source.

## Development gates

- A formal global G2 candidate must meet its registered feasibility gate before
  F1/F2 selector development proceeds. A separately qualified operational
  benchmark must have its own assumptions and advancement rule.
- Actuator or operational qualification must retain provenance, validity
  intervals, support checks, and fallback outside the qualified region.
- Controller changes must preserve executable prefixes, complete task semantics,
  and the declared fallback contract.
- Native SLAM studies must report online pose freshness, ATE/RPE where ground
  truth exists, resets, relocalization, and task-frame readiness. Offline pose
  alignment does not establish a physical task frame.
- Physical robot execution, mobile execution, original PHT-LSTM evaluation,
  and actual ABC detector integration require their own evidence. The native
  RGB-D continuation is a separate development study.

## Validation and reporting

Run the applicable checks in the intended environment:

```bash
python workcell.py test
python workcell.py verify-baseline
python workcell.py preflight
```

Install `requirements-kernels.txt` when a change depends on the compiled numerical
path. Confirm that the compiled implementation is actually exercised. Add focused
checks for material behavior changes, and independently audit saved experiment
outputs where the protocol requires it. Review source, baseline, and experiment
changes before merging.

Normal baseline verification restores the receipt's bytes but may change its
modification time. Use a separate copy when validating an archival checkpoint;
see the [recovery procedure](docs/CONTINUATION_20261130_RECOVERY.md).

Every new performance report should identify:

- Benchmark, source, environment, dataset provenance, and evidence class:
  development, counterfactual, certification, or final test.
- Independent parent counts and the started, completed, failed, safe-abort,
  and deferred outcomes.
- Completion over all parents; failure over all parents and over started
  parents; paired gains and losses when policies share parents.
- Observation and guard counts, physical envelope, actuator set, sensor
  support, timing assumptions, and full task semantics.
- Controller and selector p50, p95, p99, and deadline misses, with compilation
  or startup costs separated from warm measurements.
- Preserved failures, missing evidence, qualification status, and the checks
  actually completed. Test counts are not counts of physical trials.

## Repository layout

| Path | Contents |
|---|---|
| `src/` | Preserved and active Workcell-R source packages |
| `baselines/v0.12_g2_extended/` | Frozen result files and verification receipts |
| `experiments/` | Study entry points, registrations, reports, and selected receipts |
| `configs/` | Declared physical and evaluation settings |
| `docs/` | Results, evidence boundaries, and research decisions |
| `scripts/` | Environment checks, verification, manifests, and recovery |
| `local/` | Local runtime and machine-specific data, excluded from Git |
