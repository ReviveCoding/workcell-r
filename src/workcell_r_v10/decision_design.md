# Workcell-R v0.10 decision and applicability contracts

## Frozen service-aware selection

The two selectors fit cost and completion targets from the same independent
training parents and observed pre-query feature vector. Each arm is a complete
closed-loop controller. No case, domain, future trace or evaluation target is an
online input. HGB and GP retain fixed hyperparameters; no optimality claim is
made for either model family.

The score is predicted cost plus the original GP variance penalty when relevant,
minus lambda times predicted completion. Defer has exact simulator cost 1 and
completion 0. Lambda is selected from the preregistered finite set
0, 0.5, 1, 2, 4, 8, 16 on a separate selection split. Empirical constraints are a
completion floor of 0.05 and a completion difference of at least -0.01 against
the fixed comparator. Among feasible weights, cost is minimized. If none is
feasible, the best completion then cost choice is retained with an explicit
infeasibility flag. Selection feasibility is not a statistical release result.

Training, selection and calibration parent identifiers are checked for overlap
when provided. Unique IDs alone do not prove independence. The experiment
runner remains responsible for independent parents and correct feature lineage.

## Selected-population cost calibration

The policy is frozen before calibration. For each independent calibration parent
it chooses an arm or defer using X only. Non-defer parents receive residual
scores (actual selected cost - predicted selected cost)/scale. GP uses
max(predicted standard deviation, 0.05); HGB uses scale 1. The order statistic
ceil((n_selected+1)*coverage) is used. An unavailable order statistic gives an
explicit vacuous upper bound, never a fabricated finite radius.

Under exchangeability and a fixed selection rule, selected calibration parents
and a future selected parent are exchangeable conditional on selection. This
supports a one-sided marginal prediction statement within the selected
population. It does not imply coverage conditional on physical start, domain,
case, arbitrary input, a changed policy, or distribution shift. The calibration
is diagnostic and does not feed back into lambda or controller selection. A
fingerprint of explicit prediction-relevant learned state prevents use after
policy mutation. Logical array values and every structured tree-node field are
hashed separately, avoiding irrelevant memory strides and record padding.
Training-only RNG state and object pickle layout are not prediction state.
Serialization roundtrip and changed tree/GP posterior regressions are included.

The old joint-arm envelope is retained as a distinct diagnostic. The report
contains both its overall vector coverage and its coverage on selected arms,
alongside the independently selected-population calibration. The selected count
and actual physical-start count remain separate.

## Release criteria and statistical validity

All predeclared group risks, completion floor, paired noninferiority and costs
must pass. Candidates receive Bonferroni allocation within each fit; the runner
allocates across fits. IUT uses the largest component p-value. Numerical bounds
on every displayed group are not simultaneous confidence intervals.

The completion floor uses an exact one-sided binomial lower bound. Let W and L
be the probabilities of a candidate-only completion and comparator-only
completion. The completion deficit is L-W. For positive noninferiority margin,
an exact binomial upper bound on L and lower bound on W, each at delta/2, imply
an upper bound on L-W with coverage at least 1-delta by the union bound. This
does not require within-parent independence. The implementation numerically
inverts this bound and rounds its p-value upward. A zero margin retains the
exact paired-discordance superiority test.

Cost bounds retain Maurer-Pontil Theorem 4 with predeclared [0,21] cost support
and [-21,21] paired-difference support. Observed minima/maxima never replace the
support. The sample planning helper reports only an optimistic arithmetic lower
sample count from the range term, not sufficient sample size or power.

Source references:

- https://arxiv.org/abs/0907.3740
- https://arxiv.org/abs/2107.07511
- https://arxiv.org/abs/2110.01052

## PHT and ABC boundaries

`contracts.py` accepts external model outputs and independent calibration data.
It does not train a PHT LSTM or reproduce an ABC detector. Finite actuator
catalog probabilities can propose a calibrated prediction set. The applied
physical catalog remains full unless an independent, unexpired physical-support
contract establishes which models remain possible throughout the guard horizon,
and the proposed set contains that support. Statistical inclusion alone never
authorizes a deterministic physical shrinkage. Continuous parameter intervals
and time-varying plant models require separate evidence.

Corrected object centers can be calibrated against independent held-out 3D
truth offline. Online conversion receives no truth. It checks model identity,
capture/publication time, task transform, native frame, native map ID and map revision. Position
uncertainty from translation and rotation is explicitly propagated. A valid
deterministic-guard observation requires an independently supplied physical
residual support; a marginal statistical residual sphere is reported separately.

Synthetic fixtures are rejected by deployment defaults. The demo explicitly
labels its exact plant support as an oracle fixture contract, not a learned
health estimate. Code validates consistency and provenance structure, not the
truth of external physical evidence. No real hardware or real-detector result
is implied by these fixture checks.
