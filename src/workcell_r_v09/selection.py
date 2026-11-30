"""Causal configuration selectors above the same physical controller.

Targets are full counterfactual closed-loop costs, not nominal-path collision
probabilities. GP standard deviations are acquisition scores; neither they nor
the residual calibration are a physical safety certificate. Final selected
policies require the independent episode-level release tests.
"""
from __future__ import annotations
from dataclasses import dataclass
import time
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.preprocessing import StandardScaler


@dataclass
class Selectors:
    arms: tuple[str,...]
    hgb: list
    gp: list
    scaler: StandardScaler
    feature_indices: np.ndarray
    feature_dimension: int
    gp_uncertainty_weight: float=.25
    calibration: dict|None=None

    def predict(self,features,method=None):
        x=np.asarray(features,float)
        if x.ndim==1:
            x=x[None,:]
        if x.ndim!=2 or x.shape[1]!=self.feature_dimension or not np.isfinite(x).all():
            raise ValueError('Only finite pre-query feature matrices of the frozen dimension are accepted')
        if method not in (None,'hgb','gp'):
            raise ValueError('Unknown prediction method')
        result={}
        if method in (None,'hgb'):
            hgb=np.column_stack([m.predict(x) for m in self.hgb])
            hg=np.column_stack((hgb,np.ones(len(x))))
            result.update(hgb_cost=hgb,hgb_action=hg.argmin(axis=1))
        if method=='hgb':
            return result
        z=self.scaler.transform(x[:,self.feature_indices])
        gp=[];std=[]
        for m in self.gp:
            mu,sd=m.predict(z,return_std=True)
            gp.append(mu);std.append(sd)
        gp=np.column_stack(gp);std=np.column_stack(std)
        # Defer is an exact registered safe-home cost of one in this simulator.
        gu=np.column_stack((gp+self.gp_uncertainty_weight*std,np.ones(len(x))))
        result.update(gp_mean=gp,gp_std=std,gp_action=gu.argmin(axis=1))
        return result


def fit_selectors(pre_features,counterfactual_costs,arm_names,seed):
    x=np.asarray(pre_features,float);y=np.asarray(counterfactual_costs,float)
    if x.ndim!=2 or y.shape!=(len(x),len(arm_names)) or len(x)<30:
        raise ValueError('Counterfactual targets must align with independent pre-query parents')
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Nonfinite selector training data')
    hgb=[HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=7,learning_rate=.08,
          min_samples_leaf=20,l2_regularization=2.,early_stopping=False,random_state=int(seed))
          .fit(x,y[:,j]) for j in range(len(arm_names))]
    # Stable, nonconstant observed coordinates. No case/onset/truth/diagnostic is present.
    keep=np.flatnonzero(x.std(axis=0)>1e-10)
    scaler=StandardScaler().fit(x[:,keep])
    z=scaler.transform(x[:,keep])
    kernel=ConstantKernel(1.,constant_value_bounds='fixed')*Matern(
        length_scale=np.sqrt(max(1,len(keep))),length_scale_bounds='fixed',nu=1.5)+WhiteKernel(.04,noise_level_bounds='fixed')
    gp=[GaussianProcessRegressor(kernel=kernel,alpha=1e-6,optimizer=None,
         normalize_y=True,random_state=int(seed)).fit(z,y[:,j]) for j in range(len(arm_names))]
    return Selectors(tuple(arm_names),hgb,gp,scaler,keep,x.shape[1])


def calibrate_cost_envelope(model,pre_features,costs,coverage=.9):
    """One-sided split-conformal joint-arm diagnostic on independent parents.

    Scores use the maximum standardized cost residual over all candidate arms.
    Marginal coverage for the counterfactual arm vector requires exchangeable
    parents and a fixed trained model. It is not conditional group coverage and
    is not used to certify control. Action score weight remains predeclared.
    """
    pred=model.predict(pre_features)
    y=np.asarray(costs,float)
    sd=np.maximum(pred['gp_std'],.05)
    scores=np.max((y-pred['gp_mean'])/sd,axis=1)
    rank=int(np.ceil((len(scores)+1)*coverage))
    q=float(np.sort(scores)[rank-1]) if rank<=len(scores) else float('inf')
    upper=pred['gp_mean']+q*sd
    result={'coverage_target':coverage,'n':len(scores),'rank':rank,'q':q,
            'calibration_empirical_joint_coverage':float(np.mean(np.all(y<=upper+1e-12,axis=1))),
            'scope':'joint-arm marginal predictive cost envelope; no selected-group or safety guarantee',
            'used_to_change_policy_weight':False}
    model.calibration=result
    return result


def timed_choice(model,features,method,budget_s=.02,enforce_budget=True):
    if method not in ('hgb','gp'):
        raise ValueError('Unknown selector')
    tic=time.perf_counter()
    prediction=model.predict(features,method=method)
    elapsed=time.perf_counter()-tic
    chosen=int(prediction[method+'_action'][0])
    overrun=elapsed>budget_s
    if overrun and enforce_budget:
        chosen=len(model.arms)
    return chosen,{'measured_selector_seconds':elapsed,'selector_budget_seconds':budget_s,
                   'selector_overrun':overrun,'selector_watchdog_triggered':bool(overrun and enforce_budget),
                   'selected_configuration':
                   'defer' if chosen==len(model.arms) else model.arms[chosen]}
