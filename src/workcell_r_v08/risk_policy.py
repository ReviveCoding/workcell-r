"""Observed-feature risk and first-passage models for Workcell-R v0.8.

These estimators never receive a scene, simulator, latent case, or future path.
The caller supplies observed features and training-only outcome targets.  Query
calibration is marginal within each query phase.  It is NOT a guarantee for the
subsequently selected actions; use ``certification.py`` on a separate split.

The hazard model estimates the first event under the declared nominal action.
Its cadence suggestions are heuristics.  A runtime supervisor must independently
enforce its physical observation/response deadline.  Changing the action by
aborting changes its future outcome and is not covered by the nominal hazard.
"""
from __future__ import annotations

import os
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_key, "1")

from dataclasses import dataclass, field
import hashlib
from typing import Any, Mapping

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.isotonic import IsotonicRegression


DEFAULT_CLASSIFIER = {
    "max_iter": 70, "max_leaf_nodes": 15, "learning_rate": 0.08,
    "min_samples_leaf": 40, "l2_regularization": 1.0, "early_stopping": False,
}
DEFAULT_VALUE_REGRESSOR = dict(DEFAULT_CLASSIFIER)


def _array(value, ndim: int, name: str, *, finite: bool = True) -> np.ndarray:
    result = np.asarray(value, dtype=float)
    if result.ndim != ndim or not result.shape[0]:
        raise ValueError(f"{name} must be a nonempty {ndim}-dimensional array")
    if finite and not np.isfinite(result).all():
        raise ValueError(f"{name} contains a nonfinite value")
    return result


def _binary(value, shape, name: str) -> np.ndarray:
    result = np.asarray(value)
    if result.shape != shape or not np.isin(result, (0, 1)).all():
        raise ValueError(f"{name} must contain binary outcomes with shape {shape}")
    return result.astype(bool)


def array_digest(array) -> str:
    """Content identity for a numeric array, including its dtype and shape."""
    x = np.ascontiguousarray(array)
    h = hashlib.sha256(str((x.dtype.str, x.shape)).encode())
    h.update(x.tobytes())
    return h.hexdigest()


def _check_disjoint_ids(train_ids, calibration_ids, n_train, n_cal) -> bool:
    if train_ids is None and calibration_ids is None:
        return False
    if train_ids is None or calibration_ids is None:
        raise ValueError("Supply both train_ids and calibration_ids, or neither")
    t, c = list(map(str, train_ids)), list(map(str, calibration_ids))
    if len(t) != n_train or len(c) != n_cal:
        raise ValueError("Parent ID length does not match data")
    if len(set(t)) != n_train or len(set(c)) != n_cal:
        raise ValueError("Parent IDs must be unique within each split")
    if set(t).intersection(c):
        raise ValueError("Training and calibration parent IDs overlap")
    return True


@dataclass
class ConstantProbability:
    probability: float

    def predict_proba(self, x):
        p = np.full(len(x), self.probability, dtype=float)
        return np.column_stack((1.0 - p, p))


def _fit_classifier(x, y, seed, config=None):
    if np.unique(y).size == 1:
        return ConstantProbability(float(y[0]))
    params = {**DEFAULT_CLASSIFIER, **(config or {})}
    if params.get("early_stopping") is not False:
        raise ValueError("Early stopping must remain disabled in this frozen protocol")
    model = HistGradientBoostingClassifier(random_state=int(seed), **params)
    model.fit(x, y)
    return model


def _phase_features(x: np.ndarray) -> np.ndarray:
    n, actions, dimensions = x.shape
    phase = np.broadcast_to(np.eye(actions)[None, :, :], (n, actions, actions))
    return np.concatenate((x, phase), axis=-1).reshape(n * actions, dimensions + actions)


@dataclass
class RiskBundle:
    model: Any
    calibrators: list[Any]
    feature_count: int
    action_count: int
    metadata: dict = field(default_factory=dict)


def fit_risk(train_x, train_y, calibration_x, calibration_y, seed: int = 0,
             config: Mapping | None = None, *, train_ids=None, calibration_ids=None) -> RiskBundle:
    """Fit a direct interval-risk model and disjoint query-wise isotonic maps.

    Inputs are [parents, query actions, observed features].  The explicit query
    index is appended internally.  Three outcomes of one parent are three
    training targets, not three independent certification observations.
    """
    tx = _array(train_x, 3, "train_x")
    cx = _array(calibration_x, 3, "calibration_x")
    if tx.shape[1:] != cx.shape[1:] or min(tx.shape[1:]) < 1:
        raise ValueError("Training/calibration query and feature shapes differ")
    ty = _binary(train_y, tx.shape[:2], "train_y")
    cy = _binary(calibration_y, cx.shape[:2], "calibration_y")
    ids_checked = _check_disjoint_ids(train_ids, calibration_ids, len(tx), len(cx))
    model = _fit_classifier(_phase_features(tx), ty.ravel(), seed, config)
    scores = model.predict_proba(_phase_features(cx))[:, 1].reshape(cx.shape[:2])
    calibrators = []
    for action in range(tx.shape[1]):
        cal = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        cal.fit(scores[:, action], cy[:, action].astype(float))
        calibrators.append(cal)
    return RiskBundle(model, calibrators, tx.shape[2], tx.shape[1], {
        "train_parents": len(tx), "calibration_parents": len(cx),
        "parent_disjointness_checked": ids_checked,
        "train_feature_sha256": array_digest(tx), "train_label_sha256": array_digest(ty),
        "calibration_feature_sha256": array_digest(cx),
        "calibration_label_sha256": array_digest(cy),
        "seed": int(seed), "classifier": {**DEFAULT_CLASSIFIER, **(config or {})},
        "calibration_scope": "query-marginal isotonic; not selected-action or subgroup certification",
    })


def predict_risk(bundle: RiskBundle, x, *, calibrated: bool = True) -> np.ndarray:
    data = _array(x, 3, "x")
    if data.shape[1:] != (bundle.action_count, bundle.feature_count):
        raise ValueError("Prediction shape differs from fitted query/features")
    scores = bundle.model.predict_proba(_phase_features(data))[:, 1].reshape(data.shape[:2])
    if not calibrated:
        return scores
    return np.column_stack([cal.predict(scores[:, a]) for a, cal in enumerate(bundle.calibrators)])


def predict_action_risk(bundle: RiskBundle, x, action: int, *, calibrated: bool = True) -> np.ndarray:
    data = _array(x, 2, "x")
    if data.shape[1] != bundle.feature_count or not 0 <= action < bundle.action_count:
        raise ValueError("Invalid action or feature shape")
    phases = np.repeat(np.eye(bundle.action_count)[action][None], len(data), axis=0)
    score = bundle.model.predict_proba(np.column_stack((data, phases)))[:, 1]
    return bundle.calibrators[action].predict(score) if calibrated else score


@dataclass
class ValueBundle:
    models: list[Any]
    feature_count: int
    action_count: int
    metadata: dict = field(default_factory=dict)


def fit_query_values(pre_x, realized_costs, seed: int = 0, config: Mapping | None = None) -> ValueBundle:
    """Fit only from pre-query features and disjoint simulator outcome targets.

    Counterfactual costs may be used as labels in a simulator.  Do not pass post-
    query measurements as pre_x.  Parent-split independence is a caller contract.
    """
    x, costs = _array(pre_x, 2, "pre_x"), _array(realized_costs, 2, "realized_costs")
    if len(x) != len(costs) or costs.shape[1] < 1:
        raise ValueError("Feature and cost shapes differ")
    params = {**DEFAULT_VALUE_REGRESSOR, **(config or {})}
    if params.get("early_stopping") is not False:
        raise ValueError("Early stopping must remain disabled")
    models = []
    for a in range(costs.shape[1]):
        m = HistGradientBoostingRegressor(random_state=int(seed) + a, **params)
        m.fit(x, costs[:, a])
        models.append(m)
    return ValueBundle(models, x.shape[1], costs.shape[1], {
        "parents": len(x), "pre_feature_sha256": array_digest(x),
        "cost_target_sha256": array_digest(costs), "regressor": params, "seed": int(seed),
    })


def predict_query_values(bundle: ValueBundle, pre_x, *, lower=None, upper=None) -> np.ndarray:
    x = _array(pre_x, 2, "pre_x")
    if x.shape[1] != bundle.feature_count:
        raise ValueError("Feature shape differs from fitted critic")
    value = np.column_stack([m.predict(x) for m in bundle.models])
    return np.clip(value, lower, upper) if lower is not None or upper is not None else value


def _survival_inputs(x, hit_time, censor_time, bin_edges):
    data = _array(x, 2, "x")
    hit = _array(hit_time, 1, "hit_time", finite=False)
    censor = _array(censor_time, 1, "censor_time")
    edges = _array(bin_edges, 1, "bin_edges")
    if len(hit) != len(data) or len(censor) != len(data):
        raise ValueError("Survival target lengths differ")
    if np.isnan(hit).any() or np.isneginf(hit).any() or (hit < 0).any():
        raise ValueError("hit_time must be nonnegative or positive infinity")
    if (censor <= 0).any() or len(edges) < 2 or edges[0] != 0 or (np.diff(edges) <= 0).any():
        raise ValueError("Positive censoring times and increasing edges starting at zero required")
    return data, hit, censor, edges


def hazard_training_rows(x, hit_time, censor_time, bin_edges):
    """Construct right-censored discrete conditional-hazard likelihood rows.

    Bins are (left, right], except t=0 belongs to the first bin.  A partial bin
    without an observed event is excluded.  A collision after censoring is not
    observed and contributes no event target.  No rows after the first event
    enter training.
    """
    data, hit, censor, edges = _survival_inputs(x, hit_time, censor_time, bin_edges)
    left, right = edges[:-1], edges[1:]
    observed_event = np.isfinite(hit) & (hit <= censor)
    event_bin = np.searchsorted(right, hit, side="left")
    k = np.arange(len(right))[None, :]
    event = observed_event[:, None] & (event_bin[:, None] == k)
    alive_at_left = (hit[:, None] > left) | ((hit[:, None] == 0) & (k == 0))
    full_negative = (censor[:, None] >= right) & (hit[:, None] > right)
    include = alive_at_left & (full_negative | event)
    parents, bins = np.nonzero(include)
    time_features = np.column_stack((left[bins], right[bins])) / edges[-1]
    rows = np.column_stack((data[parents], time_features))
    labels = event[parents, bins]
    return rows, labels, parents, bins


@dataclass
class HazardBundle:
    model: Any
    bin_edges: np.ndarray
    feature_count: int
    metadata: dict = field(default_factory=dict)


def fit_hazard(x, hit_time, censor_time, bin_edges, seed: int = 0,
               config: Mapping | None = None) -> HazardBundle:
    data, hit, censor, edges = _survival_inputs(x, hit_time, censor_time, bin_edges)
    rows, labels, parents, bins = hazard_training_rows(data, hit, censor, edges)
    if not len(rows):
        raise ValueError("No fully observed or event-containing hazard bins")
    model = _fit_classifier(rows, labels, seed, config)
    return HazardBundle(model, edges.copy(), data.shape[1], {
        "parents": len(data), "likelihood_rows": len(rows),
        "observed_events_in_bins": int(labels.sum()),
        "contributing_parents": int(np.unique(parents).size),
        "rows_per_bin": np.bincount(bins, minlength=len(edges)-1).tolist(),
        "feature_sha256": array_digest(data), "hit_target_sha256": array_digest(hit),
        "censor_target_sha256": array_digest(censor),
        "classifier": {**DEFAULT_CLASSIFIER, **(config or {})}, "seed": int(seed),
        "scope": "nominal-action conditional hazard; cadence heuristic, not calibrated safety bound",
    })


def predict_hazard(bundle: HazardBundle, x) -> np.ndarray:
    data = _array(x, 2, "x")
    if data.shape[1] != bundle.feature_count:
        raise ValueError("Feature count differs from fitted hazard")
    edges = bundle.bin_edges
    bins = len(edges) - 1
    time_features = np.column_stack((edges[:-1], edges[1:])) / edges[-1]
    rows = np.concatenate((np.repeat(data[:, None, :], bins, axis=1),
                           np.broadcast_to(time_features, (len(data), bins, 2))), axis=-1)
    return bundle.model.predict_proba(rows.reshape(-1, rows.shape[-1]))[:, 1].reshape(len(data), bins)


def predict_cdf(bundle: HazardBundle, x) -> np.ndarray:
    """CDF at bin right edges; monotone by the conditional hazard identity."""
    return 1.0 - np.cumprod(1.0 - predict_hazard(bundle, x), axis=1)


def first_hit_quantile(bundle: HazardBundle, x, q: float = 0.05, *, side: str = "left") -> np.ndarray:
    """Return an event-quantile bin endpoint, or infinity beyond modeled horizon.

    ``left`` avoids placing a cadence after the beginning of a crossing bin.
    This discretization convention does not turn estimated quantiles into bounds.
    """
    if not 0 < q < 1 or side not in ("left", "right"):
        raise ValueError("q must be in (0,1), and side left or right")
    cdf = predict_cdf(bundle, x)
    reached = cdf >= q
    first = np.argmax(reached, axis=1)
    estimate = bundle.bin_edges[first + (side == "right")].astype(float)
    return np.where(reached.any(axis=1), estimate, np.inf)


def suggest_monitor_interval(bundle: HazardBundle, x, *, q=0.05,
                             reaction_allowance=0.0, min_interval=0.02, max_interval=0.20):
    """Bounded timing hint; physical supervisor deadlines take precedence."""
    if reaction_allowance < 0 or min_interval <= 0 or max_interval < min_interval:
        raise ValueError("Invalid timing bounds")
    return np.clip(first_hit_quantile(bundle, x, q, side="left") - reaction_allowance,
                   min_interval, max_interval)


def evaluate_hazard(bundle: HazardBundle, x, hit_time, censor_time) -> dict:
    data, hit, censor, edges = _survival_inputs(x, hit_time, censor_time, bundle.bin_edges)
    cdf = predict_cdf(bundle, data)
    times = edges[1:]
    event = np.isfinite(hit) & (hit <= censor)
    y = event[:, None] & (hit[:, None] <= times)
    known = y | (censor[:, None] >= times)
    per_bin = []
    for k, t in enumerate(times):
        mask = known[:, k]
        per_bin.append({"time": float(t), "n_known": int(mask.sum()),
                        "brier": float(np.mean((cdf[mask, k] - y[mask, k])**2)) if mask.any() else None})
    return {"cdf_brier_known_cells": float(np.mean((cdf[known] - y[known])**2)) if known.any() else None,
            "n_known_cells": int(known.sum()), "per_bin": per_bin,
            "monotone_cdf": bool((np.diff(cdf, axis=1) >= -1e-14).all()),
            "scope": "Brier over known censoring cells; not an IPCW population estimate or safety certificate"}
