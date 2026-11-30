"""Paired baseline overrides and algebraically consistent outcome costs.

Predictions are utility estimates only. A chosen controller still has to pass
its own causal physical monitor. An empirical override constraint is not a
safety, coverage, or population noninferiority guarantee.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from workcell_r_v10.selection import _canonical_digest, _prediction_state, _ids

OUTCOMES = ("completed", "deferred", "safe_abort", "failed")
TERMINAL_LOSS = np.array([0., 1., 1.1, 20.])
METHODS = ("paired", "consistent", "hybrid")


@dataclass
class ConstantPredictor:
    value: float

    def predict(self, x):
        return np.full(len(x), self.value, dtype=float)


def _fit(x, target, seed):
    if np.ptp(target) < 1e-12:
        return ConstantPredictor(float(target[0]))
    return HistGradientBoostingRegressor(max_iter=60, max_leaf_nodes=7,
        learning_rate=.08, min_samples_leaf=20, l2_regularization=2.,
        early_stopping=False, random_state=int(seed)).fit(x, target)


@dataclass
class PairedSelectors:
    arms: tuple[str, ...]
    baseline: str
    feature_dimension: int
    outcome_models: list
    observation_models: list
    guard_models: list
    loss_difference_models: list
    completion_difference_models: list
    outcome_priors: np.ndarray
    train_parent_ids: tuple[str, ...]
    selection_parent_ids: tuple[str, ...] = ()
    choices: dict = field(default_factory=dict)
    selection_report: dict | None = None
    calibrations: dict = field(default_factory=dict)

    @property
    def all_arms(self):
        return (*self.arms, "defer")

    @property
    def baseline_index(self):
        return self.arms.index(self.baseline)

    def features(self, features):
        x = np.asarray(features, float)
        if x.ndim == 1:
            x = x[None, :]
        if x.ndim != 2 or x.shape[1] != self.feature_dimension or not len(x) or not np.isfinite(x).all():
            raise ValueError("Finite observed features of the frozen dimension required")
        return x

    def estimates(self, features):
        x = self.features(features)
        # Independent scalar regressors are projected to a simplex. This makes
        # the outcome/cost bookkeeping consistent, not statistically calibrated.
        raw = np.stack([np.column_stack([m.predict(x) for m in row])
                        for row in self.outcome_models], axis=1)
        raw = np.clip(raw, 0., 1.)
        total = raw.sum(axis=2, keepdims=True)
        probabilities = np.divide(raw, total, out=np.zeros_like(raw), where=total > 1e-12)
        missing = total[:, :, 0] <= 1e-12
        if missing.any():
            probabilities[missing] = np.broadcast_to(self.outcome_priors, probabilities.shape)[missing]
        observations = np.clip(np.column_stack([m.predict(x) for m in self.observation_models]), 0., 104.)
        guards = np.clip(np.column_stack([m.predict(x) for m in self.guard_models]), 0., 64.)
        derived_cost = probabilities @ TERMINAL_LOSS + .005 * observations + .001 * guards
        paired_loss = np.clip(np.column_stack([m.predict(x) for m in self.loss_difference_models]), -21., 21.)
        paired_completion = np.clip(np.column_stack([m.predict(x) for m in self.completion_difference_models]), -1., 1.)
        # Deferral is an exact action and requires no learned outcome model.
        defer_prob = np.zeros((len(x), 1, 4)); defer_prob[:, 0, 1] = 1.
        probabilities = np.concatenate((probabilities, defer_prob), axis=1)
        derived_cost = np.column_stack((derived_cost, np.ones(len(x))))
        b = self.baseline_index
        paired_loss = np.column_stack((paired_loss, 1. - derived_cost[:, b]))
        paired_completion = np.column_stack((paired_completion, -probabilities[:, b, 0]))
        paired_loss[:, b] = 0.; paired_completion[:, b] = 0.
        return dict(probabilities=probabilities, cost=derived_cost,
                    completion=probabilities[:, :, 0],
                    observations=np.column_stack((observations, np.zeros(len(x)))),
                    guards=np.column_stack((guards, np.zeros(len(x)))),
                    paired_loss=paired_loss, paired_completion=paired_completion)

    def predict(self, features, method="hybrid", parameters=None):
        if method not in METHODS:
            raise ValueError("Unknown paired selector")
        if parameters is None:
            if method not in self.choices:
                raise ValueError("Freeze the policy before deployment")
            parameters = self.choices[method]
        tol = float(parameters["completion_tolerance"])
        gain = float(parameters["minimum_cost_gain"])
        lam = float(parameters["completion_weight"])
        if not (0 <= tol <= 1 and 0 <= gain <= 21 and 0 <= lam <= 100) or not np.isfinite(tol+gain+lam):
            raise ValueError("Invalid override thresholds")
        out = self.estimates(features)
        b = self.baseline_index
        dc = out["cost"] - out["cost"][:, b, None]
        dp = out["completion"] - out["completion"][:, b, None]
        if method == "paired":
            dc, dp = out["paired_loss"], out["paired_completion"]
        elif method == "hybrid":
            dc = np.maximum(dc, out["paired_loss"])
            dp = np.minimum(dp, out["paired_completion"])
        score = dc - lam * dp
        eligible = (dp >= -tol) & (score < -gain - 1e-12)
        eligible[:, b] = True
        ranked = np.where(eligible, score, np.inf)
        ranked[:, b] = 0.
        if parameters.get("baseline_only", False):
            action = np.full(len(ranked), b, dtype=int)
        else:
            action = np.argmin(ranked, axis=1)
        out.update(action=action, override=action != b,
                   estimated_loss_difference=dc, estimated_completion_difference=dp,
                   score=ranked, method=method, parameters=dict(parameters))
        return out

    def policy_fingerprint(self, method):
        if method not in self.choices:
            raise ValueError("An unfrozen policy has no deployment fingerprint")
        families = [self.outcome_models, [self.observation_models], [self.guard_models],
                    [self.loss_difference_models], [self.completion_difference_models]]
        state = [[[_prediction_state(m) for m in row] for row in family] for family in families]
        return _canonical_digest(("v11-paired-v1", method, self.arms, self.baseline,
             self.feature_dimension, state, self.outcome_priors, self.choices[method]))


def fit_paired_selectors(features, outcomes, observations, guards, arm_names, baseline,
                         seed, parent_ids):
    x = np.asarray(features, float)
    names = tuple(map(str, arm_names))
    if x.ndim != 2 or len(x) < 30 or not np.isfinite(x).all() or not names or len(set(names)) != len(names):
        raise ValueError("At least 30 finite training parents and distinct arms required")
    if baseline not in names or "defer" in names:
        raise ValueError("Existing baseline must be an arm; defer is reserved")
    ids = _ids(parent_ids, len(x), "Training")
    if not ids:
        raise ValueError("Independent parent IDs are required")
    o = np.asarray(outcomes); ob = np.asarray(observations, float); g = np.asarray(guards, float)
    shape = (len(x), len(names))
    if o.shape != shape or ob.shape != shape or g.shape != shape or not np.isin(o, OUTCOMES).all():
        raise ValueError("Paired outcome/count matrices must match parents and arms")
    if not np.isfinite(ob).all() or not np.isfinite(g).all() or (ob < 0).any() or (ob > 104).any() or (g < 0).any() or (g > 64).any():
        raise ValueError("Counts exceed registered loss support")
    if (ob != np.floor(ob)).any() or (g != np.floor(g)).any():
        raise ValueError("Observation and guard counts must be integers")
    indicator = np.stack([o == name for name in OUTCOMES], axis=2).astype(float)
    costs = indicator @ TERMINAL_LOSS + .005*ob + .001*g
    b = names.index(baseline)
    return PairedSelectors(names, baseline, x.shape[1],
        [[_fit(x, indicator[:, j, k], seed+j*7+k) for k in range(4)] for j in range(len(names))],
        [_fit(x, ob[:, j], seed+j) for j in range(len(names))],
        [_fit(x, g[:, j], seed+j) for j in range(len(names))],
        [_fit(x, costs[:, j]-costs[:, b], seed+j) for j in range(len(names))],
        [_fit(x, indicator[:, j, 0]-indicator[:, b, 0], seed+j) for j in range(len(names))],
        indicator.mean(axis=0), ids)


def freeze_paired_selection(model, features, costs, completed, parent_ids,
                           completion_floor=.05, noninferiority_margin=.01):
    if model.selection_report is not None or model.calibrations:
        raise ValueError("Policy has already been frozen")
    x = model.features(features); y = np.asarray(costs, float); c = np.asarray(completed)
    ids = _ids(parent_ids, len(x), "Selection")
    if not ids or set(ids) & set(model.train_parent_ids):
        raise ValueError("Selection must have new independent parent IDs")
    if y.shape != (len(x), len(model.arms)) or c.shape != y.shape or not np.isfinite(y).all() or not np.isin(c, (0, 1)).all():
        raise ValueError("Paired cost/completion matrices required")
    if (y < 0).any() or (y > 21).any():
        raise ValueError("Loss outside registered support")
    yy = np.column_stack((y, np.ones(len(x)))); cc = np.column_stack((c, np.zeros(len(x))))
    b = model.baseline_index; row = np.arange(len(x))
    grid = [dict(completion_tolerance=t, minimum_cost_gain=g, completion_weight=w)
            for t, g, w in itertools.product((0., .02), (0., .03), (0., 2.))]
    grid.append(dict(completion_tolerance=0., minimum_cost_gain=0., completion_weight=0., baseline_only=True))
    result = dict(n_parents=len(x), baseline=model.baseline,
                  is_certification=False, methods={},
                  meaning="empirical selection constraints only; physical monitor remains mandatory")
    for method in METHODS:
        records = []
        for params in grid:
            pred = model.predict(x, method, params); a = pred["action"]
            complete = float(cc[row, a].mean()); delta = complete-float(c[:, b].mean())
            records.append(dict(parameters=params, mean_cost=float(yy[row, a].mean()),
                completion_rate=complete, completion_difference=delta,
                override_rate=float(pred["override"].mean()),
                empirically_feasible=bool(complete >= completion_floor and delta >= -noninferiority_margin)))
        feasible = [r for r in records if r["empirically_feasible"]]
        best = min(feasible, key=lambda r:(r["mean_cost"], -r["completion_rate"], r["override_rate"])) if feasible else min(records, key=lambda r:(-r["completion_rate"], r["mean_cost"], r["override_rate"]))
        model.choices[method] = dict(best["parameters"])
        result["methods"][method] = dict(selected=best, grid=records,
            selection_constraints_satisfied=bool(feasible), fingerprint=model.policy_fingerprint(method))
    model.selection_parent_ids = ids; model.selection_report = result
    return result


def calibrate_paired_cost(model, features, costs, parent_ids, method="hybrid", coverage=.9):
    if method in model.calibrations:
        raise ValueError("Selected-cost calibration is immutable")
    if not 0 < coverage < 1:
        raise ValueError("Coverage must be in (0,1)")
    x = model.features(features); y = np.asarray(costs, float)
    ids = _ids(parent_ids, len(x), "Calibration")
    if not ids or set(ids) & (set(model.train_parent_ids) | set(model.selection_parent_ids)):
        raise ValueError("Calibration overlaps fitting or selection")
    if y.shape != (len(x), len(model.arms)) or not np.isfinite(y).all() or (y < 0).any() or (y > 21).any():
        raise ValueError("Invalid calibration costs")
    fingerprint = model.policy_fingerprint(method)
    p = model.predict(x, method); a = p["action"]; row = np.arange(len(x))
    truth = np.column_stack((y, np.ones(len(x))))[row, a]
    scores = truth-p["cost"][row, a]
    active = a < len(model.arms)
    selected = scores[active]
    k = int(np.ceil((len(selected)+1)*coverage))
    q = float(np.partition(selected, k-1)[k-1]) if k <= len(selected) else 21.
    marginal_rank = int(np.ceil((len(x)+1)*coverage))
    marginal_q = float(np.partition(scores, marginal_rank-1)[marginal_rank-1]) if marginal_rank <= len(scores) else 21.
    info = dict(coverage=coverage, n_parents=len(x), n_nondefer=int(active.sum()), finite_sample_rank=k,
        additive_quantile=q, vacuous=k > len(selected), marginal_quantile=marginal_q,
        fingerprint=fingerprint, parent_ids=ids,
        policy_changed=False, scope="fixed non-defer selection population under exchangeability; no per-input, started-group, shift or physical safety guarantee")
    model.calibrations[method] = info
    if model.policy_fingerprint(method) != fingerprint:
        raise AssertionError("Calibration changed the deployed policy")
    return info


def paired_coverage_report(model, features, costs, method="hybrid"):
    cal = model.calibrations[method]
    if model.policy_fingerprint(method) != cal["fingerprint"]:
        raise ValueError("Policy changed after calibration")
    p = model.predict(features, method); n = len(p["action"]); row = np.arange(n)
    y = np.asarray(costs, float)
    if y.shape != (n, len(model.arms)) or not np.isfinite(y).all():
        raise ValueError("Paired test costs required")
    a = p["action"]; truth = np.column_stack((y, np.ones(n)))[row, a]
    nondefer = a < len(model.arms)
    upper = np.where(nondefer, np.minimum(21., p["cost"][row, a]+cal["additive_quantile"]), 1.)
    hit = truth <= upper+1e-12
    return dict(n_parents=n, covered=int(hit.sum()), coverage=float(hit.mean()),
        nondefer_count=int(nondefer.sum()), nondefer_covered=int((hit & nondefer).sum()),
        nondefer_coverage=float(hit[nondefer].mean()) if nondefer.any() else None,
        nominal=cal["coverage"], mean_upper=float(upper.mean()),
        calibrated_population="frozen non-defer selections under exchangeability",
        started_group_or_shift_coverage_guaranteed=False)
