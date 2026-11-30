"""Duration for which each witnessed retreat can occupy the unprotected vertical zone."""
import argparse,json,sys
from pathlib import Path
from actuator_study_protocol import ROOT
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory,retreat_robot
from workcell_r_v12.global_viability import CFG,HOME,ENVELOPE,build_plan
from workcell_r_v12.priority_control import STEP
SAFE_HEIGHT=ENVELOPE.obstacle_z+CFG.radius+CFG.required_margin

def last_exposed(plan,t,end):
    times=[t,end,*plan.knots[(plan.knots>t)&(plan.knots<end)]]
    times=np.unique(times);extra=[]
    for a,b in zip(times,times[1:]):
        p,v,acc=plan.state(a)
        coef=np.trim_zeros([.5*acc[2],v[2],p[2]-SAFE_HEIGHT],'f')
        if len(coef)>=2:
            for root in np.roots(coef):
                if abs(np.imag(root))<1e-9 and 0.<np.real(root)<b-a:extra.append(a+float(np.real(root)))
    times=np.unique([*times,*extra])
    if len(times)<2:return 0.
    mask=plan.position((times[:-1]+times[1:])/2)[:,2]<SAFE_HEIGHT-1e-12
    return max(0.,float(times[1:][mask].max()-t)) if np.any(mask) else 0.

def main(witnesses,pilot,out):
    import gzip
    rows=[]
    for r in json.loads(witnesses.read_text()):
        if not (w:=r['backup_witness']):continue
        e=generate_episode(int(r['parent']),r['domain'],with_labels=False)
        with gzip.open(pilot/(r['parent']+'.json.gz'),'rt') as f:raw=json.load(f)
        first=next(t['release'] for t in raw['rows'][2]['trace'] if t['permitted'])
        stage,_=build_plan(PiecewiseTrajectory.stationary(0.,5.,[0.,0.,HOME]),first,'stage',e.dwell)
        plan,end=build_plan(stage,w['release'],'commit',e.dwell,w['profile'])
        gaps=[];k=0;launch=w['release']-CFG.planning_budget_s
        while (t:=launch+k*STEP)<end-1e-9:
            k+=1
            for delay,acc in ENVELOPE.actuator_models:
                applied=min(CFG.horizon,t+STEP+CFG.planning_budget_s+delay)
                backup,home=retreat_robot(plan,applied,5.,HOME,acc,CFG.backup_speed)
                gaps.append(last_exposed(backup,t,home))
        rows.append(dict(parent=r['parent'],maximum=max(gaps),branches=len(gaps)))
    maxima=[r['maximum'] for r in rows]
    payload=dict(protected_height_m=SAFE_HEIGHT,witnessed_parents=len(rows),parent_worst_s=
        dict(zip(('minimum','p50','p95','maximum'),np.percentile(maxima,[0,50,95,100]).tolist())),rows=rows)
    out.write_text(json.dumps(payload,indent=2));print(json.dumps(payload['parent_worst_s']))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('witnesses','pilot','out'):p.add_argument(key,type=Path)
    a=p.parse_args();main(a.witnesses,a.pilot,a.out)
