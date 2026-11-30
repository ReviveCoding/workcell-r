"""Meaningful decision, statistical and contract regressions using synthetic fixtures."""
from dataclasses import replace
import io
import math
import joblib
import numpy as np
import pytest
from scipy.stats import binom
from sklearn.preprocessing import StandardScaler

from workcell_r_v10.selection import (Selectors, fit_selectors, freeze_selection,
    calibrate_selected_cost, calibrated_upper, calibrate_cost_envelope,
    coverage_report, timed_choice)
from workcell_r_v10.certification import (paired_noninferiority_test,
    completion_floor_test, certify_constrained_family, bounded_mean_upper,
    cost_support_planning_floor, REQUIRED_ASSUMPTIONS)
from workcell_r_v10.contracts import (calibrate_actuator_catalog,
    resolve_actuator_catalog, ActuatorSupportAttestation, catalog_fingerprint,
    calibrate_occupancy_residuals, TaskFrameTransform, corrected_occupancy_observation)


class ConstantModel:
    def __init__(self,value,std=.05):self.value=value;self.std=std
    def predict(self,x,return_std=False):
        y=np.full(len(x),self.value)
        return (y,np.full(len(x),self.std)) if return_std else y


class PiecewiseModel:
    def predict(self,x,return_std=False):
        y=np.where(x[:,0]>0,.5,2.)
        return (y,np.full(len(x),.05)) if return_std else y


def dummy_model():
    scaler=StandardScaler().fit([[-1.],[1.]])
    return Selectors(('low_cost','productive'),[ConstantModel(.9),ConstantModel(1.2)],
        [ConstantModel(.9),ConstantModel(1.2)],[ConstantModel(0),ConstantModel(.5)],
        [ConstantModel(0),ConstantModel(.5)],scaler,np.array([0]),1,
        train_parent_ids=('train',))


def freeze_dummy():
    m=dummy_model();x=np.ones((20,1));cost=np.tile([.9,1.2],(20,1))
    complete=np.column_stack((np.zeros(20),np.arange(20)%2))
    freeze_selection(m,x,cost,complete,complete[:,1],parent_ids=[f's{i}' for i in range(20)],weights=(0,1))
    return m


def test_service_constraint_changes_weight_without_evaluation_data():
    m=freeze_dummy()
    for method in ('hgb','gp'):
        assert m.frozen_weights[method]==1
        assert m.selection_report['methods'][method]['selection_constraints_satisfied']
        assert m.predict([[1]],method,weight=0)[method+'_action'][0]==0
        assert m.predict([[1]],method)[method+'_action'][0]==1
    with pytest.raises(ValueError,match='reselected'):
        freeze_selection(m,np.ones((20,1)),np.ones((20,2)),np.zeros((20,2)),np.zeros(20))


def test_infeasible_selection_is_explicit_and_split_overlap_rejected():
    m=dummy_model();x=np.ones((20,1));cost=np.tile([.9,1.2],(20,1));complete=np.zeros((20,2))
    report=freeze_selection(m,x,cost,complete,np.ones(20),weights=(0,1))
    assert all(not v['selection_constraints_satisfied'] for v in report['methods'].values())
    m=dummy_model()
    with pytest.raises(ValueError,match='overlaps'):
        freeze_selection(m,x,cost,complete,np.zeros(20),parent_ids=['train']+[f'new{i}' for i in range(19)])


def test_selected_calibration_is_post_freeze_and_does_not_change_actions():
    m=freeze_dummy();x=np.ones((30,1));cost=np.tile([.9,1.45],(30,1))
    before=m.predict(x,'hgb')['hgb_action'].copy()
    cal=calibrate_selected_cost(m,x,cost,'hgb',parent_ids=[f'c{i}' for i in range(30)])
    assert cal['n_selected_configurations']==30 and not cal['used_to_change_policy']
    assert np.array_equal(before,m.predict(x,'hgb')['hgb_action'])
    upper=calibrated_upper(m,x,'hgb')['selected_cost_upper']
    assert np.allclose(upper,1.45)
    report=coverage_report(m,x,cost,'hgb',started=np.zeros(30,bool))
    assert report['n_active_configurations']==30 and report['physical_starts']==0
    assert report['selected_cost_coverage']==1
    m.frozen_weights['hgb']=0
    with pytest.raises(ValueError,match='changed'):
        calibrated_upper(m,x,'hgb')


def test_independent_calibration_rejects_selection_overlap():
    m=freeze_dummy()
    with pytest.raises(ValueError,match='overlaps'):
        calibrate_selected_cost(m,np.ones((20,1)),np.ones((20,2)),'hgb',parent_ids=[f's{i}' for i in range(20)])


def test_selected_calibration_exposes_vacuity_with_no_active_samples():
    m=freeze_dummy();m.hgb=[ConstantModel(2),ConstantModel(2)];m.hgb_complete=[ConstantModel(0),ConstantModel(0)]
    cal=calibrate_selected_cost(m,np.ones((20,1)),np.ones((20,2)),'hgb')
    assert cal['vacuous'] and cal['q'] is None and cal['n_selected_configurations']==0
    r=coverage_report(m,np.ones((20,1)),np.ones((20,2)),'hgb')
    assert r['selected_cost_coverage'] is None


def test_rare_selection_coverage_is_not_hidden_by_marginal_joint_coverage():
    scaler=StandardScaler().fit([[-1.],[1.]])
    m=Selectors(('active',),[PiecewiseModel()],[PiecewiseModel()],
        [ConstantModel(.2)],[ConstantModel(.2)],scaler,np.array([0]),1)
    sx=np.array([[-1.],[1.]]*10);sc=np.where(sx>0,1.2,1.)
    freeze_selection(m,sx,sc,np.zeros_like(sc),np.zeros(20),weights=(0,))
    x=np.r_[np.ones((10,1)),-np.ones((490,1))];cost=np.where(x>0,1.2,1.)
    calibrate_cost_envelope(m,x,cost)
    calibrate_selected_cost(m,x,cost,'gp')
    r=coverage_report(m,x,cost,'gp')
    assert r['joint_arm_coverage']>=.9
    assert r['old_joint_envelope_selected_coverage']==0
    assert r['selected_cost_coverage']==1
    assert r['n_active_configurations']==10


def test_features_reject_nan_wrong_dimensions_and_negative_weight():
    m=freeze_dummy()
    for x in [[[np.nan]],[[1,2]]]:
        with pytest.raises(ValueError):m.predict(x,'hgb')
    with pytest.raises(ValueError):m.predict([[1]],'hgb',weight=-1)
    with pytest.raises(ValueError):timed_choice(m,[[1]],'hgb',budget_s=0)


def test_fitted_policy_fingerprint_survives_joblib_but_detects_learned_state_changes():
    rng=np.random.default_rng(np.random.SeedSequence([20261126,1002,99]))
    x=rng.normal(size=(80,55));co=np.column_stack((x[:,0]>.4,x[:,1]>.4))
    costs=np.where(co,.02,1.12)
    m=fit_selectors(x[:40],costs[:40],co[:40],['a','b'],1002,parent_ids=range(40))
    freeze_selection(m,x[40:60],costs[40:60],co[40:60],co[40:60,0],parent_ids=range(40,60))
    for method in ('hgb','gp'):
        calibrate_selected_cost(m,x[60:],costs[60:],method,parent_ids=range(60,80))
    expected={method:m.policy_fingerprint(method) for method in ('hgb','gp')}
    buffer=io.BytesIO();joblib.dump(m,buffer);buffer.seek(0);loaded=joblib.load(buffer)
    for method in ('hgb','gp'):
        assert loaded.policy_fingerprint(method)==expected[method]
        a=calibrated_upper(m,x[60:],method);b=calibrated_upper(loaded,x[60:],method)
        assert np.array_equal(a['action'],b['action'])
        assert np.array_equal(a['selected_cost_upper'],b['selected_cost_upper'])
    loaded.hgb[0]._predictors[0][0].nodes['value'][0]+=1.
    with pytest.raises(ValueError,match='changed'):calibrated_upper(loaded,x[60:],'hgb')
    loaded.gp[0].alpha_[0]+=1.
    with pytest.raises(ValueError,match='changed'):calibrated_upper(loaded,x[60:],'gp')


def test_noninferiority_identical_policies_can_pass_with_enough_pairs():
    co=np.arange(1200)%5==0
    r=paired_noninferiority_test(co,co,.01,.05/12)
    assert r['passes_at_policy_level']
    assert r['deficit_upper_bound_at_policy_level']<.01
    small=paired_noninferiority_test(co[:50],co[:50],.01,.05/12)
    assert not small['passes_at_policy_level']
    superiority=paired_noninferiority_test(co,co,0,.05/12)
    assert superiority['p_value']==1


def test_noninferiority_rejects_observed_large_deficit_and_zero_margin_matches_exact():
    c=np.zeros(1000,bool);r=c.copy();r[:50]=1
    assert not paired_noninferiority_test(c,r,.01,.05)['passes_at_policy_level']
    c=np.zeros(1000,bool);c[:20]=1;r=np.zeros(1000,bool)
    out=paired_noninferiority_test(c,r,0,.05)
    assert out['p_value']==binom.sf(19,20,.5)
    with pytest.raises(ValueError):paired_noninferiority_test(c,r,-.1)


def test_completion_floor_and_bernstein_support_are_not_weakened():
    co=np.arange(1000)<100
    assert completion_floor_test(co,.05,.05/12)['passes_at_policy_level']
    assert not completion_floor_test(np.zeros(1000),.05,.05/12)['passes_at_policy_level']
    u=bounded_mean_upper(np.zeros(2000),(0,21),.05/12)
    assert abs(u-.151333426266)<1e-11
    plan=cost_support_planning_floor(.01)
    assert plan['minimum_n_support_term_only']>30000


def certificate_fixture():
    n=1200;ex=np.ones((n,1),bool);bad=np.zeros_like(ex);co=(np.arange(n)%5==0)[:,None]
    return dict(executed=ex,failed=bad,groups={'all':np.ones(n,bool),'half':np.arange(n)<600},
        policy_names=['candidate'],independent_unit_ids=list(range(n)),alpha=.05,delta=.05/3,
        assumptions={k:True for k in REQUIRED_ASSUMPTIONS},completed=co,comparator_completed=co[:,0],
        losses=np.full((n,1),.2),comparator_losses=np.full(n,1.5),loss_bounds=(0,21))


def test_constrained_iut_combines_service_risk_and_cost_and_declared_assumptions():
    args=certificate_fixture();r=certify_constrained_family(**args)
    assert r['certified_policy_names']==['candidate']
    assert not r['physical_robot_safety_certification']
    args['assumptions']['future_population_matches_certification']=False
    assert not certify_constrained_family(**args)['certified_policy_names']


def test_rare_risk_group_blocks_release_even_when_utility_passes():
    args=certificate_fixture();args['groups']['rare']=np.arange(1200)<2
    r=certify_constrained_family(**args)
    assert r['policies'][0]['utility_criteria_pass']
    assert not r['certified_policy_names']


CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.))


def health_calibration():
    return calibrate_actuator_catalog(np.tile([1.,0,0,0],(120,1)),np.zeros(120,int),CAT,
        list(range(120)),model_id='fixture-health',evidence_id='synthetic-calibration',
        evidence_kind='synthetic_fixture',coverage=.99)


def health_resolution(cal,**kw):
    args=dict(probabilities=[1.,0,0,0],calibration=cal,catalog=CAT,model_id='fixture-health',
        captured_at=1.,available_at=1.02,valid_until=3.,now=1.05,required_until=2.5)
    args.update(kw);return resolve_actuator_catalog(**args)


def test_health_statistical_subset_cannot_authorize_physical_shrinkage():
    cal=health_calibration()
    assert health_resolution(cal)['reason']=='synthetic_calibration_not_deployment_evidence'
    r=health_resolution(cal,allow_synthetic=True)
    assert r['models']==CAT and r['proposed_indices']==[0]
    assert r['reason']=='statistical_subset_lacks_physical_support'


def test_health_attestation_requires_catalog_horizon_and_contains_all_possible_models():
    cal=health_calibration()
    a=ActuatorSupportAttestation(catalog_fingerprint(CAT),(0,),'fixture-support','synthetic_fixture',1.,3.)
    r=health_resolution(cal,allow_synthetic=True,support_attestation=a)
    assert r['narrowed'] and r['models']==(CAT[0],)
    for changed in [replace(a,valid_until=2.),replace(a,allowed_indices=(0,1)),replace(a,catalog_fingerprint='wrong')]:
        r=health_resolution(cal,allow_synthetic=True,support_attestation=changed)
        assert not r['narrowed'] and r['models']==CAT
    assert health_resolution(cal,allow_synthetic=True,support_attestation=a,now=1.5)['fallback']
    assert health_resolution(cal,allow_synthetic=True,support_attestation=a,available_at=1.1)['fallback']


def occupancy_fixture():
    pred=np.zeros((120,3));truth=pred.copy();truth[:,0]=.03
    cal=calibrate_occupancy_residuals(pred,truth,list(range(120)),model_id='fixture-abc',
        evidence_id='fixture-abc-calibration',evidence_kind='synthetic_fixture',coverage=.99)
    tr=TaskFrameTransform('sensor','task',3,np.eye(4),.02,math.pi/3,1.01,2.,'fixture-frame','synthetic_fixture')
    return cal,tr


def occupancy(cal,tr,**kw):
    args=dict(center=[1.,0,0],extent_radius=.1,calibration=cal,transform=tr,capture_id='obs-1',
        captured_at=1.,available_at=1.02,source_frame='sensor',map_revision=3,map_id=0,model_id='fixture-abc',now=1.05)
    args.update(kw);return corrected_occupancy_observation(**args)


def test_abc_statistical_calibration_is_not_silently_a_physical_bound():
    cal,tr=occupancy_fixture()
    assert occupancy(cal,tr)['reason']=='synthetic_fixture_not_deployment_evidence'
    r=occupancy(cal,tr,allow_synthetic=True)
    assert not r['accepted'] and r['reason']=='statistical_radius_is_not_physical_support'
    assert abs(r['statistical_residual_radius']-.03)<1e-12


def test_abc_transforms_geometry_with_rotation_and_translation_uncertainty():
    cal,tr=occupancy_fixture()
    r=occupancy(cal,tr,allow_synthetic=True,physical_residual_bound=.05,
        physical_support_evidence_id='fixture-physical',physical_support_evidence_kind='synthetic_fixture')
    assert r['accepted'] and abs(r['observation'].error_radius-1.17)<1e-12
    assert r['observation'].available_at==1.02
    rotated=np.array([math.cos(math.pi/3),math.sin(math.pi/3),0])
    assert np.linalg.norm(rotated-r['observation'].position)+.02+.1+.05 <= r['observation'].error_radius+1e-12
    assert not occupancy(cal,tr,allow_synthetic=True,map_revision=4)['accepted']
    assert not occupancy(cal,tr,allow_synthetic=True,map_id=1)['accepted']
    assert not occupancy(cal,tr,allow_synthetic=True,available_at=1.1)['accepted']
    assert not occupancy(cal,tr,allow_synthetic=True,now=2.1)['accepted']


def test_calibration_rejects_correlated_identity_relabelling_and_fit_overlap():
    with pytest.raises(ValueError):
        calibrate_actuator_catalog(np.tile([1.,0,0,0],(10,1)),np.zeros(10,int),CAT,[1]*10,
            model_id='x',evidence_id='y',evidence_kind='synthetic_fixture')
    with pytest.raises(ValueError):
        calibrate_occupancy_residuals(np.zeros((10,3)),np.zeros((10,3)),list(range(10)),
            model_id='x',evidence_id='y',evidence_kind='synthetic_fixture',training_parent_ids=[2])
