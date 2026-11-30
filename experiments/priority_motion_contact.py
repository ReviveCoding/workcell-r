"""Counterfactual independent motion sampler at a simulated device. No physical qualification."""
import argparse,gzip,hashlib,json,math,sys
from collections import Counter
from pathlib import Path
import numpy as np

def main(peer,out):
    sys.path[:0]=[str(peer/'experiments'),str(peer/'src')]
    from run_operational_envelope import CFG
    from workcell_r_v08.environment import generate_episode
    from workcell_r_v08.physics import PiecewiseTrajectory,retreat_robot,continuous_clearance
    folder=peer/'experiment_runs/operational-envelope-v2/development';raw=folder/'parents.jsonl.gz'
    seal=json.loads((folder/'seal.json').read_text())
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=seal['parents_sha256']:raise ValueError('Unsealed replay')
    records=[]
    with gzip.open(raw,'rt') as f:
        for line in f:
            r=json.loads(line);edge=r['challenge']['fault_at']; released=[g for g in r['audit']['guards'] if g['released']]
            path=generate_episode(int(r['parent']),r['domain'],with_labels=False).obstacle
            outcomes={}
            for name,lag in [('contact_only',None),('sample_0ms',0.),('sample_10ms',.01),('sample_30ms',.03)]:
                kept=[];why=None;future=0
                for g in released:
                    at=g['release_at']
                    if edge is not None and at+1e-12>=edge:why='mode';break
                    if lag is not None:
                        sample=round(.02*math.floor((at-lag+1e-12)/.02),12)
                        future+=int(sample+lag>at+1e-10)
                        pos,vel,acc=path.state(sample)
                        if np.linalg.norm(vel)>2.5+1e-9 or np.linalg.norm(acc)>8.+1e-9 or abs(pos[2])>.08+1e-9:
                            why='sample';break
                    kept.append(g)
                k=len(kept)
                if k not in outcomes:
                    if why is None:failed=r['score']['failed'];done=r['audit']['completed']
                    else:
                        if k:
                            d,a=r['actuator'];plan=PiecewiseTrajectory(**r['nominal'])
                            robot,home=retreat_robot(plan,kept[-1]['permit']['backup_command_at']+d,5.,CFG.home_z,a,CFG.backup_speed)
                            if home>5.:raise ValueError('Late home')
                        else:robot=PiecewiseTrajectory.stationary(0.,5.,[0.,0.,CFG.home_z])
                        failed=continuous_clearance(robot,path,radius=CFG.radius)['failed'];done=False
                    outcomes[k]=('failed' if failed else 'completed' if done else 'safe_abort' if k else 'deferred')
                def errors(field):
                    return sum(any(x>v+1e-9 for x,v in zip(g[field],(2.5,8.,.08))) for g in kept)
                records.append(dict(parent=r['parent'],domain=r['domain'],arm=name,started=int(bool(k)),permits=k,
                   motion_veto=int(why=='sample'),mode_veto=int(why=='mode'),future=future,
                   wrong_at_release=errors('motion_at_release'),wrong_within_lease=errors('motion_during_lease'),outcome=outcomes[k]))
    out.mkdir(parents=True,exist_ok=False);groups={}
    for a in ('contact_only','sample_0ms','sample_10ms','sample_30ms'):
        rs=[r for r in records if r['arm']==a]
        if len(set(r['parent'] for r in rs))!=600:raise ValueError('Missing assignment')
        groups[a]=dict(parents=600,**{k:sum(r[k] for r in rs) for k in ('started','permits','motion_veto','mode_veto','future','wrong_at_release','wrong_within_lease')},
                       outcomes=dict(Counter(r['outcome'] for r in rs)))
    with gzip.open(out/'records.json.gz','wt') as f:json.dump(records,f)
    (out/'summary.json').write_text(json.dumps(groups,indent=2));print(json.dumps(groups))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('peer',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    main(a.peer.resolve(),a.out)
