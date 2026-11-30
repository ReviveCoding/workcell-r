# Track B1 actuator qualification hardening

On the frozen first rejected monitor, the hardened supervisor reproduced 122 F0 and 126 FEXP passes with the fast mock attestation and 44 and 49 with the partial mock attestation. Each policy used the same 400 independent parents. The evidence class is `SYNTHETIC_FIXTURE_ONLY`. Real actuator qualification remains `BLOCKED_REAL_ACTUATOR_EVIDENCE`.

## Actuator coverage

`assumption_breach` checks a measured pair against each model in the finite catalog. One model must cover both coordinates. The actual delay must be nonnegative and at most the model delay, and actual deceleration must be at least the model deceleration. Both measurements must be finite. Supplying just one coordinate reports an actuator breach. Omitting both leaves the actuator unexamined.

For example, (0.06 s, 6 m/s²) is covered by (0.10 s, 4 m/s²). A catalog containing only (0.04 s, 4 m/s²) and (0.10 s, 8 m/s²) would report a breach for the same measurement. The global guard still evaluates its original catalog using its existing early-rejection rule. The assumption check itself supplies no authority to reduce that catalog.

An attested envelope has one continuous boundary pair. Qualification still requires the independently pinned full-retreat response law, a supported operating region, and the trajectory comparison certificate described in the [original study](ACTUATOR_QUALIFICATION.md).

## What a qualified permit binds

| Record | Information used at the decision |
|---|---|
| Physical attestation | Qualification device and session, dataset digest, authority, calibration record and family, procedure, software version, frame, clock and response law. Its pin also covers any approved device class and additional software versions, the operating region, bounds, validity and sample/session counts. |
| Active actuator command | The host supplies the current device, optional device class, runtime session and command ID independently of the observation. |
| Runtime evidence | The observed command binding, observation ID, calibration family, software version, frame, clock, referenced attestation digest, capture and availability times, interval of validity, quality and operating condition. |
| Permit | The plan and effective-envelope hashes, base envelope, map/frame/clock epochs, release and fallback deadlines, evidence expiry, attestation digest and a digest of the entire authorized runtime snapshot. |

The host selects the active command and supplies current trust and equipment identity. With a device-specific pin, the observed device must match the qualification device. A pin explicitly covering a device class requires matching membership in the active command and observation. The calibration family must match. Software must match the qualification version or a version explicitly listed in the pin. The frame and clock must match both the attestation and the host context. The runtime session must match the active command. The qualification session and dataset stay in the reviewed attestation, so later runtime sessions can use the same pin.

Capture precedes or coincides with availability, and the observation must have arrived by decision time. Both validity intervals cover the decision through the fallback horizon. The host must substantiate the condition for the declared interval. The fixture models this interval explicitly. Real class membership, identity, time synchronization and calibration compatibility require independently trusted inputs.

`permit_is_current` re-resolves a qualified lease against the current registry, command and observation. A changed pin, revocation, expiry, changed observation content or identity, changed session or command, support exit, or shorter validity invalidates reuse. The plan and map/frame/clock epochs must still match. Rebuilding the identical immutable snapshot preserves its digest. An invalid prior lease passed as `expected_lease` is rejected. A fresh decision with missing or incompatible authority returns to the global catalog. Statistical estimates and utility hints grant no physical authority. The new attestation fields are part of the reviewed digest. Older pins cannot authorize a new-format attestation.

When the host supplies actuator inputs and the supervisor issues a full-catalog permit, that permit retains the active command, runtime snapshot, physical attestation and evidence status. Replacing these inputs requires a fresh guard decision even though the original guard checked the global catalog.

## Frozen first-monitor replay

The source benchmark is `v0.12-g2-global`. Obstacle speed and acceleration bounds are 4 m/s and 16 m/s², with a 0.08 m vertical slab bound. The four global (delay in s, deceleration in m/s²) models are (0.04, 8), (0.10, 8), (0.04, 4) and (0.10, 4). The replay retains full additional sensor inflation of √3 × 0.035 m, 0.4 m clearance, 0.005 m required margin, the 5 s deadline and horizon, full dwell and home return. Its reserved planning time is 20 ms, monitor interval 100 ms and dispatch jitter zero.

| Evidence at the monitor | F0 passes / 400 | FEXP passes / 400 | Global fallback / 800 |
|---|---:|---:|---:|
| No attestation | 0 | 0 | 800 |
| Authorized mock fast (0.04, 8) | 122 | 126 | 0 |
| Authorized mock partial (0.06, 6) | 44 | 49 | 0 |
| Statistical only | 0 | 0 | 800 |
| Expired | 0 | 0 | 800 |
| Out of support | 0 | 0 | 800 |
| Provenance mismatch | 0 | 0 | 800 |

The 200 nominal and 200 joint-shift parents each contributed one monitor per policy. Each evidence case reused 4,000 retained observation packets per policy across its 400 monitors. The seven cases evaluated 5,600 guards. These repeated uses introduce no additional parents or sensor captures.

Episode starts, completions, failures, safe aborts, deferrals and their rates were outside this decision replay. Controller and selector p50, p95, p99 and deadline misses were unmeasured in B1. Formal global completion remains 0/400 for each policy. The replay establishes software behavior on retained synthetic inputs. Physical authorization, real-system performance and certification require separate evidence.

## Reproduction

Run the verifier in the repository Python environment. The default receipt checks current source hashes, the statistical fixture, validation records and all seven outcomes against the original Track B receipt. Supplying the frozen replay also recomputes all 5,600 guard decisions.

```powershell
python experiments/verify_actuator_qualification.py
python experiments/verify_actuator_qualification.py --workers 1 --replay experiment_runs/margin-attribution/known-replay.jsonl
```

## Validation record

`python workcell.py test` passed 146 tests and 9 subtests in the working checkout. An earlier restricted run passed 142 tests and 9 subtests and failed two existing selector tests when Windows denied a multiprocessing pipe. The failed log is retained locally with SHA-256 `e56ea68dc519ea72ab7e8f87c06f99f1595223d669fbfa41757292dcb3678a8c`. The complete suite passed with Windows multiprocessing available.

`python workcell.py preflight` passed. `python workcell.py verify-baseline` passed 28 checks over 31 packaged result files. Both ran on a copy with all 44 baseline files byte-verified before execution because the wrapper writes a receipt in its execution directory. All 44 original paths, raw file hashes and modification times matched the pre-edit inventory. The baseline Git tree is `739257032371bece794195f590fd038d8b3d377d`.

The initial serial fixture completed all seven cases. A repeat serial process exited with code −1 before emitting a result. Receipt generation compares the completed fixture with an independent replay on the final source.

[Hardening receipt](receipts/actuator-qualification-hardening-v1.json) · [Original Track B receipt](receipts/actuator-qualification-v1.json)
