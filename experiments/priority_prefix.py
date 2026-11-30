"""Eliminate duplicate denials only when every backup model shares the same prefix."""
import argparse,json,os,sys
from pathlib import Path
from unittest.mock import patch
from collections import Counter
for v in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[v]='1'
from actuator_study_protocol import ROOT,seed_for
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from priority_kernels import Prepared
from test_priority_timing import signature,stats
from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import supervisor
from workcell_r_v12.contracts import PermitLease
from workcell_r_v12.global_viability import CFG
from workcell_r_v12.priority_control import run_controller

class DenialCache:
    def __init__(self):
        self.underlying=supervisor.evaluate_with_guard
        self.state=None;self.denied={};self.counts=Counter()

    def __call__(self,ctx,plan,now,cfg,env,**options):
        # General calls with a qualification, nonstandard clock or expected hash go to the original.
        if options or cfg is not CFG:
            return self.underlying(ctx,plan,now,cfg,env,**options)
        if self.state is not ctx or self.now!=now:
            self.state=ctx;self.now=now;self.denied={}
        until=min(cfg.horizon,now+2*cfg.planning_budget_s+cfg.interval_s+max(m[0] for m in cfg.actuator_models))
        i=int(np.searchsorted(plan.knots,until,side='right'))
        key=(env.digest,plan.knots[:i].tobytes(),plan.positions[:i].tobytes(),
             plan.velocities[:i].tobytes(),plan.accelerations[:i].tobytes())
        if key in self.denied:
            self.counts['geometry_denials_reused']+=1
            return self.denied[key]
        result=self.underlying(ctx,plan,now,cfg,env)
        self.counts['guard_calls']+=1
        if not isinstance(result[0],PermitLease) and result[1]['reason']=='clearance_bound':
            self.denied[key]=result
        return result

def main(out):
    out.mkdir(parents=True,exist_ok=False);raw=[];counts=Counter()
    for i in range(12):
        e=generate_episode(seed_for(1613,i%2,i//2),('nominal','joint_shift')[i%2],with_labels=False)
        allrows={};arms=['baseline','prepared','prefix']
        for name in arms[i%3:]+arms[:i%3]:
            cache=DenialCache()
            with patch.object(supervisor,'evaluate_with_guard',cache if name=='prefix' else cache.underlying):
                r,_=run_controller(e.observations_for_action(0),float(e.query_starts[0])+.02,float(e.dwell),
                                   (lambda s:s) if name=='baseline' else Prepared,'rolling')
            allrows[name]=r
            if name=='prefix':counts.update(cache.counts)
            raw.extend(dict(parent=i,arm=name,wall_ms=t['wall_ms']) for t in r['trace'])
        ref=allrows['baseline']
        for name in ('prepared','prefix'):
            r=allrows[name]
            if signature(ref)!=signature(r) or ref['outcome']!=r['outcome']:raise AssertionError('Changed release')
            for x,y in zip(ref['trace'],r['trace'],strict=True):
                if (x['min_margin'] is None)!=(y['min_margin'] is None) or (x['min_margin'] is not None and abs(x['min_margin']-y['min_margin'])>1e-10):
                    raise AssertionError('Changed bound')
    result=dict(parents=12,trace_or_path_mismatch=0,max_margin_tolerance=1e-10,counts=dict(counts),
                timing={k:stats([r['wall_ms'] for r in raw if r['arm']==k]) for k in arms})
    (out/'summary.json').write_text(json.dumps(result,indent=2))
    (out/'records.json').write_text(json.dumps(raw))
    print(json.dumps(result),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);main(p.parse_args().out)
