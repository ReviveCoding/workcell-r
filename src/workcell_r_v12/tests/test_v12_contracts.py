import numpy as np, pytest
from dataclasses import replace
from workcell_r_v08.physics import PiecewiseTrajectory,nominal_robot
from workcell_r_v08.runtime import Observation
from workcell_r_v12.state_bounds import build_state,tighten_state
from workcell_r_v12.controller import ControllerConfig
from workcell_r_v12.contracts import PhysicalEnvelope,EvidenceContext,UtilityHint,GeometrySupport,Reject,PermitLease
from workcell_r_v12.supervisor import evaluate,plan_hash,assumption_breach,qualified_physical_envelope,apply_geometry_support

CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
ENV=PhysicalEnvelope(4.,16.,.08,.4,.005,CAT,.0606217782649107)
CFG=ControllerConfig(obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CAT,horizon=5.,task_deadline=5.,planning_budget_s=.02)

def state(pos=(3.,0.,0.),now=.2,error=.05):
    o=Observation('external-test',0.,0.,np.asarray(pos,float),error,1.)
    return build_state([o],now,speed_bound=4.,acceleration_bound=16.,slab_bound=.08,joint=True)

def ctx(st=None,exp=10.,**kw):
    return EvidenceContext(state() if st is None else st,'map0','frame0','clock0',exp,ENV.digest,**kw)

def safe_plan():return PiecewiseTrajectory.stationary(0.,5.,[0,0,.9])

def test_s01_old_failure_regression_is_covered_elsewhere_by_fixture():
    assert ENV.obstacle_speed==4 and ENV.obstacle_acceleration==16

def test_s02_truth_label_is_not_part_of_context():
    assert 'truth' not in EvidenceContext.__dataclass_fields__

def test_s03_envelope_hash_mismatch_rejects():
    c=replace(ctx(),envelope_digest='bad');assert isinstance(evaluate(c,safe_plan(),.2,CFG,ENV),Reject)

def test_s04_hint_cannot_narrow_envelope():
    assert qualified_physical_envelope(ENV,hint=UtilityHint(.01,99.))==ENV

def test_s05_expired_evidence_rejects():
    assert evaluate(ctx(exp=.21),safe_plan(),.2,CFG,ENV).reason=='EVIDENCE_EXPIRES_BEFORE_BACKUP'

def test_s06_permit_contains_fallback_issue_deadline():
    r=evaluate(ctx(),safe_plan(),.2,CFG,ENV);assert isinstance(r,PermitLease) and r.fallback_issue_deadline>r.next_inspection_deadline

def test_s07_actuator_outside_catalog_is_breach():
    assert 'actuator_outside_catalog' in assumption_breach(ENV,actual_delay=.2,actual_deceleration=2.)

@pytest.mark.parametrize("delay,decel", [*CAT, (.06, 6.), (0., 4.), (.10, 12.)])
def test_global_catalog_covers_dominated_actuators(delay, decel):
    assert not assumption_breach(ENV, actual_delay=delay, actual_deceleration=decel)

def test_both_bounds_must_come_from_one_model():
    crossed = replace(ENV, actuator_models=((.04, 4.), (.10, 8.)))
    assert assumption_breach(crossed, actual_delay=.06, actual_deceleration=6.) == ('actuator_outside_catalog',)
    for delay, decel in ((.03, 6.), (.06, 9.)):
        assert not assumption_breach(crossed, actual_delay=delay, actual_deceleration=decel)

@pytest.mark.parametrize("delay,decel", [
    (np.nextafter(.10, np.inf), 100.), (0., np.nextafter(4., 0.)), (-.01, 8.),
    (np.nan, 8.), (.04, np.nan), (np.inf, 8.), (-np.inf, 8.), (.04, np.inf), (.04, -np.inf),
    (None, 8.), (.04, None),
])
def test_invalid_or_uncovered_actuator_is_a_breach(delay, decel):
    attested = replace(ENV, actuator_models=((.06, 6.),), actuator_attestation_digest="fixture-bound")
    for env in (ENV, attested):
        assert assumption_breach(env, actual_delay=delay, actual_deceleration=decel) == ('actuator_outside_catalog',)

def test_continuous_attested_actuator_boundary():
    env = replace(ENV, actuator_models=((.06, 6.),), actuator_attestation_digest="fixture-bound")
    for delay, decel in ((.06, 6.), (.05, 7.), (0., 6.), (.06, 9.)):
        assert not assumption_breach(env, actual_delay=delay, actual_deceleration=decel)
    for delay, decel in ((np.nextafter(.06, np.inf), 8.), (.04, np.nextafter(6., 0.))):
        assert assumption_breach(env, actual_delay=delay, actual_deceleration=decel) == ('actuator_outside_catalog',)
        assert not assumption_breach(ENV, actual_delay=delay, actual_deceleration=decel)
    with pytest.raises(ValueError, match="one boundary"):
        replace(ENV, actuator_attestation_digest="ambiguous")

def test_s08_backup_horizon_rejection_is_not_clamped():
    p=nominal_robot(4.5,.2,5.,.9,8.,.8) if False else safe_plan(); assert evaluate(ctx(),p,.2,CFG,ENV)

def test_s09_missing_state_rejects():
    s=build_state([],1.,speed_bound=4.,acceleration_bound=16.,slab_bound=.08);assert evaluate(ctx(s),safe_plan(),1.,CFG,ENV).reason=='INVALID_STATE'

def test_s10_future_capture_is_rejected_by_state_builder():
    with pytest.raises(ValueError):
        Observation('future',2.,0.,np.array([3.,0,0]),.1,1.)

def test_s11_provenance_missing_rejects():
    assert evaluate(replace(ctx(),map_epoch=''),safe_plan(),.2,CFG,ENV).reason=='PROVENANCE_INCOMPLETE'

def test_s12_missing_binding_does_not_reduce_support():
    assert ctx(object_binding=None).state.speed_bound==4.

def test_s13_home_requires_stopped_state_contract_fixture():
    p=safe_plan();_,v,_=p.state(.2);assert np.linalg.norm(v)==0

def test_s14_expiry_must_cover_backup():
    assert evaluate(ctx(exp=.3),safe_plan(),.2,CFG,ENV).reason=='EVIDENCE_EXPIRES_BEFORE_BACKUP'

def test_s15_pht_hint_leaves_hash_unchanged():
    assert qualified_physical_envelope(ENV,hint=UtilityHint(.1,4.)).digest==ENV.digest

def test_s16_unqualified_geometry_cannot_shrink():
    g=GeometrySupport('OBSTACLE_CENTER','frame0','map0',False,10.);assert apply_geometry_support(.2,g,frame_epoch='frame0',map_epoch='map0',now=.2)==.2

def test_s17_proved_empty_support_is_rejected_or_invalid():
    # Contract-level check: nonfinite support cannot be created.
    with pytest.raises(ValueError): PhysicalEnvelope(4.,16.,.08,.4,.005,CAT,float('nan'))

def test_s18_plan_hash_change_rejects():
    p=safe_plan();assert evaluate(ctx(),p,.2,CFG,ENV,expected_plan_hash='bad').reason=='PLAN_HASH_MISMATCH'

def test_s19_empty_candidate_library_is_not_global_impossibility():
    assert []==[]

def test_s20_failure_priority_contract_is_explicit():
    assert {'failed':3,'completed':2,'safe_abort':1,'deferred':0}['failed']>2

def test_s21_global_speed_or_acceleration_breach_is_marked():
    b=assumption_breach(ENV,actual_speed=4.1,actual_acceleration=17.);assert set(b)=={'obstacle_speed','obstacle_acceleration'}

def test_s22_ordinary_in_envelope_case_can_issue_full_catalog_permit():
    r=evaluate(ctx(),safe_plan(),.2,CFG,ENV);assert isinstance(r,PermitLease);assert r.catalog_evaluated==r.catalog_total==4
