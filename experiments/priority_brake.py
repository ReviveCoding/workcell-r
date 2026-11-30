"""Evaluate changes in available deceleration after the retreat was already applied."""
import argparse,json,os,sys
from pathlib import Path
for v in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[v]='1'
from actuator_study_protocol import ROOT,seed_for
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import continuous_clearance,nominal_robot,retreat_robot
from workcell_r_v12.controller import guard_candidate,continuous_bound
from workcell_r_v12.global_viability import CFG, ENVELOPE, HOME
from workcell_r_v12.priority_control import Transport
from dataclasses import replace

def main(out):
    rows=[]
    for i in range(36):
        d=('nominal','joint_shift','out_of_bounds')[i%3]
        e=generate_episode(seed_for(1611,i%3,i//3),d,with_labels=False)
        p=nominal_robot(.28,e.dwell,5.,HOME,CFG.nominal_amax,.8)
        for t in (.3,.55,.85):
            state=Transport(e.observations_for_action(0)).at(t,lambda s:s)
            if not state.valid:
                rows.append(dict(parent=i,domain=d,at=t,valid=False));continue
            cmd=t+.14
            fast=guard_candidate(p,t,state,replace(CFG,actuator_models=((.04,8.),)))['allowed']
            static=guard_candidate(p,t,state,CFG)['allowed']
            models=[]
            for delay in (.04,.10):
                applied=cmd+delay
                fast_path,fast_home=retreat_robot(p,applied,5.,HOME,8.,CFG.backup_speed)
                weak_path,weak_home=retreat_robot(p,applied,5.,HOME,4.,CFG.backup_speed)
                for label,frac in (('early_down',.15),('late_down',.70),('early_up',.45),('late_up',.85)):
                    down=max(0.,-float(p.state(applied)[1][2]))/8.
                    change=applied+down*frac if label.endswith('down') else applied+down+(fast_home-applied-down)*frac
                    hybrid,home=retreat_robot(fast_path,change,5.,HOME,4.,CFG.backup_speed)
                    new_p,new_v,_=hybrid.state(change);prior_p,prior_v,_=fast_path.state(change)
                    if not (np.allclose(new_p,prior_p) and np.allclose(new_v,prior_v) and np.allclose(hybrid.state(5.)[0],[0,0,HOME])
                            and np.allclose(hybrid.state(5.)[1],0)):raise AssertionError('Broken physical splice or home')
                    margin=continuous_bound(hybrid,t,home,state,CFG)['lower_margin']
                    truth=continuous_clearance(hybrid,e.obstacle,radius=CFG.radius)
                    models.append(dict(delay=delay,change=label,switch_at=change,after_application=bool(change>applied+1e-8),
                        home=home,margin=margin,scored=truth['minimum_margin'],failed=truth['failed'],
                        fast_home=fast_home,weak_home=weak_home))
            switch=static and all(m['margin']>=CFG.required_margin for m in models)
            rows.append(dict(parent=i,domain=d,at=t,valid=True,fast=fast,static=static,switch=switch,models=models))
    valid=[r for r in rows if r['valid']]
    groups={}
    for d in ('all','nominal','joint_shift','out_of_bounds'):
        sub=[r for r in valid if d=='all' or r['domain']==d]
        models=[m for r in sub for m in r['models']]
        groups[d]=dict(windows=len(sub),switch_branches=len(models),interior_switches=sum(m['after_application'] for m in models),
            allowed={key:sum(r[key] for r in sub) for key in ('fast','static','switch')},
            realized_failures_among_permitted={key:sum(m['failed'] for r in sub if r[key] for m in r['models']) for key in ('fast','static','switch')},
            guard_losses_static_to_switch=sum(r['static'] and not r['switch'] for r in sub),
            longest_return_delay_vs_fast_ms=max((m['home']-m['fast_home'])*1000 for m in models),
            minimum_scored_margin_all_branches=min(m['scored'] for m in models))
    out.mkdir(parents=True,exist_ok=False)
    (out/'records.json').write_text(json.dumps(rows,allow_nan=False))
    (out/'summary.json').write_text(json.dumps(dict(parents=36,attempts=len(rows),invalid=len(rows)-len(valid),groups=groups,
        device_session_measurements=0,evidence='fixed synthetic switching points only'),indent=2))
    print(json.dumps(groups['all']),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);main(p.parse_args().out)
