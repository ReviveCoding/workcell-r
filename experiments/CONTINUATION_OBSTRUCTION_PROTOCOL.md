# Post-hoc full-envelope obstruction diagnostic

Registered after the completed source-locked causal-brake-resume-v1 study.
This diagnostic does not alter that study, its controller or its outcomes.

## Scope and deterministic selection

Use known pilot parents from continuation-control-1841-v1 only.
For each parent, take the first, middle and last inspection that issued a
braking-hold permit after testing a task candidate. Use at most three distinct
inspections per parent, selected by equally spaced integer indices.
Try the fastest existing full-task profile (1.6 m/s down and up).
Retain full requested dwell, home return and the 5 s task deadline.
Report every selected launch, every construction exclusion and the denominator.
No result-dependent resampling is allowed.

## Adversarial continuation

Copy the exact physical past, including position and velocity, through the
inspection time. Thereafter connect the radial obstacle state to rest at the
origin using acceleration at most 16 m/s^2 and speed at most 4 m/s.
Keep the obstacle's vertical coordinate unchanged, inside the 0.08 m slab.
This family permits a collision counterexample but does not exhaust all
admissible motions. Nonradial states and trajectories that cannot complete
the constructed continuation within the horizon are reported as exclusions.

The physical truth is allowed only in this post-hoc diagnostic. It does not
enter any controller feature, utility, decision or advancement gate.

For the sampled rejected task, issue fallback at the exact prior registered
lease deadline and evaluate each of the four actuator models. Record the
complete witness and task trajectories and the continuous clearance result.

## Independent admissibility verification

A separate verifier reads the serialized trajectories rather than calling the
adversary constructor. It checks finite piecewise dynamics, position/velocity
continuity, maximum speed and acceleration, slab support, exact equality to the
recorded physical past, and all measurements available by the inspection.
It independently replays the causal supervisor on each sampled task and
recounts collision outcomes for the four backup models.

The verifier must reject any mismatch. A counterexample is counted only after
the recorded past, full declared support and sensor constraints pass.
This is numerical evidence with explicit tolerances, not a formal proof of
floating-point arithmetic or physical-system certification.

## Interpretation

A verified witness proves that the particular sampled fast-task/backup plan
cannot be admitted for every continuation in the unchanged physical envelope.
No witness is not proof of safety. The diagnostic does not establish that all
controllers, all speed profiles or all real workcells are infeasible.
It cannot promote the controller, replace final testing or open F1/F2.
