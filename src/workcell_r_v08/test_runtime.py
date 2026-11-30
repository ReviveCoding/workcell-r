"""Behavioral and independent numerical checks for the v0.8 physical runtime."""
from __future__ import annotations
import dataclasses
import unittest
import numpy as np

try:
    from .physics import PiecewiseTrajectory,nominal_robot,retreat_robot,continuous_clearance,motion_duration
    from .runtime import Observation,RuntimeConfig,PolicySpec,evaluate_policy,guard_bound,latest_observation,obstacle_distance_lower
except ImportError:
    from physics import PiecewiseTrajectory,nominal_robot,retreat_robot,continuous_clearance,motion_duration
    from runtime import Observation,RuntimeConfig,PolicySpec,evaluate_policy,guard_bound,latest_observation,obstacle_distance_lower


def linear_obstacle(start_point, velocity, start=-2., end=5.):
    # start_point denotes position at t=0.
    p=np.asarray(start_point,float)+np.asarray(velocity,float)*start
    return PiecewiseTrajectory.from_accelerations([start,end],p,velocity,[[0,0,0]])


class PhysicsChecks(unittest.TestCase):
    def test_between_endpoints_collision(self):
        obstacle=linear_obstacle([-1,0,0],[2,0,0],0.,1.)
        robot=PiecewiseTrajectory.stationary(0.,1.,[0,0,0])
        result=continuous_clearance(robot,obstacle,radius=.4)
        self.assertTrue(result['failed'])
        self.assertAlmostEqual(result['minimum_margin'],-.4,places=12)
        self.assertAlmostEqual(result['first_violation'],.3,places=12)
        self.assertGreater(np.linalg.norm(obstacle.positions[0]),.4)
        self.assertGreater(np.linalg.norm(obstacle.positions[-1]),.4)

    def test_quadratic_interior_extremum(self):
        # x=(t-1)^2: both endpoints outside, exactly through the origin at t=1.
        obstacle=PiecewiseTrajectory.from_accelerations([0.,2.],[1,0,0],[-2,0,0],[[2,0,0]])
        robot=PiecewiseTrajectory.stationary(0.,2.,[0,0,0])
        result=continuous_clearance(robot,obstacle,radius=.25)
        # Repeated polynomial roots are ill-conditioned; check geometric error.
        self.assertAlmostEqual(result['minimum_margin'],-.25,places=9)
        self.assertAlmostEqual(result['first_violation'],.5,places=11)

    def test_boundary_contact_is_not_failure(self):
        obstacle=linear_obstacle([-.5,.4,0],[1,0,0],0.,1.)
        robot=PiecewiseTrajectory.stationary(0.,1.,[0,0,0])
        result=continuous_clearance(robot,obstacle,radius=.4)
        self.assertFalse(result['failed'])
        self.assertIsNone(result['first_violation'])

    def test_nominal_finite_dynamics_and_terminal(self):
        tr=nominal_robot(.2,.8)
        p,v,a=tr.state(np.linspace(0,5,1001))
        self.assertLessEqual(np.max(np.abs(a)),8+1e-12)
        self.assertLessEqual(np.max(np.linalg.norm(v,axis=1)),1.6+1e-12)
        np.testing.assert_allclose(p[-1],[0,0,.9],atol=1e-12)
        np.testing.assert_allclose(v[-1],0,atol=1e-12)
        self.assertLess(np.min(p[:,2]),1e-8)

    def test_retreat_keeps_delayed_prefix_and_brakes(self):
        nominal=nominal_robot(.1,.8)
        applied=.3
        retreat,home_at=retreat_robot(nominal,applied)
        np.testing.assert_allclose(retreat.position(np.linspace(0,applied,51)),nominal.position(np.linspace(0,applied,51)),atol=1e-12)
        p0,v0,_=nominal.state(applied)
        self.assertLess(v0[2],0)
        later=applied+.01
        self.assertLess(retreat.position(later)[2],p0[2])
        self.assertGreater(retreat.state(later)[1][2],v0[2])
        np.testing.assert_allclose(retreat.state(home_at)[0],[0,0,.9],atol=1e-12)
        np.testing.assert_allclose(retreat.state(home_at)[1],0,atol=1e-12)

    def test_terminal_retreat_and_invalid_limits(self):
        nominal=nominal_robot(.1,.5)
        returned,when=retreat_robot(nominal,5.)
        self.assertIs(returned,nominal)
        self.assertEqual(when,5.)
        with self.assertRaises(ValueError):RuntimeConfig(control_delay_s=-.1)
        with self.assertRaises(ValueError):RuntimeConfig(guard_step_s=0.)
        with self.assertRaises(ValueError):RuntimeConfig(required_margin=float('nan'))
        with self.assertRaises(ValueError):PolicySpec('bad',interval_s=-1.)

    def test_degraded_brake_can_overshoot_home_without_teleport(self):
        nominal=nominal_robot(.1,.3,horizon=8.)
        ascent_start=.1+motion_duration()+.3
        applied=ascent_start+.55
        returned,home_at=retreat_robot(nominal,applied,amax=1.)
        self.assertGreater(np.max(returned.positions[:,2]),.9)
        np.testing.assert_allclose(returned.position(applied),nominal.position(applied),atol=1e-12)
        np.testing.assert_allclose(returned.position(home_at),[0,0,.9],atol=1e-12)

    def test_random_continuous_minimum_against_dense_reference(self):
        rng=np.random.default_rng(8091)
        for _ in range(30):
            aa=rng.normal(size=(4,3));ab=rng.normal(size=(4,3))
            k=np.linspace(0,1,5)
            a=PiecewiseTrajectory.from_accelerations(k,rng.normal(size=3),rng.normal(size=3),aa)
            b=PiecewiseTrajectory.from_accelerations(k,rng.normal(size=3),rng.normal(size=3),ab)
            exact=continuous_clearance(a,b)['minimum_margin']
            ts=np.linspace(0,1,20001)
            dense=float(np.min(np.linalg.norm(a.position(ts)-b.position(ts),axis=1))-.4)
            self.assertLessEqual(exact,dense+1e-10)
            self.assertLess(dense-exact,1e-5)


class RuntimeChecks(unittest.TestCase):
    def setUp(self):
        self.cfg=RuntimeConfig()

    def test_observation_arrival_and_immutability(self):
        early=Observation('old',0.,.1,[2,0,0])
        late=Observation('new',.2,.5,[.2,0,0])
        self.assertIsNone(latest_observation([early,late],.05))
        self.assertEqual(latest_observation([early,late],.3).capture_id,'old')
        self.assertEqual(latest_observation([early,late],.5).capture_id,'new')
        with self.assertRaises(ValueError):late.position[0]=5

    def test_cylinder_slab_bound_contains_feasible_occupancy(self):
        rng=np.random.default_rng(80827)
        checked=0
        for _ in range(50):
            center=np.r_[rng.normal(size=2),rng.uniform(-.08,.08)]
            obs=Observation('x',0.,0.,center,rng.uniform(.02,.2))
            now=rng.uniform(0,.5)
            radius=obs.error_radius+self.cfg.obstacle_speed_bound*now
            points=center+rng.uniform(-1,1,(1000,3))*radius
            points=points[(np.linalg.norm(points-center,axis=1)<=radius)&(np.abs(points[:,2])<=self.cfg.obstacle_z_bound)]
            self.assertGreater(len(points),0)
            robot=rng.normal(size=3)
            lower=float(obstacle_distance_lower(robot,obs,now,self.cfg))
            old=max(np.linalg.norm(robot-center)-radius,max(0.,abs(robot[2])-self.cfg.obstacle_z_bound))
            self.assertGreaterEqual(lower+1e-12,old)
            self.assertLessEqual(lower,float(np.linalg.norm(points-robot,axis=1).min())+1e-12)
            checked+=len(points)
        self.assertGreater(checked,1000)

    def test_cylinder_slab_bound_uses_both_separations(self):
        obs=Observation('x',0.,0.,[1,0,0],.8)
        robot=np.array([0.,0.,.6])
        improved=float(obstacle_distance_lower(robot,obs,0.,self.cfg))
        old=max(np.linalg.norm(robot-obs.position)-.8,.6-self.cfg.obstacle_z_bound)
        self.assertGreater(improved,old+.03)

    def test_invalid_new_capture_does_not_revive_old_view(self):
        old=Observation('old',0.,0.,[3,0,0])
        invalid=Observation('bad',.1,.15,[3,0,0],valid=False)
        self.assertFalse(latest_observation([old,invalid],.2).valid)

    def test_guard_uses_age_not_arrival_as_capture_time(self):
        tr=nominal_robot(.3,.5)
        old=Observation('a',-1.,.29,[1.7,0,0],.02)
        new=Observation('b',.29,.29,[1.7,0,0],.02)
        old_result=guard_bound(tr,.3,.1,old,self.cfg)
        new_result=guard_bound(tr,.3,.1,new,self.cfg)
        self.assertLess(old_result['lower_margin'],new_result['lower_margin'])

    def test_future_observation_cannot_change_early_decisions(self):
        obstacle=linear_obstacle([2,0,0],[0,0,0])
        old=Observation('old',0.,0.,[2,0,0])
        future1=Observation('future',4.,4.,[0,0,0])
        future2=Observation('future',4.,4.,[100,0,0])
        policy=PolicySpec('guard',True,True)
        one=evaluate_policy(obstacle,[old,future1],.1,.3,policy)
        two=evaluate_policy(obstacle,[old,future2],.1,.3,policy)
        self.assertEqual(one['trace'],two['trace'])
        self.assertEqual(one['outcome'],two['outcome'])

    def test_deferred_robot_remains_home(self):
        obstacle=linear_obstacle([0,0,0],[0,0,0])
        result=evaluate_policy(obstacle,[],.1,.5,PolicySpec('defer'),allow_start=False)
        self.assertEqual(result['outcome'],'deferred')
        self.assertFalse(result['started'])
        self.assertGreater(result['minimum_margin'],0)

    def test_warning_only_does_not_erase_collision(self):
        obstacle=linear_obstacle([.1,0,0],[0,0,0])
        observation=Observation('near',0.,0.,[.1,0,0],.01)
        base=evaluate_policy(obstacle,[observation],.1,.5,PolicySpec('base'))
        warning=evaluate_policy(obstacle,[observation],.1,.5,PolicySpec('warning',False,True,True))
        self.assertEqual(base['outcome'],'failed')
        self.assertEqual(warning['outcome'],'failed')
        self.assertIsNotNone(warning['first_warning'])
        self.assertAlmostEqual(base['minimum_margin'],warning['minimum_margin'],places=12)

    def test_physical_abort_returns_home_and_is_not_completion(self):
        obstacle=linear_obstacle([.1,0,0],[0,0,0])
        observation=Observation('near',0.,0.,[.1,0,0],.01)
        result=evaluate_policy(obstacle,[observation],.1,.5,PolicySpec('monitor',False,True))
        self.assertTrue(result['aborted'])
        self.assertEqual(result['outcome'],'safe_abort')
        self.assertGreater(result['returned_home_at'],result['applied_at'])
        self.assertGreaterEqual(result['applied_at'],result['abort_at']+.04-1e-12)
        np.testing.assert_allclose(result['robot_trajectory'].position(5),[0,0,.9],atol=1e-12)

    def test_late_abort_collision_is_still_failure(self):
        obstacle=linear_obstacle([.1,0,0],[0,0,0])
        observation=Observation('near',0.,0.,[.1,0,0],.01)
        delayed=dataclasses.replace(self.cfg,control_delay_s=.6)
        result=evaluate_policy(obstacle,[observation],.1,.5,PolicySpec('late',False,True),delayed)
        self.assertTrue(result['aborted'])
        self.assertEqual(result['outcome'],'failed')
        self.assertLess(result['first_violation'],result['applied_at'])

    def test_actual_delay_mismatch_is_not_visible_to_guard(self):
        obstacle=linear_obstacle([.1,0,0],[0,0,0])
        observation=Observation('near',0.,0.,[.1,0,0],.01)
        policy=PolicySpec('mismatch',False,True)
        normal=evaluate_policy(obstacle,[observation],.1,.5,policy,self.cfg)
        degraded=dataclasses.replace(self.cfg,actual_control_delay_s=.6,actual_retreat_amax=4.)
        altered=evaluate_policy(obstacle,[observation],.1,.5,policy,degraded)
        self.assertEqual(normal['trace'],altered['trace'])
        self.assertEqual(normal['outcome'],'safe_abort')
        self.assertEqual(altered['outcome'],'failed')
        self.assertAlmostEqual(altered['applied_at']-altered['abort_at'],.6)
        self.assertEqual(altered['actual_retreat_amax'],4.)

    def test_slow_nominal_command_is_longer_and_respects_capability(self):
        obstacle=linear_obstacle([3.,0,0],[0,0,0])
        observations=[Observation(str(j),j*.05,j*.05+.06,[3.,0,0],.08) for j in range(-40,100)]
        fast=evaluate_policy(obstacle,observations,.15,.5,PolicySpec('fast'))
        slow=evaluate_policy(obstacle,observations,.15,.5,PolicySpec('slow'),dataclasses.replace(self.cfg,nominal_vmax=.8))
        self.assertEqual(slow['outcome'],'completed')
        self.assertGreater(slow['task_end'],fast['task_end'])
        self.assertAlmostEqual(slow['task_end']-fast['task_end'],.925,places=12)
        self.assertLessEqual(np.max(np.linalg.norm(slow['robot_trajectory'].velocities,axis=1)),.8+1e-12)
        self.assertEqual(slow['planned_speed'],.8)
        self.assertEqual(slow['backup_speed'],1.6)
        with self.assertRaises(ValueError):RuntimeConfig(nominal_vmax=2.)

    def test_slow_approach_retains_faster_physical_backup(self):
        obstacle=linear_obstacle([3.,0,0],[0,0,0])
        observations=[Observation(str(j),j*.05,j*.05+.06,[3.,0,0],.08,valid=j*.05<1.35) for j in range(-40,100)]
        result=evaluate_policy(obstacle,observations,.15,.5,PolicySpec('slow',True,True),dataclasses.replace(self.cfg,nominal_vmax=.8))
        self.assertEqual(result['outcome'],'safe_abort')
        self.assertGreater(np.max(np.linalg.norm(result['robot_trajectory'].velocities,axis=1)),1.59)
        self.assertGreaterEqual(result['abort_at'],1.35)

    def test_slow_approach_feasibility_improves_without_relaxing_bounds(self):
        # 1.8 m remains insufficient under this declared worst-case speed. The
        # 2.2 m fixture demonstrates a viable command change, not a weaker bound.
        obstacle=linear_obstacle([2.2,0,0],[0,0,0])
        observations=[Observation(str(j),j*.05,j*.05+.06,[2.2,0,0],.08) for j in range(-40,100)]
        policy=PolicySpec('fixed',True,True)
        fast=evaluate_policy(obstacle,observations,.15,.5,policy,self.cfg)
        slow=evaluate_policy(obstacle,observations,.15,.5,policy,dataclasses.replace(self.cfg,nominal_vmax=.8))
        self.assertEqual(fast['outcome'],'safe_abort')
        self.assertEqual(slow['outcome'],'completed')
        self.assertFalse(slow['failed'])

    def test_longer_guard_period_cannot_improve_identical_prefix_bound(self):
        # This scenario is approaching the work position; a later fallback loses
        # margin. This is a concrete case, not an asserted universal monotonicity.
        tr=nominal_robot(.1,.5)
        obs=Observation('x',0.,0.,[1.5,0,0],.02)
        short=guard_bound(tr,.3,.025,obs,self.cfg)
        long=guard_bound(tr,.3,.25,obs,self.cfg)
        self.assertLess(long['lower_margin'],short['lower_margin'])

    def test_outcome_partition_and_trace_causality(self):
        for x in [.1,1.,3.]:
            obstacle=linear_obstacle([x,0,0],[0,0,0])
            obs=[Observation(str(j),j*.05,j*.05+.06,[x,0,0],.02) for j in range(81)]
            result=evaluate_policy(obstacle,obs,.1,.5,PolicySpec('safe',True,True))
            self.assertIn(result['outcome'],['completed','safe_abort','failed','deferred'])
            for event in result['trace']:
                if event['available_at'] is not None:
                    self.assertLessEqual(event['available_at'],event['at']+1e-12)
                    self.assertLessEqual(event['captured_at'],event['available_at'])


if __name__=='__main__':unittest.main()
