# Workcell-R v0.9 result verification

`verify_v09.py` reads the registered protocol, raw episode tables, input arrays, saved models, freeze records, audit traces, and summaries. It writes only a new verification report. The default is `verification.json` in the main result directory; `--report` selects another destination. Existing reports are never overwritten. A failed verification does not alter an experimental artifact or select a replacement result.

## Command

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m workcell_r_v09.verify_v09 \
  --out workcell_r_v09/results/locked_v09 \
  --diagnostics workcell_r_v09/results/locked_diagnostics \
  --runtime workcell_r_v09/results/measured_runtime \
  --slam workcell_r_v09/real_slam \
  --report verification_v09_rerun.json
```

The optional study paths must point to completed studies. Omit a path when that study has not been completed. The actual runtime output directory may have a different name. A fresh external `--report` destination keeps packaged result hashes unchanged during reproduction. The program returns exit code zero only for `PASS`. Missing required files produce `INCOMPLETE`; inconsistent completed artifacts produce `FAIL`.

## Checks on the main study

1. Current algorithm source hashes must equal the registered source hashes. Any saved source snapshot is checked against the same values. The v0.8 manifest files, their sizes, and the original delivered archive are independently rehashed.
2. Parent identities are regenerated from the registered namespace, run, stage, and ordinal. The domain mixture is regenerated with its separate stream. CSV and NPZ identities use exact int64 values. An integer larger than 2^53 is never converted to a floating-point identifier. Every registered policy is present once for every parent in its stage, and identities are disjoint across main runs and stages. Available development smoke identities are checked for overlap.
3. Raw terminal outcomes, started/failed/completed flags, observation and decision counts, cost accounting, registered count limits, bounded loss, deterministic compute reservations, and the absence of host-dependent watchdog branches are checked. A task that completes after a retry may retain an abort history; this history is required to agree with retry and attempt counts.
4. Per-decision elapsed times in NPZ files are reconciled with physical-policy guard counts, sums, quantiles, maxima, and over-budget counts. They are descriptive measurements from a shared host, not independent population samples.
5. Saved selector models are hashed and replayed on the stored pre-query feature matrices. Each learned row must select the recorded configuration and equal the corresponding physical-policy row. The saved joint-arm cost calibration is numerically recomputed. No model is retrained.
6. The comparator and candidate ordering are recomputed from the selection set. Model, certificate, and selection-freeze hashes are checked. Recorded timestamps must order protocol registration before model/comparator freezing and final policy selection. The recorded pre-test flag must be false. These checks establish internal consistency, not external timestamp attestation.
7. Every completed-run filename and digest in the receipt is checked, and all required stage/model/freeze/audit files must be listed.
8. Pooled, run-level, case-level, and registered-policy metrics are recomputed from raw rows. Paired contrast means are recomputed using exact parent identities. Bootstrap endpoints are checked for finite, ordered values but are not regenerated. The verification report states this limitation explicitly.

## Independent certificate calculation

The verifier does not import the production certificate function. It independently calculates each registered candidate's results from that run's certification rows. Fitted policies from different training runs are never pooled into one certificate.

Let alpha be the target conditional failure probability and let delta be the registered family error allowance divided by the number of runs. Each candidate is tested at delta divided by the number of frozen candidates. The intersection-union test requires every registered group and every utility component to pass at this candidate level. No extra division by the number of groups is introduced.

For every selected-execution group, the verifier recomputes the execution count, failure count, lower-tail binomial p-value at alpha, and exact one-sided Clopper-Pearson upper bound. A group with zero executions has p-value one and upper bound one and cannot pass. The paired completion superiority test uses the exact one-sided binomial probability on discordant completion pairs.

For each bounded cost sample it independently calculates the sample mean, unbiased sample variance, finite-sample empirical Bernstein upper bound, and its inverted conservative p-value. The registered individual loss support is [0, 21]; a paired cost difference uses [-21, 21]. Both mean cost below one and paired cost superiority are checked. The selected policy is the first certified policy in the frozen ranking; if none passes, the registered fallback is `always_defer`.

These calculations test the declared independent-parent simulator population. Source and identifier checks cannot prove independence or future-population agreement. They also do not establish a guarantee about real compute completion, physical actuators, object detection, or real SLAM errors.

## Saved trajectory audit

The predetermined audit subset is checked for complete parent/policy coverage. Saved trace chronology, observation arrival times, latest arrived capture identity, distinct observation accounting, charged reservations, and decision completion metadata are reconciled with raw rows. Forecast-only states may not appear as physical observations.

Saved robot trajectories are reconstructed and independently scored against regenerated obstacle trajectories using the preserved v0.8 polynomial audit implementation. The production controller and its rollout scorer are not rerun. Task completion must physically end at rest at home. Known-domain audit receipts must report no lower-bound violations. Stress-domain bound violations are retained as evidence of violated assumptions and are not required to disappear.

CSV-derived values use absolute tolerance 1e-10. Independent continuous-clearance comparisons use 1e-8 metres and first-violation comparisons use 1e-7 seconds. These are numerical cross-checks, not formal floating-point proofs.

## Optional studies

Diagnostic verification checks completion hashes, registered row and physical-parent counts, seed identities, summaries, paired contrasts, fixed actuator inputs, the delay/braking factorial, repaired declarations, and matched query-content controls. Both requested and selected physical identities are checked for constructed same-history branches. Distinct physical diagnostic parents and their intersection with main parents are reported. Diagnostic source generation and full trajectories are not rerun, and no diagnostic population is certified.

Runtime verification checks the preselected main-test parent subset, frozen inputs and model, raw counterpart rows, trace chronology, actual watchdog conditions, saved selector decisions under recorded timings, timing distributions, and exact-trajectory replay receipts. It does not rerun the timed controller and does not issue a shared-host timing certificate.

The optional real SLAM check validates its separate independent audit result, registered run coverage, input-frame partition, frozen file hashes, raw artifact hashes, the reference alignment file hash, and saved reference-ATE cross-check errors. If registered external ORB-SLAM3 files are absent, it selects the saved portable audit receipt even when the full original receipt is also included. This exception is limited to registered paths inside `sources/ORB_SLAM3/` that the portable receipt explicitly lists as excluded. Missing project source, settings, associations, reference code, or raw output cannot be skipped. Included files are rehashed even if the portable receipt lists them as excluded. The report identifies the selected receipt and every external file not locally rehashed. The outer verifier does not rerun image tracking or recompute ATE/RPE. The separate SLAM audit describes its own performed numerical checks.

## Reporting

`verification.json` includes the verifier's own SHA-256, the main protocol hash, every performed section, check counts, failures, missing files, tolerances, and the exact scope of each optional check. A successful receipt means the listed checks passed on these saved artifacts. It does not upgrade descriptive stress tests or unverified physical assumptions into a release guarantee.
