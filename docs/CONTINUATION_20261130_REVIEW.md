# Continuation independent review

The review used separate analysis passes for the native producer/evaluator,
controller and obstruction witness, numerical kernels, and checkpoint helpers.
These are software reviews. They do not substitute for physical qualification or
an independent hardware safety assessment.

## Reviewed sources

| Component | Evaluated registration or reference |
|---|---|
| Native producer, wrapper, matrix and scorer | `b0ecd0821545cc6291c1f0a6081232ac4c23d33c` |
| Executed control candidate and pilot runner | `6d47fcd37e43be99fa1cd5868ae2c9a8190aa80a` |
| Obstruction construction and full saved-record verification | `13ffc04ff48ce62fbc4b166e64f390d8891b5a6a` |
| Timing kernels and v2 registration | `7177b3810d9f0de5f4e0bd7218d2a9c6b27ec1ba` |
| Timing readback and measured-only intake | `ec5e1837a16174c6e79cc23f5397a0ca448d898e` |
| Checkpoint, restoration and shadow verification | Final tracked hashes in `validation_receipt.json` |

No blocking issue was found in the executed controller study, sampled obstruction
admissibility, serial numerical optimization or per-map native scoring. The
following concrete findings required corrections or explicit scope limits.

## Findings and resolutions

| Finding | Resolution | Effect on measured experiments |
|---|---|---|
| Existing C++ queue self-test uses `assert`, but Release builds define `NDEBUG` | Enable `-UNDEBUG` for that target and run an assertion-enabled self-test after the native matrix | Original Release queue receipt is execution-only; the replay wrapper and matrix binary remain unchanged |
| Original control runner audits smoke and pilot but would omit independent formal readback if a future gate opened | Post-study commit `9b289f1` audits all phases together, verifies disjoint parents and saves `formal-independent.json` | No formal phase ran in the current study; no measured controller or pilot outcome changed |
| Checkpoint validation originally recorded Git state only after running | Snapshot HEAD, index tree and status before copying and require them unchanged after the suite | Strengthens binding between tested bytes and the final checkpoint |
| A real restoration attempt exceeded the Windows path-length limit in nested historical evidence | Validate containment first, then use Windows extended-length paths for file operations; repeat full restoration in a fresh directory | Archive hashes and original files were unchanged; the failed attempt is retained |

## Native review

Input capture and frame identity now survive `CreateMapInAtlas` replacing
`mCurrentFrame`. Lazy identity access avoids reading uninitialized default-frame
members. A replaced frame is invalid; valid poses require consistent input,
source map, map lock and reference-keyframe conditions. The original mismatch
check remains active.

The audit checks input conservation, sequence identity, CSV/packet fields and
poses, causal clocks, raw-file hashes and bounded decoded capacity. Map-ID
reappearance starts another segment. Pooled RMSE uses matching sample counts;
RPE never crosses segments. Empty intersections yield missing accuracy rather
than an invented value. Source and durable execution records are updated after
each completed run.

Per-map offline alignment may hide inter-map drift. Fresh-valid tracking is not
task readiness. Full ORB map-writer locking and physical anchors remain
unqualified. Synthetic publication stress and native replay cannot establish
those absent qualifications by themselves.

## Control and obstruction review

The candidate preserves every executable prefix and release velocity, applies
physical braking, retains complete dwell after arrival, and returns to rest at
home by the original deadline. It uses the original complete actuator catalog,
fresh release context and exact previous-lease fallback deadline.

The saved-record auditor checks continuity, margin, catalog, provenance and
known/OOD denominators. The separate obstruction verifier checks serialized
piecewise dynamics, the exact physical past, all available sensor constraints,
global speed/acceleration/slab bounds, deterministic sample selection and
continuous clearance for all four fixed backups. Its result applies to those
sampled task plans, without a policy-general impossibility claim.

## Numerical and timing review

Compiled kernels use serial arithmetic without fastmath. The original
long-double conservative dual certificate is authoritative; optional compiled
updates do not grant physical permission independently. Caches are bounded,
read-only and owned by one causal snapshot. Source registration, distinct
functional and held-out parents, alternating paired order and explicit cold
warmup are retained.

The independent recount checked 199 registered source files, 16 sealed artifacts,
12 parent pairs and 311 decision pairs. All observed decisions and margins
matched. The 20ms budget still failed. The software watchdog also had positive
dispatch lateness, and physical measurements remained absent.

## Checkpoint review

The archive verifies original and compressed-member hashes and inventory without
rewriting source evidence. Restoration rejects path escape and drive paths,
checks archive/member digests and refuses different existing destination bytes.
The recovery guide states that extracted file modification times differ from
the original filesystem's times.

Validation copies only tracked files, verifies copied hashes, selects shadow
source paths, explicitly checks the pinned compiled runtime and compares original
baseline bytes and modification times. Final full-suite results, original-file
preservation and restoration evidence are recorded in the consolidated receipt.
