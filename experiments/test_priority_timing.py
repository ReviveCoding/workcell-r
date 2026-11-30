"""Counterbalanced paired timing and independent software deadline observer."""
import argparse
from collections import Counter
import json
import multiprocessing as mp
import os
from pathlib import Path
import sys
from time import perf_counter_ns, sleep
for k in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[k]='1'
from actuator_study_protocol import ROOT, seed_for
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import planning
from workcell_r_v12.global_viability import CFG
from workcell_r_v12.priority_control import Transport,run_controller
from priority_kernels import Prepared

def ranks(state,t,dwell):
    items=planning.rank_schedules(state,t,dwell,CFG.candidate_speeds,CFG)
    return [(v['profile'],v['release_at'],v['utility_cost'],v['predicted_monitor_margin']) for v in items]

def signature(record):
    return [[t['t'],t['phase'],t['permitted'],t.get('path'),t.get('last_guard'),t.get('fallback'),t['models'],
             t['new_arrivals'],t['fresh_valid'],t['new_epoch']] for t in record['trace']]

def watchdog(conn):
    conn.send('ready')
    while True:
        msg=conn.recv()
        if msg=='stop':return
        seq,deadline=msg
        conn.send(('armed',seq))
        command=None
        left=max(0.,(deadline-perf_counter_ns())/1e9)
        if conn.poll(left):command=conn.recv()
        now=perf_counter_ns()
        if command is not None and command!=('cancel',seq):raise RuntimeError('Invalid sequence')
        if command is not None and now<deadline:
            conn.send(('cancelled',seq,now))
        else:
            while now<deadline:now=perf_counter_ns()
            conn.send(('fallback',seq,now))
            if command is None and conn.recv()!=('cancel',seq):raise RuntimeError('Missing ack')

def observed_deadlines(work):
    ctx=mp.get_context('spawn');a,b=ctx.Pipe()
    child=ctx.Process(target=watchdog,args=(b,));child.start()
    if not a.poll(30) or a.recv()!='ready':raise RuntimeError('Watchdog did not start')
    rows=[]
    try:
        for seq,(name,job) in enumerate(work):
            start=perf_counter_ns();deadline=start+20_000_000
            a.send((seq,deadline))
            if a.recv()!=('armed',seq):raise RuntimeError('Wrong ticket')
            job()
            done=perf_counter_ns()
            a.send(('cancel',seq))
            if not a.poll(5):raise RuntimeError('Watchdog did not complete')
            action,ticket,command=a.recv()
            if ticket!=seq or (action=='fallback' and command<deadline):
                raise RuntimeError('Invalid deadline acknowledgement')
            rows.append(dict(kind=name,planner_ms=(done-start)/1e6,late_planner=done>=deadline,action=action,
                         async_late_ms=(command-deadline)/1e6 if action=='fallback' else None,
                         synchronous_late_ms=max(0.,(done-deadline)/1e6)))
    finally:
        a.send('stop');child.join(5)
        if child.is_alive():child.terminate();child.join()
    return rows

def stats(values):
    a=np.array(values)
    return dict(n=len(a),p50=float(np.median(a)),p95=float(np.percentile(a,95)),p99=float(np.percentile(a,99)),
                maximum=float(np.max(a)),over20=int(sum(a>20)))

def main(out):
    out.mkdir(parents=True,exist_ok=False)
    execution=[];ranking=[];cases=[]
    for j in range(12):
        domain=('nominal','joint_shift')[j%2]
        e=generate_episode(seed_for(1610,j%2,j//2),domain,with_labels=False)
        inp=e.observations_for_action(0);start=float(e.query_starts[0])+.02
        method_order=('packet','prepared') if j%2==0 else ('prepared','packet')
        records={}
        for name in method_order:
            method=Prepared if name=='prepared' else lambda s:s
            r,plan=run_controller(inp,start,float(e.dwell),method,'rolling')
            records[name]=r
            execution.extend(dict(parent=j,mode=name,wall=t['wall_ms']) for t in r['trace'])
        if signature(records['packet'])!=signature(records['prepared']):raise ValueError('Release parity')
        m1=[t['min_margin'] for t in records['packet']['trace'] if t['min_margin'] is not None]
        m2=[t['min_margin'] for t in records['prepared']['trace'] if t['min_margin'] is not None]
        if not np.allclose(m1,m2,rtol=0,atol=1e-10):raise ValueError('Guard margin parity')
        for t in (.40,.64):
            reference=Transport(inp).at(t,lambda s:s)
            if not reference.valid:continue
            outputs={}
            for name in method_order:
                begin=perf_counter_ns()
                state=Prepared(reference) if name=='prepared' else reference
                outputs[name]=ranks(state,t,e.dwell)
                ranking.append(dict(parent=j,t=t,mode=name,wall=(perf_counter_ns()-begin)/1e6))
            if outputs['packet']!=outputs['prepared']:raise ValueError('Candidate ranking parity')
            if t==.4:cases.append((reference,t,e.dwell))
    forced=[('forced_45ms',lambda:sleep(.045)) for _ in range(12)]
    early=[('timely_3ms',lambda:sleep(.003)) for _ in range(12)]
    actual=[('fresh_ranking',lambda s=s,t=t,d=d:ranks(Prepared(s),t,d)) for s,t,d in cases]
    trials=observed_deadlines(forced+early+actual)
    from platform import platform,python_version
    summary=dict(physical_dispatch_measured=False,host=platform(),python=python_version(),parents=12,
        release_and_path_mismatches=0,rank_mismatches=0,max_allowed_margin_error=1e-10,
        decisions={name:stats([r['wall'] for r in execution if r['mode']==name]) for name in method_order},
        ranking={name:stats([r['wall'] for r in ranking if r['mode']==name]) for name in method_order},
        watchdog={})
    for kind in sorted({r['kind'] for r in trials}):
        subset=[r for r in trials if r['kind']==kind];fires=[r for r in subset if r['action']=='fallback']
        summary['watchdog'][kind]=dict(n=len(subset),fired=len(fires),missed=sum(r['late_planner'] and r['action']!='fallback' for r in subset),
           early_or_dispatch_race=sum(not r['late_planner'] and r['action']=='fallback' for r in subset),
           async_late=stats([r['async_late_ms'] for r in fires]) if fires else None,
           synchronous_late=stats([r['synchronous_late_ms'] for r in fires]) if fires else None)
    for f,body in [('timing-rows',dict(execution=execution,ranking=ranking,watchdog=trials)),('summary',summary)]:
        (out/(f+'.json')).write_text(json.dumps(body,indent=2,allow_nan=False))
    print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);main(p.parse_args().out)
