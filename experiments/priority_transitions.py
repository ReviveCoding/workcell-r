"""Replay final-release arbitration on sealed operational traces and score changed paths."""
import argparse, gzip, hashlib, json, os, sys
from collections import Counter
from pathlib import Path
for var in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[var]='1'
import numpy as np

def validate_all(expected,status):
    return bool(expected) and set(status)==set(expected) and all(status[p] is True for p in expected)

def main(peer,out):
    sys.path[:0]=[str(peer/'experiments'),str(peer/'src')]
    from verify_operational_envelope import audit_parent
    from run_operational_envelope import check_registration, CFG
    from workcell_r_v08.environment import generate_episode
    from workcell_r_v08.physics import PiecewiseTrajectory, retreat_robot, continuous_clearance
    folder=peer/'experiment_runs/operational-envelope-v2/development'
    lock=check_registration()
    seal=json.loads((folder/'seal.json').read_text())
    raw=folder/'parents.jsonl.gz'
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=seal['parents_sha256']:raise ValueError('Original seal mismatch')
    names={p:(d,c) for p,d,c in lock['rosters']['development']}
    results=[]; assignments={}
    with gzip.open(raw,'rt',encoding='utf8') as f:
        for line in f:
            row=json.loads(line)
            p=row['parent'];edge=row['challenge']['fault_at']
            if (row['domain'],row['challenge']['name'])!=names[p]:raise ValueError('Parent mismatch')
            audited=audit_parent(row)
            if row['challenge']['name'] in ('late','missed'):
                assignments[p]=audited['missed_late_blocked']==1
            released=[g for g in row['audit']['guards'] if g['released']]
            rolled={}
            for mode,latency in [('async_original',None),('local_0ms',0.),('local_5ms',.005),('local_15ms',.015),('local_30ms',.030)]:
                keep=[];denied=False
                for g in released:
                    if latency is not None and edge is not None and g['release_at']+1e-12>=edge+latency:
                        denied=True
                        break
                    keep.append(g)
                if len(keep) not in rolled:
                    if not denied:
                        rolled[len(keep)]=(audited['outcome'],row['score']['minimum_margin'])
                    else:
                        if keep:
                            last=keep[-1];nom=PiecewiseTrajectory(**row['nominal'])
                            d,a=row['actuator']
                            end=last['permit']['backup_command_at']+d
                            robot,home=retreat_robot(nom,end,5.,CFG.home_z,a,CFG.backup_speed)
                            if home>5.:raise ValueError('Late fallback')
                        else:
                            robot=PiecewiseTrajectory.stationary(0.,5.,[0.,0.,CFG.home_z])
                        path=generate_episode(int(p),row['domain'],with_labels=False).obstacle
                        metric=continuous_clearance(robot,path,radius=CFG.radius)
                        rolled[len(keep)]=('failed' if metric['failed'] else 'safe_abort' if keep else 'deferred',metric['minimum_margin'])
                disposition,margin=rolled[len(keep)]
                results.append(dict(parent=p,domain=row['domain'],challenge=row['challenge']['name'],mode=mode,
                    started=int(bool(keep)),outcome=disposition,permits=len(keep),direct_veto=int(denied),
                    post_edge=sum(edge is not None and g['release_at']>=edge for g in keep),
                    support_exceeded_at_release=sum(any(x>v+1e-9 for x,v in zip(g['motion_at_release'],(2.5,8.,.08))) for g in keep),
                    min_margin=margin,future_check=audited['future_uses']))
    if len({r['parent'] for r in results})!=len(names):raise ValueError('Missing record')
    expected={p for p,(_,c) in names.items() if c in ('late','missed')}
    first=next(iter(sorted(expected)))
    drop={k:v for k,v in assignments.items() if k!=first}
    corrupt=dict(assignments);corrupt[first]=False
    exact=dict(assigned=len(expected),verified=sum(assignments.values()),all=validate_all(expected,assignments),
              missing_rejected=not validate_all(expected,drop),single_failed_rejected=not validate_all(expected,corrupt))
    groups={}
    for mode in sorted({r['mode'] for r in results}):
        groups[mode]={}
        for group in ('all','known','out_of_bounds'):
            sub=[r for r in results if r['mode']==mode and (group=='all' or (r['domain']!='out_of_bounds')==(group=='known'))]
            counts=Counter(r['outcome'] for r in sub)
            groups[mode][group]=dict(n=len(sub),**{k:counts[k] for k in ('completed','failed','safe_abort','deferred')},
              **{k:sum(r[k] for r in sub) for k in ('permits','started','direct_veto','post_edge','support_exceeded_at_release','future_check')})
    out.mkdir(parents=True,exist_ok=False)
    with gzip.open(out/'records.json.gz','wt') as f:json.dump(results,f,allow_nan=False)
    (out/'summary.json').write_text(json.dumps(dict(original_seal=seal,qualification='simulated local contact only',
           exact_gate=exact,groups=groups),indent=2))
    print(json.dumps(dict(exact=exact,all={k:v['all'] for k,v in groups.items()})),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('peer',type=Path);p.add_argument('out',type=Path)
    args=p.parse_args();main(args.peer.resolve(),args.out)
