from __future__ import annotations
import unittest
from dataclasses import replace
import numpy as np

from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import motion_duration,retreat_robot
from workcell_r_v08.runtime import Observation
from workcell_r_v10.controller import ControllerConfig as OldConfig, evaluate_episode as old_evaluate
from workcell_r_v10.state_bounds import build_state
from workcell_r_v11.controller import ControllerConfig, evaluate_episode
from workcell_r_v11.planning import (phase_nominal_robot,rank_schedules,
    monitor_utility,retry_improved,_backup_samples)


class PlanningTests(unittest.TestCase):
    def config(self,**changes):
        return ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False,
            max_capture_age_s=.2,require_motion_consistency=True,**changes)

    def test_flags_off_preserve_old_actions_and_trajectories(self):
        keys=('outcome','actual_start','attempts','actual_reapproaches','guard_checks',
              'task_end','abort_at','first_abort_at','minimum_margin','distinct_used_capture_ids')
        for domain in ('nominal','joint_shift','out_of_bounds'):
            for seed in (9111,9113,9115):
                e=generate_episode(seed,domain,with_labels=False)
                c=self.config()
                old=OldConfig(planning_budget_s=.02,enforce_compute_budget=False,
                              max_capture_age_s=.2,require_motion_consistency=True)
                a=old_evaluate(e,0,old,'joint_schedule_retry')
                b=evaluate_episode(e,0,c,'joint_schedule_retry')
                with self.subTest(domain=domain,seed=seed):
                    self.assertEqual({k:a[k] for k in keys},{k:b[k] for k in keys})
                    for name in ('knots','positions','velocities','accelerations'):
                        np.testing.assert_array_equal(getattr(a['robot_trajectory'],name),getattr(b['robot_trajectory'],name))
                    self.assertEqual([(x['at'],x['stage'],x['reason']) for x in a['trace']],
                                     [(x['at'],x['stage'],x['reason']) for x in b['trace']])

    def test_unarrived_packets_do_not_change_plan(self):
        e=generate_episode(9207,with_labels=False);now=.5
        bank=e.observations_for_action(0)
        modified=tuple(replace(o,position=o.position+[100.,-50.,5.]) if o.available_at>now else o for o in bank)
        a=build_state(bank,now);b=build_state(modified,now)
        cfg=self.config(enable_monitor_utility=True,enable_departure_windows=True,
                        retain_departure_plan=True,conditional_retry=True,
                        phase_speed_profiles=((.8,1.2),(.6,1.2)))
        first=rank_schedules(a,now,e.dwell,cfg.candidate_speeds,cfg)
        second=rank_schedules(b,now,e.dwell,cfg.candidate_speeds,cfg)
        fields=('release_at','end_at','speed','return_speed','utility_cost','predicted_monitor_margin')
        self.assertEqual([{k:x[k] for k in fields} for x in first],
                         [{k:x[k] for k in fields} for x in second])

    def test_phase_profile_preserves_full_task_and_acceleration(self):
        start=.2;dwell=.7;down=.6;up=1.2
        plan=phase_nominal_robot(start,dwell,5.,.9,8.,down,up)
        arrival=start+motion_duration(.9,8.,down)
        end=arrival+dwell+motion_duration(.9,8.,up)
        np.testing.assert_allclose(plan.position(np.linspace(arrival,arrival+dwell,31)),0.,atol=1e-12)
        p,v,_=plan.state(end)
        np.testing.assert_allclose(p,[0,0,.9],atol=1e-12)
        np.testing.assert_allclose(v,0.,atol=1e-12)
        self.assertLessEqual(abs(plan.accelerations).max(),8.)
        self.assertLessEqual(abs(plan.state(np.linspace(start,arrival,100))[1][:,2]).max(),down+1e-12)
        self.assertLessEqual(abs(plan.state(np.linspace(arrival+dwell,end,100))[1][:,2]).max(),up+1e-12)

    def test_retained_target_is_absolute(self):
        obs=[Observation('a',-.05,0.,np.array([1.8,0.,0.]),.03),
             Observation('b',.15,.20,np.array([1.8,0.,0.]),.03)]
        cfg=self.config(retain_departure_plan=True,plan_switch_improvement=100.)
        pending={'release_at':.8,'profile':(.8,.8)}
        for now in (.2,.32,.44,.56,.68):
            state=build_state(obs,now)
            ranked=rank_schedules(state,now,.3,cfg.candidate_speeds,cfg,pending)
            self.assertEqual(ranked[0]['release_at'],.8)
            self.assertAlmostEqual(ranked[0]['wait_s'],.8-now-cfg.planning_budget_s)
            self.assertTrue(ranked[0]['retained_target'])

    def test_conditional_retry_requires_changed_opportunity_and_new_evidence(self):
        cfg=self.config(conditional_retry=True)
        obs=Observation('a',.2,.25,np.array([2.,0.,0.]),.03)
        state=build_state([obs],.3)
        ref={'captured_at':.2,'score':.1}
        better={'predicted_distance_margin':.3,'predicted_monitor_margin':.2}
        self.assertFalse(retry_improved(better,state,ref,cfg))
        new=build_state([replace(obs,capture_id='b',captured_at=.4,available_at=.45)],.5)
        equal={'predicted_distance_margin':.3,'predicted_monitor_margin':.1}
        self.assertFalse(retry_improved(equal,new,ref,cfg))
        self.assertTrue(retry_improved(better,new,ref,cfg))

    def test_invalid_actual_evidence_still_prevents_start(self):
        e=generate_episode(9189,with_labels=False)
        bank=tuple(replace(o,valid=False) for o in e.observations_for_action(0))
        result=evaluate_episode(e,0,self.config(enable_monitor_utility=True,
            enable_departure_windows=True,retain_departure_plan=True),
            'joint_schedule_retry',observations_override=bank)
        self.assertFalse(result['started'])
        self.assertEqual(result['outcome'],'deferred')

    def test_monitor_predictions_do_not_mutate_evidence(self):
        e=generate_episode(9237,with_labels=False);state=build_state(e.observations_for_action(0),.5)
        before=[(p.observation.captured_at,p.observation.available_at,p.observation.position.copy()) for p in state.packets]
        cfg=self.config(enable_monitor_utility=True)
        plan=phase_nominal_robot(.52,e.dwell,5.,.9,8.,.8,1.2)
        value,details=monitor_utility(plan,state,.52,e.dwell,.8,cfg)
        self.assertTrue(np.isfinite(value));self.assertEqual(len(details),4)
        for p,old in zip(state.packets,before):
            self.assertEqual((p.observation.captured_at,p.observation.available_at),old[:2])
            np.testing.assert_array_equal(p.observation.position,old[2])

    def test_vectorized_backup_samples_match_actual_kinematics(self):
        cfg=self.config(actuator_models=((.04,8.),(.1,8.),(.04,4.),(.1,4.)))
        checked=0
        for down,up in ((.8,.8),(.6,1.2),(.8,1.2)):
            plan=phase_nominal_robot(.2,.4,5.,.9,8.,down,up)
            for probes in ([.2,.5,1.2,2.2],[.7,1.6,1.9,2.7]):
                times,heights,at,invalid=_backup_samples(plan,probes,cfg)
                for i in range(len(at)):
                    if invalid[i]:continue
                    delay,acc=cfg.actuator_models[i%len(cfg.actuator_models)]
                    actual,_=retreat_robot(plan,min(5.,at[i]+2*cfg.planning_budget_s+
                        cfg.interval_s+delay),horizon=5.,amax=acc,vmax=cfg.backup_speed)
                    np.testing.assert_allclose(actual.position(times[i])[:,2],heights[i],atol=2e-12,rtol=0)
                    checked+=len(times[i])
        self.assertGreater(checked,1000)

    def test_early_catalog_rejection_preserves_actions_and_complete_approvals(self):
        partial=0;approvals=0
        changes=dict(enable_monitor_utility=True,enable_departure_windows=True,
                     retain_departure_plan=True,conditional_retry=True,
                     phase_speed_profiles=((.8,1.2),(.6,1.2)),
                     actuator_models=((.04,8.),(.1,8.),(.04,4.),(.1,4.)))
        for domain in ('nominal','joint_shift','out_of_bounds'):
            for seed in (9111,9113,9189):
                e=generate_episode(seed,domain,with_labels=False)
                c=self.config(**changes)
                if domain=='out_of_bounds':c=replace(c,actual_control_delay_s=.1,actual_retreat_amax=4.)
                full=evaluate_episode(e,0,c,'joint_schedule_retry')
                early=evaluate_episode(e,0,replace(c,early_reject_catalog=True),'joint_schedule_retry')
                keys=('outcome','actual_start','attempts','actual_reapproaches','guard_checks',
                      'task_end','abort_at','first_abort_at','minimum_margin','distinct_used_capture_ids')
                self.assertEqual({k:full[k] for k in keys},{k:early[k] for k in keys})
                for name in ('knots','positions','velocities','accelerations'):
                    np.testing.assert_array_equal(getattr(full['robot_trajectory'],name),getattr(early['robot_trajectory'],name))
                for row in early['trace']:
                    if row['allowed']:
                        self.assertEqual(row['catalog_evaluated'],4)
                        self.assertTrue(row['exhaustive']);approvals+=1
                    elif row.get('lower_margin_scope')=='decisive_checked_model_not_catalog_minimum':
                        self.assertLess(row['lower_margin'],c.required_margin)
                        partial+=int(not row['exhaustive'])
        self.assertGreater(approvals,0);self.assertGreater(partial,0)


if __name__=='__main__':unittest.main()
