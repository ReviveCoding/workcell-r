"""Run registered global factorial and exact-current diagnostic on paired independent parents."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[key]='1'
import numpy as np
from actuator_study_protocol import ROOT, DOMAINS, seed_for
sys.path.insert(0,str(ROOT/'src'))
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v12.global_viability import CFG, HOME, ENVELOPE
from workcell_r_v12.global_viability_episode import score
from workcell_r_v12.priority_control import DIRECTIONS, PAD, Projected, Transport, coupled, run_controller

ARMS=('latched_packet','latched_joint','rolling_packet','rolling_joint','oracle_current_rolling')
VERSION='priority-g2-1601'
def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8') as f:
        json.dump(obj,f,indent=2,allow_nan=False)
        f.write('\n')

def stamp():
    files=[ROOT/'experiments/PRIORITY_G2_PROTOCOL.md',Path(__file__), ROOT/'experiments/actuator_study_protocol.py']
    for name in ('v08','v10','v12'):
        files+=sorted((ROOT/f'src/workcell_r_{name}').glob('*.py'))
    return {f.relative_to(ROOT).as_posix():hashlib.sha256(f.read_bytes().replace(b'\r\n',b'\n')).hexdigest() for f in files}

def lineup(stage):
    if stage=='formal':
        import csv
        file=ROOT/'baselines/v0.12_g2_extended/results/g2_feasibility_formal/feasibility_rows.csv'
        with file.open(newline='') as f:
            return [(r['domain'],int(r['parent'])) for r in csv.DictReader(f) if r['policy']=='F0_global_reference']
    namespace,n=(1600,1) if stage=='smoke' else (1601,12)
    return [(domain,seed_for(namespace,j,i)) for j,domain in enumerate(DOMAINS[:2]) for i in range(n)]

def exact_method(path):
    def current(base):
        p,v,_=path.state(base.now)
        return Projected(base,p[:2]@DIRECTIONS.T-PAD,v[:2]@DIRECTIONS.T-PAD)
    return current

def task_dwell(plan):
    stationary=(np.abs(plan.positions[:-1,2])<1.e-8)&(np.abs(plan.velocities[:-1,2])<1.e-8)&(np.abs(plan.accelerations[:,2])<1.e-8)
    longest=current=0.
    for is_still,dt in zip(stationary,np.diff(plan.knots)):
        current=current+float(dt) if is_still else 0.
        longest=max(longest,current)
    return longest

def support_audit(e,start):
    transport=Transport(e.observations_for_action(0))
    errors=[]
    calibrated=0
    for now in np.arange(start,4.7,.12):
        state=transport.at(now,coupled)
        if not state.valid: continue
        h=np.array([0.,.05,.14,.3,1.])
        ts=now+h
        ts=ts[ts<=min(CFG.horizon,e.obstacle.knots[-1])]
        true=e.obstacle.position(ts)
        robot=np.column_stack((np.zeros(len(ts)),np.zeros(len(ts)),np.linspace(.0,.9,len(ts))))
        vals=state.distance_lower(robot,ts)
        errors.extend((vals-np.linalg.norm(true-robot,axis=1)).tolist())
        calibrated+=1
    return dict(checked=len(errors),states=calibrated,excess=max(errors) if errors else None,
                violations=sum(x>1e-7 for x in errors))

def one(item):
    domain,seed,arms=item
    e=generate_episode(seed,domain,with_labels=False)
    start=float(e.query_starts[0])+.02
    rows=[]
    for arm in arms:
        oracle=arm==ARMS[-1]
        method=exact_method(e.obstacle) if oracle else coupled if arm.endswith('joint') else lambda state:state
        r,plan=run_controller(e.observations_for_action(0),start,float(e.dwell),method,
                              'latched' if arm.startswith('latched') else 'rolling')
        r.update(parent=str(seed),domain=domain,arm=arm,dwell=float(e.dwell),oracle=oracle,
                 full_dwell=task_dwell(plan),home=float(plan.position(CFG.horizon)[2]))
        score(r,plan,e.obstacle,(.10,4.) if domain=='out_of_bounds' else (.04,8.))
        if r['outcome']=='completed' and (r['full_dwell']+1e-8<r['dwell'] or r['task_finished_at']>5.):
            raise AssertionError('Incomplete dwell/late terminal')
        rows.append(r)
    return dict(domain=domain,parent=str(seed),support=support_audit(e,start),rows=rows)

def aggregate(rows):
    traces=[t for r in rows for t in r['trace']]
    counts=Counter(r['outcome'] for r in rows)
    reasons=Counter((t.get('last_guard') or t['reason']) for t in traces if 'fallback' in t)
    times=[t['wall_ms'] for t in traces]
    return dict(parents=len({r['parent'] for r in rows}),started=sum(r['started'] for r in rows),
        task_commits=sum(r['committed'] for r in rows), **{k:counts[k] for k in ('completed','failed','safe_abort','deferred')},
        min_scored_clearance_margin=min(r['minimum_clearance_margin'] for r in rows),
        inspections=len(traces),permits=sum(t['permitted'] for t in traces),
        full_catalog_bad=sum(t['permitted'] and t['models']!=4 for t in traces),
        release_changes=sum(t['new_arrivals']>0 for t in traces), epoch_changes=sum(t['new_epoch'] for t in traces),
        invalid_or_changed_releases=sum(t['permitted'] and (not t['fresh_valid'] or t['new_epoch']) for t in traces),
        future=sum(t['available'] is not None and t['available']>t['t'] for t in traces)
             +sum(t['latest_release_available'] is not None and t['latest_release_available']>t['t']+.02+1e-10 for t in traces),
        reasons_at_backup=dict(reasons),snapshot_rejections=sum(t['blocked_snapshot'] for t in traces),
        wall_ms=dict(zip(('p50','p95','p99'),np.percentile(times,[50,95,99]).tolist())),
        over20=sum(t>20 for t in times))

def phase(out,name,arms,workers):
    pairs=lineup(name)
    if len(set(p for _,p in pairs))!=len(pairs): raise ValueError('Duplicate parent')
    target=out/name
    target.mkdir()
    parents=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for p in pool.map(one,[(d,s,arms) for d,s in pairs]):
            with gzip.open(target/(p['parent']+'.json.gz'),'xt',encoding='utf8') as f:
                json.dump(p,f,separators=(',',':'),allow_nan=False)
            parents.append(p)
    by={a:aggregate([r for p in parents for r in p['rows'] if r['arm']==a]) for a in arms}
    groups={a:{d:aggregate([r for p in parents for r in p['rows'] if r['arm']==a and r['domain']==d])
        for d in sorted({p['domain'] for p in parents})} for a in arms}
    result=dict(independent_parents=len(parents),arms=by,domains=groups,
          audit_points=sum(p['support']['checked'] for p in parents),audit_violations=sum(p['support']['violations'] for p in parents))
    write(target/'summary.json',result)
    print(name,{a:(b['completed'],b['failed'],b['task_commits']) for a,b in by.items()},flush=True)
    return result

def gate(arm):
    return arm['completed']>=1 and arm['failed']==0 and arm['future']==0 and arm['full_catalog_bad']==0 and arm['invalid_or_changed_releases']==0

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    lock=stamp()
    write(args.out/'source-lock.json',lock)
    smoke=phase(args.out,'smoke',ARMS,args.workers)
    pilot=phase(args.out,'pilot',ARMS,args.workers)
    eligible=[a for a in ARMS[:-1] if gate(pilot['arms'][a]) and pilot['audit_violations']==0]
    formal=phase(args.out,'formal',eligible,args.workers) if eligible else None
    if stamp()!=lock: raise RuntimeError('Source changed')
    write(args.out/'receipt.json',dict(version=VERSION,source_locked=True,smoke=smoke,pilot=pilot,eligible=eligible,formal=formal))
if __name__=='__main__': main()
