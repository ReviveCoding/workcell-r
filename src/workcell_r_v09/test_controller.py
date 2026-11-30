"""Independent state coverage and physical runtime checks for v0.9."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import unittest
import numpy as np

from workcell_r_v08.environment import generate_episode
from workcell_r_v08.runtime import Observation
from workcell_r_v08.physics import PiecewiseTrajectory,nominal_robot,retreat_robot,continuous_clearance
from .state_bounds import build_state,synthetic_packet,relative_error_radius,REVISED_INFLUENCE,EDGE_BOUNDS
from .controller import ControllerConfig,guard_candidate,continuous_bound,evaluate_episode,MODES


def fixture(position=(2.4,0,0),velocity=(0,0,0),dwell=.2):
    p=np.asarray(position,float);v=np.asarray(velocity,float)
    obstacle=PiecewiseTrajectory.from_accelerations([-2.,5.],p-2*v,v,[[0,0,0]])
    observations=tuple(Observation('fixture-'+str(i),t,t+.04,obstacle.position(t),.01)
                       for i,t in enumerate(np.arange(-.4,5.001,.05)))
    return SimpleNamespace(obstacle=obstacle,dwell=dwell,query_starts=np.array([.1,.18,.6]),
                           observations_for_action=lambda q:observations)


class StateChecks(unittest.TestCase):
    def test_future_and_invalid_latest(self):
        old=Observation('old',0,.1,[2,0,0],.1)
        new=Observation('new',.2,.5,[0,0,0],.1,valid=False)
        state=build_state([old,new],.3)
        self.assertTrue(state.valid);self.assertEqual(state.latest.capture_id,'old')
        self.assertFalse(build_state([old,new],.6).valid)

    def test_shared_map_difference_cancels(self):
        map_radius=np.sqrt(3)*(np.abs(REVISED_INFLUENCE[8])@EDGE_BOUNDS)
        a=synthetic_packet(Observation('episode-1-stream-0',0,.04,[1,0,0],map_radius+.07))
        b=synthetic_packet(Observation('episode-1-stream-4',.2,.24,[1.1,0,0],map_radius+.07))
        self.assertAlmostEqual(relative_error_radius(a,b),.14)
        self.assertAlmostEqual(relative_error_radius(a,b,False),.14+2*map_radius)

    def test_shared_map_off_has_wider_velocity_support(self):
        ep=generate_episode(900000081,with_labels=False)
        a=build_state(ep.observations_for_action(0),.9,shared_map=True)
        b=build_state(ep.observations_for_action(0),.9,shared_map=False)
        self.assertEqual(len(a.velocity_balls),len(b.velocity_balls))
        self.assertTrue(all(x.radius<=y.radius+1e-12 for x,y in zip(a.velocity_balls,b.velocity_balls)))
        self.assertTrue(any(x.radius<y.radius-1e-5 for x,y in zip(a.velocity_balls,b.velocity_balls)))

    def test_unknown_packets_receive_no_cancellation_credit(self):
        a=synthetic_packet(Observation('external-A',0,.01,[1,0,0],.2))
        b=synthetic_packet(Observation('external-B',.2,.21,[1,0,0],.3))
        self.assertAlmostEqual(relative_error_radius(a,b),.5)

    def test_position_and_velocity_coverage_known_domain(self):
        checks=0
        for domain in ('nominal','joint_shift'):
            for seed in range(900000001,900000005):
                ep=generate_episode(seed,domain,with_labels=False)
                for now in (.15,.55,1.,2.,3.):
                    state=build_state(ep.observations_for_action(1),now)
                    times=np.linspace(now,min(5.,now+1.),13)
                    centers,radii=state.centers_radii(times)
                    truth=ep.obstacle.position(times)
                    self.assertTrue(np.all(np.linalg.norm(truth[None,:,:]-centers,axis=-1)<=radii+1e-9))
                    for vb in state.velocity_balls:
                        actual=ep.obstacle.state(vb.at)[1]
                        self.assertLessEqual(np.linalg.norm(actual-vb.center),vb.radius+1e-9)
                    checks+=1
        self.assertEqual(checks,40)

    def test_future_packet_cannot_change_state(self):
        ep=generate_episode(900000021,with_labels=False)
        bank=ep.observations_for_action(0)
        a=build_state(bank,.5)
        b=build_state([o for o in bank if o.available_at<=.5],.5)
        ts=np.linspace(.5,1.,8)
        ca,ra=a.centers_radii(ts);cb,rb=b.centers_radii(ts)
        np.testing.assert_allclose(ca,cb);np.testing.assert_allclose(ra,rb)


class GuardChecks(unittest.TestCase):
    def test_each_catalog_path_bounded_by_independent_geometry(self):
        cfg=ControllerConfig(actuator_models=((.04,8.),(.1,8.),(.04,4.),(.1,4.)))
        for domain in ('nominal','joint_shift'):
            for seed in range(900000031,900000035):
                ep=generate_episode(seed,domain,with_labels=False)
                plan=nominal_robot(.1,.4,vmax=.8)
                state=build_state(ep.observations_for_action(1),.6)
                result=guard_candidate(plan,.6,state,cfg)
                self.assertEqual(len(result['actuator_bounds']),4)
                for bound in result['actuator_bounds']:
                    tr,home=retreat_robot(plan,bound['applied_at'],amax=bound['amax'])
                    actual=continuous_clearance(tr,ep.obstacle,.6,home,.4)['minimum_margin']
                    self.assertLessEqual(bound['lower_margin'],actual+1e-9)

    def test_adaptive_refinement_preserves_parent_lower(self):
        ep=generate_episode(900000051,with_labels=False)
        cfg=ControllerConfig();state=build_state(ep.observations_for_action(0),.8)
        plan=nominal_robot(.1,.4,vmax=.8)
        tr,home=retreat_robot(plan,1.,amax=8.)
        coarse=continuous_bound(tr,.8,home,state,cfg,adaptive=False)
        fine=continuous_bound(tr,.8,home,state,cfg,adaptive=True)
        self.assertGreaterEqual(fine['lower_margin'],coarse['lower_margin']-1e-12)

    def test_catalog_minimum_not_one_extreme(self):
        ep=fixture(position=(1.7,0,0),velocity=(-.4,0,0))
        cfg=ControllerConfig(actuator_models=((.04,8.),(.1,8.),(.04,4.),(.1,4.)))
        state=build_state(ep.observations_for_action(0),.5)
        result=guard_candidate(nominal_robot(.1,.2,vmax=.8),.5,state,cfg)
        self.assertEqual(result['lower_margin'],min(x['lower_margin'] for x in result['actuator_bounds']))


class ExecutionChecks(unittest.TestCase):
    def test_nonfinite_configuration_rejected(self):
        for kwargs in ({'obstacle_acceleration_bound':float('nan')},
                       {'actual_control_delay_s':float('inf')},
                       {'candidate_speeds':(float('nan'),)}):
            with self.assertRaises(ValueError):ControllerConfig(**kwargs)

    def test_deadline_and_complete_path(self):
        result=evaluate_episode(fixture(),config=ControllerConfig(enforce_compute_budget=False),mode='joint_adaptive')
        self.assertEqual(result['outcome'],'completed')
        self.assertLessEqual(result['task_end'],5.)
        np.testing.assert_allclose(result['robot_trajectory'].position(5.),[0,0,.9],atol=1e-9)
        self.assertGreater(result['reserved_compute_seconds'],0)

    def test_late_start_defers_without_teleport(self):
        r=evaluate_episode(fixture(),start_override=4.,mode='joint_wait_retry')
        self.assertEqual(r['outcome'],'deferred');self.assertEqual(r['attempts'],0)
        np.testing.assert_allclose(r['robot_trajectory'].positions[:,2],.9)

    def test_home_wait_does_not_reset_task_deadline(self):
        r=evaluate_episode(fixture(position=(.2,0,0)),config=ControllerConfig(enforce_compute_budget=False),mode='joint_wait_retry')
        self.assertEqual(r['outcome'],'deferred')
        self.assertGreater(r['home_wait_s'],0)
        self.assertTrue(all(t['at']<5 for t in r['trace']))
        self.assertEqual(r['evaluation_end'],5.)

    def test_initial_compute_overrun_does_not_start(self):
        with patch('workcell_r_v09.controller.perf_counter',side_effect=[0.,.1]):
            r=evaluate_episode(fixture(),mode='joint_adaptive')
        self.assertFalse(r['started']);self.assertEqual(r['compute_watchdogs'],1)

    def test_wait_after_long_overrun_waits_for_worker(self):
        values=[0.,.5]+[v for j in range(100) for v in (1.+j,1.+j+.001)]
        with patch('workcell_r_v09.controller.perf_counter',side_effect=values):
            r=evaluate_episode(fixture(),mode='joint_wait')
        self.assertTrue(r['trace'][0]['compute_overrun'])
        self.assertGreaterEqual(r['trace'][1]['at'],r['trace'][0]['result_available_at'])

    def test_recorded_watchdog_trace_replays_exact_actions(self):
        cfg=ControllerConfig()
        first=evaluate_episode(fixture(),config=cfg,mode='joint_adaptive',compute_times_override=[.001,.04])
        again=evaluate_episode(fixture(),config=cfg,mode='joint_adaptive',compute_times_override=first['compute_times_s'])
        self.assertEqual(first['outcome'],again['outcome'])
        self.assertEqual(first['abort_at'],again['abort_at'])
        np.testing.assert_allclose(first['robot_trajectory'].positions,again['robot_trajectory'].positions)

    def test_reserved_model_keeps_overrun_as_feasibility_only(self):
        cfg=ControllerConfig(enforce_compute_budget=False)
        with patch('workcell_r_v09.controller.perf_counter',side_effect=[v for j in range(100) for v in (float(j),float(j)+.1)]):
            r=evaluate_episode(fixture(),config=cfg,mode='joint_adaptive')
        self.assertEqual(r['outcome'],'completed')
        self.assertEqual(r['compute_watchdogs'],0)
        self.assertGreater(r['measured_over_budget_events'],0)
        self.assertTrue(all(t['compute_overrun'] for t in r['trace']))
        self.assertAlmostEqual(r['charged_compute_seconds'],r['guard_checks']*cfg.planning_budget_s)

    def test_monitor_overrun_watchdog_and_actual_delay(self):
        cfg=ControllerConfig(actual_control_delay_s=.1,actual_retreat_amax=4.)
        with patch('workcell_r_v09.controller.perf_counter',side_effect=[0.,.001,.1,.2]):
            r=evaluate_episode(fixture(),config=cfg,mode='joint_adaptive')
        self.assertTrue(r['aborted']);self.assertEqual(r['outcome'],'safe_abort')
        self.assertAlmostEqual(r['applied_at']-r['abort_at'],.1)
        self.assertFalse(r['actual_actuator_in_catalog'])
        self.assertAlmostEqual(r['abort_at'],r['trace'][-1]['at']+cfg.planning_budget_s)
        self.assertGreater(r['returned_home_at'],r['applied_at'])

    def test_runtime_does_not_access_case_domain_or_gt_diagnostics(self):
        # The fixture has none of those fields. Truth is only supplied for final score.
        r=evaluate_episode(fixture(),config=ControllerConfig(enforce_compute_budget=False),mode='joint_wait_slow')
        self.assertIn(r['outcome'],('completed','safe_abort','deferred','failed'))

    def test_slow_option_and_home_retry_are_reachable(self):
        cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False,record_state=True)
        slow_ep=generate_episode(910100103,'joint_shift',with_labels=False)
        slow=evaluate_episode(slow_ep,config=cfg,mode='joint_wait_slow',start_override=slow_ep.query_starts[0]+.02)
        self.assertTrue(any(t['stage']=='start' and t.get('candidate_speed',.8)<.8 for t in slow['trace']))
        self.assertGreater(slow['home_wait_s'],0.)
        retry_ep=generate_episode(910100001,'nominal',with_labels=False)
        retry=evaluate_episode(retry_ep,config=cfg,mode='joint_wait_retry',start_override=retry_ep.query_starts[0]+.02)
        self.assertGreater(retry['retries'],0)
        for result in (slow,retry):
            for tr in result['trace']:
                self.assertFalse(any('utility-forecast' in name for name in tr['used_capture_ids']))
                for packet in tr['state_packets']:
                    self.assertLessEqual(packet['available_at'],tr['at']+1e-12)
                for candidate in tr.get('candidate_diagnostics',[]):
                    for probe in candidate['forecast_probes']:
                        self.assertGreater(probe['retained_error_radius'],0.)
                        self.assertAlmostEqual(probe['retained_observation_age'],tr['at']-tr['captured_at'])

    def test_no_future_observation_in_trace(self):
        ep=generate_episode(900000061,with_labels=False)
        r=evaluate_episode(ep,config=ControllerConfig(record_state=True,enforce_compute_budget=False),mode='joint_wait_retry')
        for tr in r['trace']:
            for p in tr['state_packets']:
                self.assertLessEqual(p['available_at'],tr['at']+1e-10)
                self.assertLessEqual(p['captured_at'],tr['at']+1e-10)


if __name__=='__main__':unittest.main()
