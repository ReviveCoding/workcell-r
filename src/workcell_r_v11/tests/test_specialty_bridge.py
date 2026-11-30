import unittest
from dataclasses import replace,asdict
from unittest.mock import patch
import numpy as np

from workcell_r_v08.runtime import Observation
from workcell_r_v08.physics import nominal_robot,retreat_robot,PiecewiseTrajectory,continuous_clearance
from workcell_r_v10.state_bounds import build_state
from workcell_r_v11.controller import ControllerConfig,guard_candidate
from workcell_r_v11.specialty_bridge import (GeometryRole,fixture_health,fixture_directional,
    attach_directional_center,guard_one_candidate,plan_one_decision,state_support_fingerprint)


CATALOG=((.04,8.),(.10,8.),(.04,4.),(.10,4.))


def config():
    return ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False,actuator_models=CATALOG,
        obstacle_speed_bound=.1,obstacle_acceleration_bound=0.,enable_monitor_utility=True,
        enable_departure_windows=True,max_capture_age_s=.2)


def center_fixture():
    cfg=config();now=.85
    state=build_state([Observation('center-fixture',now,now,np.array([.55,0.,0.]),.26)],now,
        speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
    return cfg,now,state,fixture_directional(state,cfg)


class SpecialtyBridgeTests(unittest.TestCase):
    def test_health_route_changes_only_utility_catalog_and_physical_guard_gets_original(self):
        cfg=config();before=asdict(cfg);now=.12
        state=build_state([Observation('far',now,now,np.array([3.,0.,0.]),.01)],now,
            speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
        model,history,context=fixture_health(now,.15,3.)
        with patch('workcell_r_v11.specialty_bridge.guard_candidate',side_effect=guard_candidate) as spy:
            out=plan_one_decision(state,now,.3,cfg,health_model=model,health_records=history,health_context=context)
            self.assertTrue(spy.called)
            self.assertTrue(all(call.args[3] is cfg for call in spy.call_args_list))
        self.assertEqual(asdict(cfg),before)
        self.assertEqual(out['physical_actuator_models'],list(CATALOG))
        np.testing.assert_allclose(out['forecast_actuator_models'],[(.15,3.)])
        self.assertTrue(out['permission'])
        self.assertTrue(out['guard_checks'][0]['all_declared_models_evaluated'])

    def test_future_completed_record_does_not_change_ranking_or_guard(self):
        cfg=config();now=.12
        state=build_state([Observation('far',now,now,np.array([1.,0.,0.]),.1)],now,
            speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
        model,history,context=fixture_health(now,.025,8.)
        future=replace(history[0],sample_id='future',command_at=1.,brake_onset_at=1.3,
            stopped_at=2.,available_at=3.,load_kg=100.,temperature_c=80.)
        a=plan_one_decision(state,now,.3,cfg,health_model=model,health_records=history,health_context=context)
        b=plan_one_decision(state,now,.3,cfg,health_model=model,health_records=[*history,future],health_context=context)
        for key in ('ranked_candidates','selected_candidate','decision','permission','health_prediction','guard_checks'):
            self.assertEqual(a[key],b[key],key)

    def test_missing_evidence_and_role_mismatch_preserve_base_object(self):
        cfg,now,state,req=center_fixture()
        for bad in (replace(req,physical_attestation=None),replace(req,binding=None),
                    replace(req,role=GeometryRole.OCCUPIED_BODY),replace(req,extent_half_sizes=np.array([.01,0,0])),
                    replace(req,binding=replace(req.binding,state_fingerprint='wrong')),
                    replace(req,physical_attestation=replace(req.physical_attestation,valid_until=1.))):
            wrapped,receipt=attach_directional_center(state,bad,cfg,allow_synthetic=True)
            self.assertIs(wrapped,state);self.assertFalse(receipt['applied'])
        wrapped,receipt=attach_directional_center(state,req,cfg)
        self.assertIs(wrapped,state);self.assertEqual(receipt['reason'],'synthetic_binding_not_deployment_evidence')

    def test_center_support_cannot_attach_to_unrelated_state_or_motion_bound(self):
        cfg,now,state,req=center_fixture()
        other=build_state([Observation('other',now,now,np.array([-.55,0.,0.]),.26)],now,
            speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
        binding=replace(req.binding,state_fingerprint=state_support_fingerprint(other))
        wrapped,receipt=attach_directional_center(other,replace(req,binding=binding),cfg,allow_synthetic=True)
        self.assertIs(wrapped,other);self.assertEqual(receipt['reason'],'same_center_support_intersection_unverified')
        wrapped,receipt=attach_directional_center(state,replace(req,speed_bound=.2),cfg,allow_synthetic=True)
        self.assertIs(wrapped,state);self.assertEqual(receipt['reason'],'state_or_motion_support_mismatch')

    def test_directional_center_bound_against_same_center_support_samples(self):
        cfg,now,state,req=center_fixture();wrapped,receipt=attach_directional_center(state,req,cfg,allow_synthetic=True)
        self.assertTrue(receipt['applied']);rng=np.random.default_rng(202611271105)
        L=req.physical_attestation.residual_shape
        for t in (now,now+.2,now+.6):
            u=rng.normal(size=(3000,3));u/=np.linalg.norm(u,axis=1)[:,None];u*=rng.random(3000)[:,None]**(1/3)
            v=rng.normal(size=(3000,3));v/=np.linalg.norm(v,axis=1)[:,None];v*=rng.random(3000)[:,None]**(1/3)
            centers=req.center+u@L.T+v*.1*(t-now)
            centers=centers[np.abs(centers[:,2])<=state.slab_bound]
            for point in rng.normal(size=(30,3)):
                bound=float(wrapped.distance_lower(point,[t])[0])
                sampled=float(np.linalg.norm(centers-point,axis=1).min())
                self.assertLessEqual(bound,sampled+1e-10)

    def test_exact_guard_approval_checks_every_physical_model_and_continuous_paths(self):
        cfg,now,state,req=center_fixture();plan=nominal_robot(0.,.3,5.,vmax=.8)
        base=guard_one_candidate(plan,now,state,cfg)
        supported=guard_one_candidate(plan,now,state,cfg,directional_request=req,allow_synthetic=True)
        self.assertFalse(base['guard']['allowed']);self.assertTrue(supported['guard']['allowed'])
        self.assertTrue(supported['all_declared_models_evaluated'])
        self.assertEqual([(x['delay'],x['amax']) for x in supported['guard']['actuator_bounds']],list(CATALOG))
        rng=np.random.default_rng(202611271106)
        for _ in range(12):
            u=rng.normal(size=3);u=u/max(1.,np.linalg.norm(u))
            center=req.center+req.physical_attestation.residual_shape@u
            velocity=rng.normal(size=3);velocity[2]=0.;velocity=.1*velocity/max(1.,np.linalg.norm(velocity))
            obstacle=PiecewiseTrajectory.from_accelerations([0.,5.],center-now*velocity,velocity,[[0.,0.,0.]])
            for delay,acceleration in CATALOG:
                applied=now+2*cfg.planning_budget_s+cfg.interval_s+delay
                backup,home=retreat_robot(plan,applied,horizon=5.,home_z=.9,amax=acceleration,vmax=1.6)
                actual=continuous_clearance(backup,obstacle,now,home,cfg.radius)
                self.assertFalse(actual['failed'])
                self.assertGreaterEqual(actual['minimum_margin']+1e-9,supported['guard']['lower_margin'])

    def test_stale_base_state_cannot_be_rescued_by_directional_support(self):
        cfg,now,state,req=center_fixture()
        cfg=replace(cfg,max_capture_age_s=.01)
        old=build_state([Observation('old',now-.1,now-.1,np.array([.55,0.,0.]),.26)],now,
            speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
        plan=nominal_robot(0.,.3,5.,vmax=.8)
        out=guard_one_candidate(plan,now,old,cfg,directional_request=req,allow_synthetic=True)
        self.assertFalse(out['guard']['allowed']);self.assertEqual(out['guard']['reason'],'latest_stale')

    def test_full_decision_overrun_discards_an_otherwise_approved_start(self):
        cfg=replace(config(),enforce_compute_budget=True);now=.12
        state=build_state([Observation('far',now,now,np.array([3.,0.,0.]),.01)],now,
            speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
        with patch('workcell_r_v11.specialty_bridge.perf_counter',side_effect=[0.,1.]):
            result=plan_one_decision(state,now,.3,cfg)
        self.assertTrue(result['guard_checks'][0]['guard']['allowed'])
        self.assertFalse(result['permission'])
        self.assertEqual(result['decision'],'compute_deadline_watchdog_defer')


if __name__=='__main__':unittest.main()
