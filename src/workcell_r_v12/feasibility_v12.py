from __future__ import annotations
from dataclasses import replace
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import numpy as np, pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig, evaluate_episode

CATALOG=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
SENSOR_INFLATION=float(np.sqrt(3.)*(.025+.01))
PROFILES=tuple((d,u) for d in (.6,.8) for u in (.6,.8,1.0,1.2,1.6) if (d,u) not in ((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2, require_motion_consistency=True,
          enable_monitor_utility=True, enable_departure_windows=True,
          retain_departure_plan=True, conditional_retry=True,
          geometry_tightening=True, early_reject_catalog=True,
          obstacle_speed_bound=4., obstacle_acceleration_bound=16.,
          actuator_models=CATALOG, candidate_speeds=(.8,.6),
          phase_speed_profiles=PROFILES, max_schedule_candidates=12,
          task_deadline=5., horizon=5., planning_budget_s=.02,
          enforce_compute_budget=False)

def obs_global(e, query=0):
    return tuple(replace(o,error_radius=o.error_radius+SENSOR_INFLATION) for o in e.observations_for_action(query))

def config(domain, expanded=True):
    kw=dict(BASE)
    if not expanded: kw['phase_speed_profiles']=((.8,1.0),(.6,1.0))
    if domain=='out_of_bounds': kw.update(actual_control_delay_s=.10, actual_retreat_amax=4.)
    return ControllerConfig(**kw)

def seed(domain_i, idx):
    s=np.random.SeedSequence([20261127,1202,domain_i,idx]).generate_state(2,dtype=np.uint32)
    return (int(s[0])<<31)^int(s[1])

def one(task):
    di,domain,i=task; e=generate_episode(seed(di,i),domain,with_labels=False); out=[]
    for arm,expanded in [('F0_global_reference',False),('FEXP_expanded_library',True)]:
        cfg=config(domain,expanded)
        r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+.02,observations_override=obs_global(e,0))
        out.append(dict(parent=e.seed,domain=domain,case=e.case,policy=arm,outcome=r['outcome'],completed=(r['outcome']=='completed'),failed=(r['outcome']=='failed'),started=bool(r['started']),observations_used=r.get('observations_used',0),guard_checks=r.get('guard_checks',0),attempts=r.get('attempts',0),actual_reapproaches=r.get('actual_reapproaches',0),min_clearance=r.get('minimum_margin'),selected_speed=r.get('planned_speed'),departure_plan_revisions=r.get('departure_plan_revisions',0),departure_plan_retentions=r.get('retained_departure_decisions',0)))
    return out

def run(outdir,workers=8):
    tasks=[(di,d,i) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(200)]
    rows=[];done=0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futures=[ex.submit(one,t) for t in tasks]
        for f in as_completed(futures):
            rows.extend(f.result());done+=1
            if done%50==0: print(json.dumps({'done':done,'total':len(tasks)}),flush=True)
    df=pd.DataFrame(rows).sort_values(['domain','parent','policy']); out=Path(outdir); out.mkdir(parents=True,exist_ok=True)
    df.to_csv(out/'feasibility_rows.csv',index=False)
    summary=(df.groupby(['domain','policy']).agg(parents=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),deferred=('outcome',lambda x:(x=='deferred').sum()),mean_observations=('observations_used','mean'),mean_guards=('guard_checks','mean')).reset_index())
    summary.to_csv(out/'feasibility_summary.csv',index=False)
    supported=df[df.domain.isin(['nominal','joint_shift'])]
    sup=(supported.groupby('policy').agg(parents=('parent','count'),completed=('completed','sum'),failed=('failed','sum'),started=('started','sum')).reset_index())
    sup['completion_rate']=sup.completed/sup.parents
    sup.to_csv(out/'supported_summary.csv',index=False)
    allsum=df.groupby('policy').agg(parents=('parent','count'),completed=('completed','sum'),failed=('failed','sum')).reset_index(); allsum['completion_rate']=allsum.completed/allsum.parents
    passdict={r.policy:{'all_600':int(allsum[allsum.policy==r.policy].completed.iloc[0]),'known_400':int(r.completed),'pass_all':int(allsum[allsum.policy==r.policy].completed.iloc[0])>=30,'pass_known':int(r.completed)>=20} for r in sup.itertuples()}
    receipt={'global_envelope':{'vmax':4.,'amax':16.,'actuators':CATALOG,'sensor_inflation':SENSOR_INFLATION},'profiles':PROFILES,'supported':sup.to_dict('records'),'all':allsum.to_dict('records'),'pass_threshold':{'all_600_completed_min':30,'known_400_completed_min':20},'pass':passdict,'counts':summary.to_dict('records')}
    (out/'feasibility_receipt.json').write_text(json.dumps(receipt,indent=2))
    print(summary.to_string(index=False)); print('\nSUPPORTED\n',sup.to_string(index=False)); print('\nALL\n',allsum.to_string(index=False)); print('\nPASS\n',json.dumps(passdict,indent=2))

if __name__=='__main__': run('/workspace/scratch/5e23af386ff1/workcell_r_v12/results/g2_feasibility')
