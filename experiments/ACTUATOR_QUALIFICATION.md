# Track B actuator qualification

This report records the experiment at `a8cc423`. The current runtime evidence contract, permit reuse rules and verifier are documented in [Track B1 actuator qualification hardening](ACTUATOR_QUALIFICATION_HARDENING.md).

**BLOCKED_REAL_ACTUATOR_EVIDENCE.** The branch implements the approval interface and exercises it with synthetic data. No measured device, authorized real dataset, or production authority pin is included. The development evidence class is `SYNTHETIC_FIXTURE_ONLY`. The source benchmark is `v0.12-g2-global`.

## Evidence flow

`BrakeMeasurement` remains the source of command, onset, stopped and available timestamps, independent parent/session/command IDs, measured speeds and statistical targets. `ActuatorMeasurement` adds device, command receipt (optional), command application, initial signed axial state, electrical conditions, command type, timestamped axial position/velocity samples, calibration, frame, clock, units and quality. Receipt, application and effective braking onset can differ. The prediction target includes all delay from request to physical onset. The deceleration target is mean speed loss over the stop. Inferring a physical lower bound throughout retreat requires independent evidence.

The schema uses seconds on one named clock, metres, m/s, kg, °C, V and A. Load, temperature and initial speed are mandatory. Voltage/current can be missing; an electrical axis constrained by an approval must be observed. Records must include an uninterrupted position or velocity channel from onset to stop. The importer supplies the maximum acceptable sample gap for its acquisition procedure. The fixture uses 25 ms. Batch validation checks chronology, finite values, quality, duplicate command identities and disjoint stages before fitting. Existing summary-only records remain usable as statistical inputs; absent trajectory or calibration evidence cannot be reconstructed from their averages.

`UtilityHint` is a point estimate. `StatisticalActuatorEstimate` is statistical-only. The physical path takes a separate `PhysicalActuatorAttestation`, an equipment-bound `ActuatorEvidence` and an independently provisioned `TrustRegistry`. The deployment owner supplies a reviewed digest pin outside the measurement and model pipeline. An authorized flag or self-computed hash alone has no authority. The pinned identity covers device, session, dataset hash, calibration, procedure, software version, coordinate frame, clock, full response law, counts, operating region, validity and numerical bounds. The registry supports revocation by ID or pin withdrawal. The host must supply current trusted registry state at decision time and before using a lease. No key management, physical measurement acceptance, or hardware dispatch is performed by this repository.

The evidence interval must cover the possible retreat through the configured horizon. A current operating measurement with unknown future validity cannot supply this interval. A runtime snapshot with invalid quality, a stale authorization, a mismatched identity or an unsupported condition falls back to all four original global models. A restricted range with a missing value also falls back. Both approvals and rejections carry the decision status and catalog source. A lease binds the effective envelope, plan, map/frame/clock epochs and attestation digest. Use `permit_is_current` before reuse, or pass the prior lease as `expected_lease` when reassessing. A changed, expired or revoked approval invalidates an incompatible lease. Expiry or revocation during motion requires the host to use its already available fallback; this change does not implement a robot driver.

## Why a continuous boundary can be checked

The physical extent of a qualified actuator is the modelled family `0 ≤ delay ≤ D`, `a ≥ A`. The attestation must independently cover the repository's **fixed-parameter vertical retreat law for the full motion**: braking, upward acceleration, capped speed and home braking. Evidence for average deceleration, or only for the initial brake pulse, cannot establish this law. The synthesised pair is exactly `(D, A)`, including off-catalog pairs such as `(0.06, 6)`.

The guard proves a sufficient comparison for a restricted set of plans. Let the fallback command time be `c = now + 2B + I`. Over the possible application window from `c` to `c+D`, the plan must be a single affine segment with common nonpositive signed vertical velocity; the model has no lateral motion. Let `z_min` be the stop height for the latest application and weakest brake. Let `Z = obstacle_z_bound + clearance_radius + required_margin`. The certificate requires `z_min` above the obstacle slab and `(z_min + home_z)/2 > Z`, with a numerical cushion. It also checks the operating-speed region at the application window.

1. Before the first application, the paths coincide. An earlier or stronger brake begins at least as high, with the same downward speed. Its velocity then increases sooner or faster, up to the same upward speed cap. Its nadir is at least `z_min`.
2. After stopping, the repository's rest-to-home motion starts home braking at or above the midpoint of nadir and home. With a cruise segment, braking starts later. Hence the compared trajectory cannot begin its final deceleration below `Z`. Until it reaches the protected region on ascent, its height is at least the boundary trajectory's height at the same time. After reaching that region on ascent it stays protected. Its stop duration is no longer, and its rest-to-home segment covers a shorter or equal distance with equal or greater acceleration. It returns no later than the checked boundary.
3. Above the obstacle slab, actual distance to any admissible obstacle increases with height along this common vertical axis. The guard's full-time check of the boundary therefore covers the family up to the protected region. In the protected region the vertical separation itself meets the threshold. A qualified permit reports at most the guaranteed threshold, even if the boundary path's numerical lower margin is larger.

This argument depends on the declared synthetic dynamics, slab and plan geometry. A changing-speed application window, upward motion in that window, lateral motion, unsupported nadir or missing full-response-law evidence does not receive a qualified boundary. The fallback catalog retains its original finite-model scope. Interior samples in the regression test check the implementation of the comparison; the argument above is the basis for using it between samples.

## Synthetic statistical comparison

Forty simulated devices contributed two sessions and eight commands per session. The train/calibration/test split has 12/20/8 disjoint devices, 24/40/16 sessions and 192/320/128 commands. Features use only completed and available earlier commands in the same session. Last-value and EWMA use the repository's cold-start defaults. Both ridge fits use the same training data. Calibration takes a separate maximum one-sided residual per device for each target, using rank 20 of 20 for the 95% marginal target. Session coverage requires every command in that session to be covered. Joint coverage requires both targets throughout a session.

| Model | Delay MAE (ms) | Mean deceleration MAE (m/s²) | Command coverage, delay / deceleration | Joint session coverage |
|---|---:|---:|---:|---:|
| Last valid stop | 11.52 | 0.922 | 100% / 100% | 16/16 |
| EWMA | 10.89 | 0.855 | 99.22% / 100% | 15/16 |
| Condition ridge | 2.76 | 0.149 | 98.44% / 100% | 14/16 |
| History ridge | 1.50 | 0.077 | 96.09% / 98.44% | 13/16 |

These values describe a seeded software fixture. All 128 test commands stay in the denominator, including 9 outside the declared operating region and 16 with an optional electrical measurement missing. No required fields were missing. The receipt includes per-target interval widths, session coverage and timed batch prediction plus bound construction (feature preparation and training excluded). The model scores have no route to an authority pin.

## Frozen first-monitor diagnostics

The independent mock authority is a software test vector defined separately from the measurements, statistical calibration and fits. Only explicit fixture evaluation accepts its evidence kind. The frozen replay supplies the existing plan and retained observations. The integration calls the physical supervisor and performs the actual guard on each original monitor, in seven authorization cases. The 400 parents have one F0 and one FEXP decision apiece.

| Evidence at the first rejected monitor | F0 pass / 400 | FEXP pass / 400 | Global fallback decisions / 800 |
|---|---:|---:|---:|
| No attestation | 0 | 0 | 800 |
| Mock authorized 0.04 s, 8 m/s² | 122 | 126 | 0 |
| Mock authorized 0.06 s, 6 m/s² | 44 | 49 | 0 |
| Same fast numbers, statistical only | 0 | 0 | 800 |
| Expired | 0 | 0 | 800 |
| Out of support | 0 | 0 | 800 |
| Provenance mismatch | 0 | 0 | 800 |

Formal global known completion remains 0/400 per policy. MA-T 72/400 and MAST 76/400 remain separate development counterfactuals. This study evaluates individual previously rejected guards only. No task completion, online hardware timing, safety certification or operational-envelope qualification follows from these counts.

## Verification

Use the repository Python environment and the original Track A replay with SHA-256 `4759d69434a92deb998b50e62413c01c5d37510d49084c7cf37c1243de9b0409`. The replay file is machine-local. Run the portable receipt check in a clean clone, or supply the original replay to recompute all seven integration cases.

```powershell
python experiments/verify_actuator_qualification.py
python experiments/verify_actuator_qualification.py --workers 1 --replay experiment_runs/margin-attribution/known-replay.jsonl
python experiments/actuator_qualification_fixture.py --workers 1 --output experiment_runs/actuator-qualification/another-run.json
```

The serial mode uses no multiprocessing pipes. The receipt carries LF-normalized source hashes, the frozen replay hash and SHA-256 hashes of the validation logs. The full test suite ran against this checkout. Preflight and the baseline verifier ran against a byte-checked temporary snapshot because the existing baseline wrapper rewrites a receipt in its execution directory. The originals were checked for equal hashes and last-write times before and after validation.

[Qualification receipt](receipts/actuator-qualification-v1.json) · [Frozen margin attribution](MARGIN_ATTRIBUTION.md)
