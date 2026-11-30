from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import json, math
import numpy as np
import pandas as pd

from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig, evaluate_episode

CATALOG4=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
FAST=((.04,8.),)
INF=float(np.sqrt(3.)*(.025+.01))
PROFILES=tuple((d,u) for d in (.4,.6,.8) for u in (.6,.8,1.0,1.2,1.6) if d <= 1.6)

BASE=dict(max_capture_age_s=.2, require_motion_consistency=True,
    enable_monitor_utility=True, enable_departure_windows=True,
    retain_departure_plan=True, conditional_retry=True,
    geometry_tightening=True, early_reject_catalog=True,
    obstacle_speed_bound=4., obstacle_acceleration_bound=16.,
    actuator_models=CATALOG4, candidate_speeds=(.8,.6),
    phase_speed_profiles=tuple((d,u) for d in (.6,.8) for u in (.6,.8,1.0,1.2,1.6) if (d,u) not in ((.6,.6),(.8,.8))),
    max_schedule_candidates=12, task_deadline=5., horizon=5.,
    planning_budget_s=.02, interval_s=.1, backup_speed=1.6,
    enforce_compute_budget=False)

VARIANTS = {
    'global_base': {},
    'sensor_half': {'inflation':INF/2},
    'sensor_none': {'inflation':0.},
    'motion_2p5_8': {'obstacle_speed_bound':2.5,'obstacle_acceleration_bound':8.},
    'motion_4_8': {'obstacle_acceleration_bound':8.},
    'actuator_fast': {'actuator_models':FAST},
    'timing_fast': {'planning_budget_s':.005,'interval_s':.05},
    'timing_ultra': {'planning_budget_s':.003,'interval_s':.025},
    'backup_2p0': {'backup_speed':2.0},
    'qualified_motion_actuator': {'obstacle_speed_bound':2.5,'obstacle_acceleration_bound':8.,'actuator_models':FAST},
    'qualified_motion_sensor_actuator': {'obstacle_speed_bound':2.5,'obstacle_acceleration_bound':8.,'actuator_models':FAST,'inflation':INF/2},
    'qualified_all': {'obstacle_speed_bound':2.5,'obstacle_acceleration_bound':8.,'actuator_models':FAST,'inflation':INF/2,'planning_budget_s':.005,'interval_s':.05},
    'global_actuator_timing': {'actuator_models':FAST,'planning_budget_s':.005,'interval_s':.05},
    'global_sensor_actuator_timing': {'actuator_models':FAST,'inflation':INF/2,'planning_budget_s':.005,'interval_s':.05},
    'global_no_sensor_actuator_timing': {'actuator_models':FAST,'inflation':0.,'planning_budget_s':.005,'interval_s':.05},
    'global_all_timing_ultra': {'actuator_models':FAST,'inflation':INF/2,'planning_budget_s':.003,'interval_s':.025},
    'expanded_slow_descent': {'candidate_speeds':(.8,.6,.4), 'phase_speed_profiles':PROFILES, 'max_schedule_candidates':20},
}

def seed(di, i):
    s=np.random.SeedSequence([20261127,1221,di,i]).generate_state(2,dtype=np.uint32)
    return (int(s[0])<<31)^int(s[1])

def make_cfg(domain, spec):
    kw=dict(BASE)
    inflation=spec.get('inflation',INF)
    for k,v in spec.items():
        if k!='inflation': kw[k]=v
    if domain=='out_of_bounds':
        kw.update(actual_control_delay_s=.10, actual_retreat_amax=4.)
    else:
        kw.update(actual_control_delay_s=.04, actual_retreat_amax=8.)
    return ControllerConfig(**kw), inflation

def one(task):
    di,domain,i,variant=task
    e=generate_episode(seed(di,i),domain,with_labels=False)
    cfg, inflation=make_cfg(domain,VARIANTS[variant])
    obs=tuple(replace(o,error_radius=o.error_radius+inflation) for o in e.observations_for_action(0))
    r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs)
    starts=[t for t in r['trace'] if t['stage']=='start']
    mons=[t for t in r['trace'] if t['stage']=='monitor']
    return dict(parent=int(e.seed),domain=domain,case=int(e.case),variant=variant,
        outcome=r['outcome'],started=bool(r['started']),completed=r['outcome']=='completed',
        failed=r['outcome']=='failed',safe_abort=r['outcome']=='safe_abort',
        attempts=int(r['attempts']),actual_reapproaches=int(r['actual_reapproaches']),
        observations_used=int(r['observations_used']),guard_checks=int(r['guard_checks']),
        first_abort_reason=r['first_abort_reason'],first_abort_at=r['first_abort_at'],
        first_start_margin=(None if not starts else starts[0].get('lower_margin')),
        last_allowed_monitor_margin=max([t.get('lower_margin',-math.inf) for t in mons if t.get('allowed')],default=np.nan),
        first_reject_margin=next((t.get('lower_margin') for t in mons if not t.get('allowed')),np.nan),
        min_clearance=float(r['minimum_margin']),compute_s=float(r['compute_seconds_sum']),
        actual_actuator_in_catalog=bool(r['actual_actuator_in_catalog']),
        inflation=float(inflation),vmax=float(cfg.obstacle_speed_bound),amax=float(cfg.obstacle_acceleration_bound),
        planning_budget=float(cfg.planning_budget_s),interval=float(cfg.interval_s),
        actuator_catalog=str(cfg.actuator_models),backup_speed=float(cfg.backup_speed))

def run(outdir, per_domain=60, workers=8):
    out=Path(outdir);out.mkdir(parents=True,exist_ok=True)
    tasks=[(di,d,i,v) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(per_domain) for v in VARIANTS]
    rows=[]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        fs=[ex.submit(one,t) for t in tasks]
        for j,f in enumerate(as_completed(fs),1):
            rows.append(f.result())
            if j%200==0:
                pd.DataFrame(rows).to_csv(out/'partial.csv',index=False)
                print(json.dumps({'done':j,'total':len(tasks)}),flush=True)
    df=pd.DataFrame(rows).sort_values(['variant','domain','parent'])
    df.to_csv(out/'rows.csv',index=False)
    summary=(df.groupby(['variant','domain']).agg(parents=('parent','count'),started=('started','sum'),
        completed=('completed','sum'),failed=('failed','sum'),safe_abort=('safe_abort','sum'),
        mean_attempts=('attempts','mean'),mean_guards=('guard_checks','mean'),mean_compute_s=('compute_s','mean'),
        median_first_reject=('first_reject_margin','median')).reset_index())
    summary['completion_rate']=summary.completed/summary.parents
    summary.to_csv(out/'summary_by_domain.csv',index=False)
    known=df[df.domain!='out_of_bounds']
    knowns=(known.groupby('variant').agg(parents=('parent','count'),started=('started','sum'),completed=('completed','sum'),
        failed=('failed','sum'),safe_abort=('safe_abort','sum'),mean_guards=('guard_checks','mean'),
        mean_compute_s=('compute_s','mean'),median_first_reject=('first_reject_margin','median')).reset_index())
    knowns['completion_rate']=knowns.completed/knowns.parents
    knowns.to_csv(out/'known_summary.csv',index=False)
    # paired transitions versus base on identical parents
    base=df[df.variant=='global_base'][['parent','domain','completed','failed','outcome']].rename(columns={c:'base_'+c for c in ['completed','failed','outcome']})
    paired=df.merge(base,on=['parent','domain'],how='left')
    trans=(paired.groupby('variant').agg(n=('parent','count'),
        gained_completion=('completed',lambda s:0),).reset_index())
    rec=[]
    for v,g in paired.groupby('variant'):
        rec.append(dict(variant=v,n=len(g),gained_completion=int((g.completed & ~g.base_completed).sum()),
            lost_completion=int((~g.completed & g.base_completed).sum()),prevented_failure=int((~g.failed & g.base_failed).sum()),
            new_failure=int((g.failed & ~g.base_failed).sum())))
    pd.DataFrame(rec).to_csv(out/'paired_vs_base.csv',index=False)
    receipt={'per_domain':per_domain,'variants':VARIANTS,'known':knowns.to_dict('records'),'domain':summary.to_dict('records')}
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print('\nKNOWN\n',knowns.sort_values(['completed','variant'],ascending=[False,True]).to_string(index=False))
    return df,knowns

if __name__=='__main__':
    run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_extended_factorial',per_domain=60,workers=8)
