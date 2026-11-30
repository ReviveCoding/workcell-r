"""Independent polynomial geometry and causal-record checks for saved rollouts."""
from __future__ import annotations
import numpy as np
from workcell_r_v08.audit_checks import independent_clearance
from workcell_r_v08.physics import nominal_robot,retreat_robot
from workcell_r_v09.controller import _extend_linear


def audit_episode(episode,result,config,query_index=0):
    end=float(result['evaluation_end'])
    obstacle=_extend_linear(episode.obstacle,end)
    check=independent_clearance(result['robot_trajectory'],obstacle,0.,end,config.radius)
    err=abs(check['minimum_margin']-result['minimum_margin'])
    if err>1e-8 or check['failed']!=result['failed']:
        raise AssertionError('Independent continuous outcome mismatch')
    h1,h2=check['first_violation'],result['first_violation']
    if (h1 is None)!=(h2 is None) or (h1 is not None and abs(h1-h2)>1e-7):
        raise AssertionError('Independent first penetration mismatch')
    bank=episode.observations_for_action(query_index)
    used=set();bound_checks=0;bad_bounds=0;worst_excess=0.
    for tr in result['trace']:
        at=float(tr['at'])
        arrived=[o for o in bank if o.available_at<=at+1e-12]
        expected=max(arrived,key=lambda o:(o.captured_at,o.available_at,o.capture_id)) if arrived else None
        if tr['capture_id']!=(None if expected is None or not expected.valid else expected.capture_id):
            raise AssertionError('Latest arrived capture mismatch')
        for packet in tr.get('state_packets',[]):
            if packet['available_at']>at+1e-12 or packet['captured_at']>packet['available_at']:
                raise AssertionError('Unavailable state packet used')
        used.update(tr['used_capture_ids'])
        if abs(tr['released_at']-at-config.planning_budget_s)>1e-10:
            raise AssertionError('Uncharged decision reservation')
        begin=tr.get('attempt_start');finish=tr.get('attempt_end')
        if begin is None or finish is None:
            continue
        plan=nominal_robot(begin,episode.dwell,config.horizon,config.home_z,
                           config.nominal_amax,tr['candidate_speed'])
        for b in tr.get('actuator_bounds',[]):
            backup,home=retreat_robot(plan,b['applied_at'],horizon=config.horizon,
                 home_z=config.home_z,amax=b['amax'],vmax=config.backup_speed)
            if home<=at+1e-12:
                continue
            actual=independent_clearance(backup,episode.obstacle,at,home,config.radius)['minimum_margin']
            excess=float(b['lower_margin']-actual)
            worst_excess=max(worst_excess,excess)
            bad_bounds+=int(excess>1e-8);bound_checks+=1
    if used!=set(result['distinct_used_capture_ids']) or len(used)!=result['observations_used']:
        raise AssertionError('Distinct observation accounting mismatch')
    if result['outcome']=='completed':
        if not result['started'] or result['failed'] or result['task_end']>config.task_deadline+1e-10:
            raise AssertionError('Invalid deadline completion')
        p,v,_=result['robot_trajectory'].state(result['task_end'])
        if np.linalg.norm(p-[0,0,config.home_z])>1e-8 or np.linalg.norm(v)>1e-8:
            raise AssertionError('Completed task did not finish physically at home')
    if result['aborted']:
        if abs(result['applied_at']-result['abort_at']-config.actual_control_delay_s)>1e-10:
            raise AssertionError('Actual fallback delay mismatch')
        if result['returned_home_at']<result['applied_at']:
            raise AssertionError('Invalid fallback order')
    known=episode.domain in ('nominal','joint_shift')
    if known and bad_bounds:
        raise AssertionError('Declared known-domain guard exceeded independent true clearance')
    return {'passed':True,'minimum_absolute_error_m':err,
            'first_violation_absolute_error_s':0. if h1 is None else abs(h1-h2),
            'independent_continuous_segments':check['continuous_segments'],
            'guard_events':len(result['trace']),'backup_bound_checks':bound_checks,
            'backup_bound_violations':bad_bounds,'largest_bound_excess_m':worst_excess,
            'known_domain':known,'scope':'independent numerical polynomial cross-check, not formal floating-point proof'}
