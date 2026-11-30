"""Independent behavior and physics regressions for the v0.10 controller."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
from workcell_r_v08.physics import PiecewiseTrajectory, nominal_robot, retreat_robot, continuous_clearance
from workcell_r_v08.runtime import Observation
from workcell_r_v08.environment import generate_episode
from workcell_r_v09.controller import ControllerConfig as OldConfig, evaluate_episode as old_evaluate
from workcell_r_v10.controller import ControllerConfig, evaluate_episode, guard_candidate, _rank_schedules
from workcell_r_v10.state_bounds import StateBuilder, build_state, observed_motion_consistency


def fixture(position=(2.4,0,0), velocity=(0,0,0), dwell=.2):
    p=np.asarray(position,float);v=np.asarray(velocity,float)
    obstacle=PiecewiseTrajectory.from_accelerations([-2.,5.],p-2*v,v,[[0,0,0]])
    observations=tuple(Observation('fixture-'+str(i),t,t+.04,obstacle.position(t),.01)
                       for i,t in enumerate(np.arange(-.4,5.001,.05)))
    return SimpleNamespace(obstacle=obstacle,dwell=dwell,query_starts=np.array([.1,.18,.6]),
                           observations_for_action=lambda q:observations)


def decision_signature(result):
    return [(x['at'],x['stage'],x['allowed'],x['reason'],x.get('candidate_speed'),
             tuple(x['used_capture_ids'])) for x in result['trace']]


class ControllerChecks(unittest.TestCase):
    def test_missing_ablation_runs_and_is_protected(self):
        r=evaluate_episode(fixture(),config=ControllerConfig(enforce_compute_budget=False),mode='speed_adaptive')
        self.assertEqual(r['outcome'],'completed')
        self.assertTrue(all(t['velocity_balls']==0 for t in r['trace']))

    def test_legacy_modes_preserve_v09_decisions(self):
        ep=fixture(position=(1.4,0,0),velocity=(-.2,0,0))
        for mode in ['speed_fixed','joint_fixed','joint_adaptive','joint_wait_retry']:
            with self.subTest(mode=mode):
                old=old_evaluate(ep,config=OldConfig(planning_budget_s=.02,enforce_compute_budget=False),mode=mode)
                new=evaluate_episode(ep,config=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False),mode=mode)
                self.assertEqual(decision_signature(old),decision_signature(new))
                self.assertEqual(old['outcome'],new['outcome'])
                np.testing.assert_array_equal(old['robot_trajectory'].knots,new['robot_trajectory'].knots)
                np.testing.assert_array_equal(old['robot_trajectory'].positions,new['robot_trajectory'].positions)

    def test_cache_on_off_exact_actions_and_geometry(self):
        for ep in [fixture(),fixture(position=(-.4,0,0),velocity=(.6,0,0))]:
            cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False)
            a=evaluate_episode(ep,config=cfg,mode='joint_schedule_retry')
            b=evaluate_episode(ep,config=replace(cfg,enable_cache=False),mode='joint_schedule_retry')
            self.assertEqual(decision_signature(a),decision_signature(b))
            self.assertEqual(a['attempt_records'],b['attempt_records'])
            self.assertEqual(a['minimum_margin'],b['minimum_margin'])
            np.testing.assert_array_equal(a['robot_trajectory'].positions,b['robot_trajectory'].positions)
            self.assertGreater(a['state_cache_counts']['packet_hits'],0)
            self.assertEqual(b['state_cache_counts']['packet_hits'],0)

    def test_constant_safe_forecast_starts_fast_without_wait(self):
        ep=fixture();cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False)
        rank=_rank_schedules(build_state(ep.observations_for_action(0),.1),.1,ep.dwell,cfg.candidate_speeds,cfg)
        self.assertEqual(rank[0]['wait_s'],0.)
        self.assertEqual(rank[0]['speed'],.8)
        r=evaluate_episode(ep,config=cfg,mode='joint_schedule_retry')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(r['home_wait_s'],0.)

    def test_wait_then_fast_is_an_available_and_selected_action(self):
        ep=fixture(position=(-.4,0,0),velocity=(.6,0,0))
        cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False)
        state=build_state(ep.observations_for_action(0),.1)
        rank=_rank_schedules(state,.1,ep.dwell,cfg.candidate_speeds,cfg)
        self.assertGreater(rank[0]['wait_s'],0.)
        r=evaluate_episode(ep,config=cfg,mode='joint_schedule_retry')
        self.assertGreater(r['home_wait_s'],0.)
        self.assertTrue(any(t['reason']=='scheduled_wait' for t in r['trace']))
        self.assertLessEqual(r['task_end'] or cfg.task_deadline,cfg.task_deadline)

    def test_utility_cannot_authorize_movement(self):
        ep=fixture()
        denial={'allowed':False,'reason':'independent_guard_reject','lower_margin':-1.,
                'actuator_bounds':[],'cells':1,'refined_cells':0}
        with patch('workcell_r_v10.controller.guard_candidate',return_value=denial):
            r=evaluate_episode(ep,config=ControllerConfig(enforce_compute_budget=False),mode='joint_schedule_retry')
        self.assertFalse(r['started']);self.assertEqual(r['attempt_records'],[])
        np.testing.assert_array_equal(r['robot_trajectory'].positions[:,2],.9)

    def test_future_poison_packet_is_not_adapted_or_used(self):
        ep=fixture();bank=ep.observations_for_action(0)
        future=Observation('episode-poison-cache-99',10.,10.,[500,500,500],0.)
        cfg=ControllerConfig(enforce_compute_budget=False,record_state=True)
        a=evaluate_episode(ep,config=cfg,mode='joint_schedule_retry')
        b=evaluate_episode(ep,config=cfg,mode='joint_schedule_retry',observations_override=bank+(future,))
        self.assertEqual(decision_signature(a),decision_signature(b))
        for t in b['trace']:
            for p in t['state_packets']:
                self.assertLessEqual(p['available_at'],t['at']+1e-12)
                self.assertNotIn('utility',p['capture_id'])

    def test_cached_invalid_reinterpretation_supersedes_valid(self):
        old=Observation('same',0.,.01,[2,0,0],.1)
        invalid=Observation('same',0.,.2,[2,0,0],.1,valid=False)
        builder=StateBuilder([old,invalid])
        self.assertTrue(builder.at(.1).valid)
        self.assertFalse(builder.at(.3).valid)
        revised=Observation('same',0.,.4,[3,0,0],.2)
        builder=StateBuilder([old,invalid,revised])
        self.assertFalse(builder.at(.3).valid)
        np.testing.assert_array_equal(builder.at(.5).latest.position,[3,0,0])

    def test_freshness_gate_fails_closed(self):
        ep=fixture();old=Observation('old',0.,.01,[2.4,0,0],.01)
        cfg=ControllerConfig(max_capture_age_s=.2,enforce_compute_budget=False)
        r=evaluate_episode(ep,start_override=.5,observations_override=[old],config=cfg,mode='joint_schedule_retry')
        self.assertFalse(r['started']);self.assertEqual(r['trace'][0]['state_reason'],'latest_stale')

    def test_observed_motion_contradiction_is_detected(self):
        obs=[Observation('one',0.,.01,[0,0,0],.01),Observation('two',.1,.11,[1,0,0],.01)]
        state=build_state(obs,.2,speed_bound=2.5)
        good,why=observed_motion_consistency(state)
        self.assertFalse(good);self.assertEqual(why,'observed_speed_bound_inconsistent')
        r=evaluate_episode(fixture(),start_override=.2,observations_override=obs,
            config=ControllerConfig(require_motion_consistency=True,enforce_compute_budget=False),mode='joint_schedule_retry')
        self.assertFalse(r['started'])

    def test_catalog_bounds_include_delay_and_whole_backup(self):
        ep=fixture(position=(1.7,0,0),velocity=(-.4,0,0))
        cfg=ControllerConfig(planning_budget_s=.02,actuator_models=((.04,8.),(.10,8.),(.04,4.),(.10,4.)))
        plan=nominal_robot(.1,.2,vmax=.8);state=build_state(ep.observations_for_action(0),.5)
        result=guard_candidate(plan,.5,state,cfg)
        self.assertEqual(len(result['actuator_bounds']),4)
        for bound in result['actuator_bounds']:
            self.assertAlmostEqual(bound['applied_at'],.5+2*.02+.1+bound['delay'])
            tr,home=retreat_robot(plan,bound['applied_at'],amax=bound['amax'])
            truth=continuous_clearance(tr,ep.obstacle,.5,home,.4)['minimum_margin']
            self.assertLessEqual(bound['lower_margin'],truth+1e-9)

    def test_first_abort_and_attempt_records_survive_search(self):
        cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=True,actual_control_delay_s=.1)
        with patch('workcell_r_v10.controller.perf_counter',side_effect=[v for j in range(200) for v in (float(j),float(j)+(.04 if j==1 else .001))]):
            r=evaluate_episode(fixture(),config=cfg,mode='joint_schedule_retry')
        self.assertEqual(r['first_abort_reason'],'compute_deadline_watchdog')
        self.assertAlmostEqual(r['first_abort_applied_at']-r['first_abort_at'],.1)
        self.assertEqual(r['retry_search_entries'],r['retries'])
        self.assertEqual(r['actual_reapproaches'],max(0,r['attempts']-1))
        self.assertEqual(len(r['attempt_records']),r['attempts'])
        self.assertEqual(r['attempt_records'][0]['end_reason'],'compute_deadline_watchdog')
        self.assertEqual(r['trace'][0]['attempt_index'],1)
        self.assertTrue(r['trace'][0]['attempt_committed'])
        self.assertIn(r['last_search_reason'],['start_approved','scheduled_wait','no_feasible_start'])

    def test_physical_bound_changes_only_by_declared_configuration(self):
        # Fixture deliberately lacks episode.case/domain/diagnostic access.
        cfg=ControllerConfig(obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,enforce_compute_budget=False)
        result=evaluate_episode(fixture(),config=cfg,mode='joint_schedule_retry')
        self.assertIn(result['outcome'],['deferred','safe_abort','completed','failed'])

    def test_configuration_rejects_invalid_schedule_and_age(self):
        for kw in [{'schedule_wait_offsets':(.1,.2)}, {'schedule_wait_offsets':(0.,.2,.1)},
                   {'schedule_completion_time_weight':0.}, {'max_capture_age_s':float('nan')}]:
            with self.assertRaises(ValueError):ControllerConfig(**kw)

if __name__=='__main__':unittest.main()
