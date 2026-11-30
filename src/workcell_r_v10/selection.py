"""Frozen service-aware configuration selection and separate cost calibration.

The finite Lagrange family is selected on its own development split. Calibration
then measures that frozen policy's selected costs; calibration never changes the
policy. Completion predictions and GP variances are utility signals, not physical
safety bounds. Independent parent identifiers are retained when provided.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import time
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.preprocessing import StandardScaler


def _kernel_state(kernel):
    return {'type':type(kernel).__module__+'.'+type(kernel).__qualname__,
        'parameters':{k:(_kernel_state(v) if hasattr(v,'get_params') else v)
            for k,v in kernel.get_params(deep=False).items()}}


def _prediction_state(model):
    """Explicit fitted state that determines these frozen numeric predictions.

    Whole-estimator pickle hashes include training-only RNGs and object layout.
    HGB node records also contain padding bytes. Those are not prediction state
    and can change across a lossless joblib roundtrip. All learned tree fields,
    GP posterior arrays, fitted kernel parameters and feature transforms remain
    fingerprinted here, in logical array order rather than memory layout.
    """
    kind=type(model).__module__+'.'+type(model).__qualname__
    if isinstance(model,HistGradientBoostingRegressor):
        if model._preprocessor is not None:
            raise ValueError('Frozen numeric selector does not support an unregistered categorical preprocessor')
        mapper=model._bin_mapper
        return {'type':kind,'parameters':model.get_params(deep=False),
            'n_features':model.n_features_in_,'n_trees_per_iteration':model.n_trees_per_iteration_,
            'is_categorical':model.is_categorical_,
            'baseline':model._baseline_prediction,
            'bin_mapper':{k:getattr(mapper,k,None) for k in ('is_categorical_','known_categories',
                'missing_values_bin_idx_','n_bins_non_missing_','bin_thresholds_')},
            'trees':[[{k:getattr(t,k) for k in ('nodes','binned_left_cat_bitsets','raw_left_cat_bitsets')}
                for t in iteration] for iteration in model._predictors]}
    if isinstance(model,GaussianProcessRegressor):
        return {'type':kind,'kernel':_kernel_state(model.kernel_),
            'posterior':{k:getattr(model,k) for k in ('X_train_','y_train_','alpha_','L_',
                '_y_train_mean','_y_train_std','n_features_in_')}}
    # Small deterministic predictors are used only in focused contract tests.
    if type(model).__module__.startswith('sklearn'):
        raise ValueError('Unregistered estimator type in frozen policy fingerprint')
    return {'type':kind,'state':dict(model.__dict__)}


def _canonical_digest(value):
    h=hashlib.sha256()
    def atom(tag,data=b''):
        h.update(tag.encode()+b':'+str(len(data)).encode()+b':'+data)
    def visit(v):
        if isinstance(v,np.ndarray):
            atom('array');visit(tuple(v.shape))
            if v.dtype.names:
                # Hash fields separately to ignore uninitialized record padding.
                visit(tuple(v.dtype.names))
                for name in v.dtype.names:visit(v[name])
            elif v.dtype.hasobject:
                atom('object-array')
                for item in v.flat:visit(item)
            else:
                dt=v.dtype.newbyteorder('<');visit(dt.str)
                atom('values',np.ascontiguousarray(v.astype(dt,copy=False)).tobytes(order='C'))
        elif isinstance(v,np.generic):visit(v.item())
        elif v is None:atom('none')
        elif isinstance(v,bool):atom('bool',str(v).encode())
        elif isinstance(v,int):atom('int',str(v).encode())
        elif isinstance(v,float):atom('float',v.hex().encode())
        elif isinstance(v,str):atom('str',v.encode())
        elif isinstance(v,dict):
            atom('dict');visit(len(v))
            for k in sorted(v):visit(k);visit(v[k])
        elif isinstance(v,(list,tuple)):
            atom(type(v).__name__);visit(len(v))
            for item in v:visit(item)
        else:raise ValueError('Unsupported prediction fingerprint state '+type(v).__name__)
    visit(value)
    return 'prediction-state-v1:'+h.hexdigest()


def _ids(values, n, name):
    if values is None:
        return ()
    out = tuple(map(str, values))
    if len(out) != n or len(set(out)) != n:
        raise ValueError(name + ' requires one unique identifier per independent parent')
    return out


def _targets(costs, completed, n, arms):
    y = np.asarray(costs, float)
    z = None if completed is None else np.asarray(completed)
    if y.shape != (n, arms) or not np.isfinite(y).all():
        raise ValueError('Costs must be a finite parent by arm matrix')
    if np.any(y < 0) or np.any(y > 21):
        raise ValueError('Costs violate the predeclared [0,21] support')
    if z is not None and (z.shape != y.shape or not np.isin(z, (0, 1)).all()):
        raise ValueError('Completion labels must be a paired binary matrix')
    return y, None if z is None else z.astype(float)


@dataclass
class Selectors:
    arms: tuple[str, ...]
    hgb: list
    gp: list
    hgb_complete: list
    gp_complete: list
    scaler: StandardScaler
    feature_indices: np.ndarray
    feature_dimension: int
    gp_uncertainty_weight: float = .25
    train_parent_ids: tuple[str, ...] = ()
    selection_parent_ids: tuple[str, ...] = ()
    frozen_weights: dict = field(default_factory=dict)
    selection_report: dict | None = None
    selected_calibrations: dict = field(default_factory=dict)
    joint_calibration: dict | None = None

    def features(self, features):
        x = np.asarray(features, float)
        if x.ndim == 1:
            x = x[None, :]
        if (x.ndim != 2 or x.shape[1] != self.feature_dimension
                or len(x) < 1 or not np.isfinite(x).all()):
            raise ValueError('Only finite observed pre-query features of the frozen dimension are accepted')
        return x

    def predict(self, features, method=None, weight=None):
        x = self.features(features)
        if method not in (None, 'hgb', 'gp'):
            raise ValueError('Unknown selector')
        if weight is not None and (not np.isfinite(weight) or weight < 0):
            raise ValueError('Utility weight must be finite and nonnegative')
        result = {}
        if method in (None, 'hgb'):
            mu = np.column_stack([m.predict(x) for m in self.hgb])
            complete = np.clip(np.column_stack([m.predict(x) for m in self.hgb_complete]), 0., 1.)
            lam = float(self.frozen_weights.get('hgb', 0.) if weight is None else weight)
            score = mu - lam * complete
            result.update(hgb_cost=mu, hgb_mean=mu, hgb_completion=complete,
                          hgb_score=score, hgb_weight=lam,
                          hgb_action=np.column_stack((score, np.ones(len(x)))).argmin(axis=1))
        if method in (None, 'gp'):
            z = self.scaler.transform(x[:, self.feature_indices])
            outputs = [m.predict(z, return_std=True) for m in self.gp]
            mu = np.column_stack([v[0] for v in outputs])
            sd = np.column_stack([v[1] for v in outputs])
            complete = np.clip(np.column_stack([m.predict(z) for m in self.gp_complete]), 0., 1.)
            lam = float(self.frozen_weights.get('gp', 0.) if weight is None else weight)
            score = mu + self.gp_uncertainty_weight * sd - lam * complete
            result.update(gp_mean=mu, gp_cost=mu, gp_std=sd, gp_completion=complete,
                          gp_score=score, gp_weight=lam,
                          gp_action=np.column_stack((score, np.ones(len(x)))).argmin(axis=1))
        return result

    def policy_fingerprint(self, method):
        if method not in self.frozen_weights:
            raise ValueError('Freeze this policy before selected-cost calibration')
        models = (self.hgb, self.hgb_complete) if method == 'hgb' else (self.gp, self.gp_complete)
        state={'models':[[_prediction_state(m) for m in family] for family in models]}
        if method=='gp':
            state['scaler']={k:getattr(self.scaler,k) for k in ('mean_','var_','scale_','n_features_in_')}
            state['feature_indices']=self.feature_indices
        return _canonical_digest((method,self.arms,self.feature_dimension,state,
                                  self.gp_uncertainty_weight,self.frozen_weights[method]))


def fit_selectors(pre_features, costs, completed, arm_names, seed, parent_ids=None):
    x = np.asarray(pre_features, float)
    names = tuple(map(str, arm_names))
    if (x.ndim != 2 or len(x) < 30 or x.shape[1] < 1 or not np.isfinite(x).all()
            or not names or len(set(names)) != len(names) or any(not s or s == 'defer' for s in names)):
        raise ValueError('At least 30 independent finite parents and unique controller arms are required')
    y, c = _targets(costs, completed, len(x), len(names))
    if c is None:
        raise ValueError('Service-aware selection requires observed completion targets')
    ids = _ids(parent_ids, len(x), 'Training')
    def hgb_fit(target):
        return HistGradientBoostingRegressor(max_iter=60, max_leaf_nodes=7,
            learning_rate=.08, min_samples_leaf=20, l2_regularization=2.,
            early_stopping=False, random_state=int(seed)).fit(x, target)
    keep = np.flatnonzero(x.std(axis=0) > 1e-10)
    # A deterministic constant coordinate supports wholly constant smoke fixtures.
    if not len(keep):
        keep = np.array([0])
    scaler = StandardScaler().fit(x[:, keep])
    z = scaler.transform(x[:, keep])
    kernel = ConstantKernel(1., constant_value_bounds='fixed') * Matern(
        length_scale=np.sqrt(len(keep)), length_scale_bounds='fixed', nu=1.5)
    kernel += WhiteKernel(.04, noise_level_bounds='fixed')
    def gp_fit(target):
        return GaussianProcessRegressor(kernel=kernel, alpha=1e-6, optimizer=None,
            normalize_y=True, random_state=int(seed)).fit(z, target)
    return Selectors(names, [hgb_fit(y[:, j]) for j in range(len(names))],
        [gp_fit(y[:, j]) for j in range(len(names))],
        [hgb_fit(c[:, j]) for j in range(len(names))],
        [gp_fit(c[:, j]) for j in range(len(names))], scaler, keep, x.shape[1],
        train_parent_ids=ids)


def freeze_selection(model, features, costs, completed, comparator_completed,
                     parent_ids=None, weights=(0., .5, 1., 2., 4., 8., 16.),
                     completion_floor=.05, noninferiority_margin=.01):
    """Pick a fixed weight on selection outcomes; this is not certification.

    Feasible means empirical service floor and empirical noninferiority to the
    declared comparator. If none is feasible, choose highest observed completion
    then lowest cost and explicitly retain infeasible status. There is no claim
    that this fallback satisfies the release criteria.
    """
    if model.selection_report is not None or model.selected_calibrations:
        raise ValueError('A frozen policy cannot be reselected in place')
    x = model.features(features); y, c = _targets(costs, completed, len(x), len(model.arms))
    ref = np.asarray(comparator_completed)
    if c is None or ref.shape != (len(x),) or not np.isin(ref, (0, 1)).all():
        raise ValueError('Paired comparator completion is required')
    if not 0 <= completion_floor <= 1 or not 0 <= noninferiority_margin <= 1:
        raise ValueError('Invalid preregistered service criteria')
    weights = tuple(map(float, weights))
    if (not weights or len(set(weights)) != len(weights)
            or any(not np.isfinite(w) or w < 0 for w in weights)):
        raise ValueError('Finite nonnegative distinct weights are required')
    ids = _ids(parent_ids, len(x), 'Selection')
    if set(ids) & set(model.train_parent_ids):
        raise ValueError('Selection overlaps training parents')
    report = {'n_parents':len(x), 'weights':list(weights), 'completion_floor':float(completion_floor),
        'noninferiority_margin':float(noninferiority_margin),
        'comparator_completion_rate':float(ref.mean()), 'methods':{},
        'selection_is_certification':False, 'parent_identity_checked':bool(ids and model.train_parent_ids),
        'scope':'finite utility family selected once on independent selection parents; future performance requires independent tests'}
    cost_all = np.column_stack((y, np.ones(len(x))))
    complete_all = np.column_stack((c, np.zeros(len(x))))
    rows = np.arange(len(x))
    predictions = model.predict(x)
    for method in ('hgb', 'gp'):
        mu = predictions[method+'_mean']
        cp = predictions[method+'_completion']
        penalty = model.gp_uncertainty_weight*predictions['gp_std'] if method == 'gp' else 0.
        grid = []
        for lam in weights:
            a = np.column_stack((mu+penalty-lam*cp, np.ones(len(x)))).argmin(axis=1)
            mean_completion = float(complete_all[rows, a].mean())
            diff = mean_completion-float(ref.mean())
            feasible = mean_completion >= completion_floor and diff >= -noninferiority_margin
            grid.append({'weight':lam, 'mean_cost':float(cost_all[rows, a].mean()),
                'completion_rate':mean_completion, 'completion_difference':diff,
                'active_configuration_rate':float(np.mean(a<len(model.arms))),
                'empirically_feasible':bool(feasible)})
        feasible_grid = [v for v in grid if v['empirically_feasible']]
        if feasible_grid:
            best = min(feasible_grid, key=lambda v:(v['mean_cost'], -v['completion_rate'], v['weight']))
        else:
            best = min(grid, key=lambda v:(-v['completion_rate'], v['mean_cost'], v['weight']))
        model.frozen_weights[method] = best['weight']
        report['methods'][method] = {'grid':grid, 'selected':dict(best),
            'selection_constraints_satisfied':bool(feasible_grid),
            'fallback':'none' if feasible_grid else 'highest_completion_then_lowest_cost_not_claimed_feasible',
            'policy_fingerprint':model.policy_fingerprint(method)}
    model.selection_parent_ids = ids
    model.selection_report = report
    return report


def _calibration_inputs(model, features, costs, parent_ids):
    x = model.features(features)
    y, _ = _targets(costs, None, len(x), len(model.arms))
    ids = _ids(parent_ids, len(x), 'Calibration')
    if set(ids) & (set(model.train_parent_ids) | set(model.selection_parent_ids)):
        raise ValueError('Calibration overlaps training or policy-selection parents')
    return x, y, ids


def _quantile(scores, coverage):
    if not np.isfinite(coverage) or not 0 < coverage < 1:
        raise ValueError('Coverage must lie in (0,1)')
    rank = int(np.ceil((len(scores)+1)*coverage))
    q = float(np.sort(scores)[rank-1]) if rank <= len(scores) else None
    return q, rank


def calibrate_selected_cost(model, features, costs, method, coverage=.9, parent_ids=None):
    """Calibrate conditional on the frozen non-defer selection event.

    Independent exchangeable calibration parents and future parents are assumed.
    Selection depends only on observed X and the already frozen model/weight.
    Conditional on the number selected, their residuals are exchangeable within
    that selected population. No conditional claim is made for actual starts,
    subgroups, different models, shifts, or reselected weights.
    """
    if model.selection_report is None:
        raise ValueError('Complete and freeze independent policy selection before calibration')
    if method not in ('hgb', 'gp') or method in model.selected_calibrations:
        raise ValueError('Use a known policy with no existing selected calibration')
    fingerprint = model.policy_fingerprint(method)
    x, y, ids = _calibration_inputs(model, features, costs, parent_ids)
    pred = model.predict(x, method=method)
    actions = pred[method+'_action']; active = actions < len(model.arms)
    mu = pred[method+'_mean']
    scale = np.maximum(pred['gp_std'], .05) if method == 'gp' else np.ones_like(mu)
    ix = np.flatnonzero(active); a = actions[active]
    scores = (y[ix, a]-mu[ix, a])/scale[ix, a]
    q, rank = _quantile(scores, coverage)
    result = {'method':method, 'coverage_target':float(coverage), 'n_parent_requests':len(x),
        'n_selected_configurations':len(ix), 'rank':rank, 'q':q,
        'vacuous':q is None, 'policy_fingerprint':fingerprint,
        'parent_ids':list(ids), 'parent_identity_checked':bool(ids and model.train_parent_ids and model.selection_parent_ids),
        'calibration_selected_coverage':float(np.mean(scores<=q+1e-12)) if q is not None else (1. if len(ix) else None),
        'used_to_change_policy':False,
        'scope':'one-sided cost prediction for the fixed non-defer selection population under exchangeability; no started-group, physical-safety, shift or per-input guarantee'}
    model.selected_calibrations[method] = result
    return result


def calibrated_upper(model, features, method):
    if method not in model.selected_calibrations:
        raise ValueError('No independent selected-cost calibration is available')
    cal = model.selected_calibrations[method]
    if model.policy_fingerprint(method) != cal['policy_fingerprint']:
        raise ValueError('Policy changed after calibration')
    pred = model.predict(features, method=method)
    action = pred[method+'_action']; active = action<len(model.arms)
    ix = np.flatnonzero(active); a = action[active]
    scale = np.maximum(pred['gp_std'], .05) if method == 'gp' else np.ones_like(pred[method+'_mean'])
    upper = np.ones(len(action))
    if cal['q'] is None:
        upper[active] = np.inf
    else:
        upper[active] = pred[method+'_mean'][ix,a]+cal['q']*scale[ix,a]
    return {'action':action, 'active':active, 'selected_cost_upper':upper,
            'target_population':'non_defer_configuration_selections', 'vacuous':cal['vacuous']}


def calibrate_cost_envelope(model, features, costs, coverage=.9, parent_ids=None):
    x, y, ids = _calibration_inputs(model, features, costs, parent_ids)
    pred = model.predict(x, method='gp'); scale = np.maximum(pred['gp_std'], .05)
    scores = np.max((y-pred['gp_mean'])/scale, axis=1)
    q, rank = _quantile(scores, coverage)
    result = {'coverage_target':float(coverage), 'n':len(x), 'rank':rank, 'q':q,
        'vacuous':q is None, 'parent_ids':list(ids), 'used_to_change_policy_weight':False,
        'scope':'joint-arm marginal cost envelope only; no selected-population or safety guarantee'}
    model.joint_calibration = result
    return result


def coverage_report(model, features, costs, method, started=None):
    x = model.features(features); y, _ = _targets(costs, None, len(x), len(model.arms))
    info = calibrated_upper(model, x, method)
    active = info['active']; ix = np.flatnonzero(active); a = info['action'][active]
    covered = y[ix,a] <= info['selected_cost_upper'][active]+1e-12
    result = {'method':method, 'n_requests':len(x), 'n_active_configurations':len(ix),
        'n_selected_costs_covered':int(covered.sum()),
        'selected_cost_coverage':float(covered.mean()) if len(ix) else None,
        'vacuous':info['vacuous'], 'physical_starts':None,
        'scope':'held-out descriptive selected-policy cost coverage; no safety or started-conditional coverage claim'}
    if started is not None:
        st = np.asarray(started)
        if st.shape != (len(x),) or not np.isin(st,(0,1)).all() or np.any(st.astype(bool)&~active):
            raise ValueError('Actual starts must be binary and imply an active selected configuration')
        result['physical_starts'] = int(st.sum())
    if method == 'gp' and model.joint_calibration is not None:
        pred = model.predict(x, method='gp'); q=model.joint_calibration['q']
        upper=np.full_like(y,np.inf) if q is None else pred['gp_mean']+q*np.maximum(pred['gp_std'],.05)
        flags=y<=upper+1e-12
        result.update(joint_arm_covered=int(flags.all(axis=1).sum()),
            joint_arm_coverage=float(flags.all(axis=1).mean()),
            old_joint_envelope_selected_coverage=float(flags[ix,a].mean()) if len(ix) else None)
    return result


def timed_choice(model, features, method, budget_s=.02, enforce_budget=True, weight=None):
    if not np.isfinite(budget_s) or budget_s <= 0:
        raise ValueError('Positive finite selector budget required')
    tic=time.perf_counter(); pred=model.predict(features,method=method,weight=weight)
    elapsed=time.perf_counter()-tic; chosen=int(pred[method+'_action'][0])
    over=elapsed>budget_s
    if over and enforce_budget:chosen=len(model.arms)
    return chosen,{'measured_selector_seconds':float(elapsed),'selector_budget_seconds':float(budget_s),
        'selector_overrun':bool(over),'selector_watchdog_triggered':bool(over and enforce_budget),
        'selected_configuration':'defer' if chosen==len(model.arms) else model.arms[chosen],
        'utility_weight':float(pred[method+'_weight'])}
