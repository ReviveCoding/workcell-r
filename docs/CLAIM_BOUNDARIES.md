# Claim boundaries

## Supported claims

The repository supports the following claims within its documented synthetic and benchmark scope.

- The formal global G2 productivity gate failed with 0/400 known completion for F0 and FEXP.
- A counterfactual qualification combining operational motion, a fast actuator, and fast timing produced 18 to 19 percent known completion on a separate development evaluation.
- The counterfactual did not generalize to out-of-bounds conditions, where 24/200 failures occurred for both MA-T and MAST.
- The package is reproducible within the frozen software environment and verification receipts.
- The code distinguishes physical attestation from learned or statistical evidence.

## November 30 continuation scope

- The causal brake/hold/resume development candidate completed 0/16 known pilot
  tasks. Its separate 1/4 out-of-bounds completion did not open the formal gate.
- Forty-eight sampled rejected fast-task plans have explicitly constructed,
  independently checked physical continuations causing a catalog-backup
  collision. This is evidence about those plans, not all-controller infeasibility.
- Serial kernel acceleration preserved 311 paired decisions and observed margins.
  The held-out controller p95 fell from 216.536 ms to 143.768 ms, while 230/311
  optimized decisions still exceeded 20 ms.
- Corrected native RGB-D replay is separate development evidence. Capture/map
  consistency checks and offline per-map accuracy do not establish physical
  task-frame binding or complete ORB map-writer qualification.
- Physical dispatch, receipt and brake-onset observations remain absent. The
  software watchdog and offline intake issue no physical authorizations.

Exact protocols, source identities, sample denominators, retained failures and
verification receipts are indexed in `CONTINUATION_20261130_RESULTS.md`.

## Unsupported claims

Do not claim any of the following without new evidence.

- The counterfactual actuator or motion assumptions are true for a real system.
- Workcell-R is safe for a real robot, person, or production workcell.
- PHT or ABC improved Workcell-R task completion in the current baseline.
- Native SLAM, a mobile device, or a physical robot was integrated in v0.12 G2.
- Out-of-bounds completion demonstrates robustness.
- Zero observed failures proves zero risk.
- Multiple policy rows from one parent are independent samples.
- Tracking OK means the existing task coordinate frame was recovered.

## Publication status boundaries

- PHT is prior first-author peer-reviewed work.
- Probabilistic Bounding Box is prior first-author peer-reviewed work.
- ABC is a separate manuscript and must not be represented as another peer-reviewed publication unless verified.
- Workcell-R is an ongoing independent system research project, not a peer-reviewed publication or deployed product.
