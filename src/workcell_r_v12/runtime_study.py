"""Isolated-process CPU timing with measured watchdogs and exact clock replay."""
from __future__ import annotations
import os
for _key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
from dataclasses import replace
import gzip
import json
from pathlib import Path
import time
import joblib
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from . import study

POLICIES=('v10_schedule','phase_profiles','integrated','robust_integrated','robust_full_scan',
          'wide_integrated','wide_full_scan','selected_hybrid','absolute_gp')
COMPARE=('outcome','started','failed','minimum_margin','first_violation','actual_start',
    'abort_at','applied_at','returned_home_at','task_end','attempts','retries','guard_checks','observations_used')


def equal(a,b):
    return (all(a.get(k)==b.get(k) for k in COMPARE)
        and all(np.array_equal(getattr(a['robot_trajectory'],k),getattr(b['robot_trajectory'],k))
                for k in ('knots','positions','velocities','accelerations')))


def runtime_evaluate(episode,arm,full_scan=False,compute_times=None):
    if not full_scan:
        return study.evaluate(episode,arm,enforce=True,compute_times=compute_times)
    cfg=replace(study.make_config(episode.domain,arm,enforce=True),early_reject_catalog=False)
    result=study.evaluate_episode(episode,0,cfg,'joint_schedule_retry',
        start_override=float(episode.query_starts[0])+.02,
        observations_override=study.observations(episode,arm),compute_times_override=compute_times)
    return result,cfg


def run(main,out,per_domain=20,repeats=2):
    main=Path(main);out=Path(out)
    protocol=json.loads((main/'protocol.json').read_text());study.check_sources(protocol)
    if not json.loads((main/'completion.json').read_text())['complete']:
        raise RuntimeError('Finish frozen main study first')
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise RuntimeError('Preserve previous runtime results')
    run_id=protocol['config']['runs'][0];folder=main/f'run_{run_id}'
    paired=joblib.load(folder/'paired.joblib');absolute=joblib.load(folder/'absolute.joblib')
    ids={}
    for domain in ('nominal','joint_shift','out_of_bounds'):
        with np.load(folder/f'test_{domain}.npz') as z:ids[domain]=[int(x) for x in z['parent'][:per_domain]]
        if len(ids[domain])!=per_domain:raise ValueError('Insufficient predetermined parents')
    spec=dict(version='v11-measured-watchdog',parents=ids,repeats=repeats,policies=POLICIES,
        parent_rule='first identities before reading outcomes; no failure-driven selection',
        order='rotate policies by parent and reverse each second repeat',
        controller_budget_s=.02,selector_budget_s=.02,main_protocol_sha256=study.sha(main/'protocol.json'),
        runtime_source_sha256=study.sha(Path(__file__)),registered_unix=time.time(),
        scope='single experiment process on shared host, modeled independent watchdog, no robot interrupt guarantee')
    study.write(out/'protocol.json',spec)
    previous=pd.read_csv(folder/'test_outcomes.csv').set_index(['parent','policy'])
    rows=[];decisions=[];checks=[]
    with gzip.open(out/'trajectories.jsonl.gz','wt') as tf:
        for domain,parents in ids.items():
            for ordinal,parent in enumerate(parents):
                e=generate_episode(parent,domain,with_labels=False)
                for repeat in range(repeats):
                    cut=ordinal%len(POLICIES);order=list(POLICIES[cut:]+POLICIES[:cut])
                    if repeat%2:order.reverse()
                    for policy in order:
                        arm=policy;selector_s=0.;selector_over=False
                        full_scan=policy in ('robust_full_scan','wide_full_scan')
                        if full_scan:arm='robust_integrated' if policy=='robust_full_scan' else 'wide_integrated'
                        if policy in ('selected_hybrid','absolute_gp'):
                            tic=time.perf_counter()
                            if policy=='selected_hybrid':action=int(paired.predict(e.pre_features,'hybrid')['action'][0])
                            else:action=int(absolute.predict(e.pre_features,method='gp')['gp_action'][0])
                            selector_s=time.perf_counter()-tic;selector_over=selector_s>.02
                            arm='defer' if selector_over or action==len(study.CORE) else study.CORE[action]
                        if arm=='defer':r=study.deferred(e);cfg=None
                        else:
                            r,cfg=runtime_evaluate(e,arm,full_scan)
                            replay,_=runtime_evaluate(e,arm,full_scan,r['compute_times_s'])
                            if not equal(r,replay) or r['compute_watchdogs']!=replay['compute_watchdogs']:
                                raise AssertionError('Recorded compute-clock replay changed behavior')
                            audit=study.audit(e,r,cfg,arm)
                            checks.append(dict(parent=parent,policy=policy,repeat=repeat,exact_clock_replay=True,**audit))
                            rec=study.retain_record(e,r,cfg,arm,['measured_runtime'])
                            tf.write(json.dumps(study.plain({k:v for k,v in rec.items() if k not in ('trace','state_cache_counts')}),separators=(',',':'),allow_nan=False)+'\n')
                            for t in r['trace']:
                                decisions.append(dict(parent=parent,domain=domain,policy=policy,arm=arm,repeat=repeat,
                                    at=t['at'],stage=t['stage'],seconds=t['compute_s'],watchdog=t['watchdog_triggered']))
                        reference_policy=arm if full_scan else policy
                        rw=study.row(e,r,policy,run_id,'measured_runtime');ref=previous.loc[(parent,reference_policy)]
                        rw.update(repeat=repeat,selected_configuration=arm,selector_seconds=selector_s,
                            full_catalog_scan=full_scan,reserved_reference_policy=reference_policy,
                            selector_watchdog_triggered=selector_over,reserved_clock_completed=bool(ref.completed),
                            reserved_clock_failed=bool(ref.failed),reserved_clock_loss=float(ref.loss))
                        rows.append(rw)
                if (ordinal+1)%10==0:print(json.dumps(dict(runtime_domain=domain,parents_done=ordinal+1,total=per_domain)),flush=True)
    df=pd.DataFrame(rows);dt=pd.DataFrame(decisions)
    df.to_csv(out/'outcomes.csv',index=False);dt.to_csv(out/'decision_times.csv',index=False)
    summary=[]
    for policy,g in df.groupby('policy'):
        values=dt.loc[dt.policy==policy,'seconds'].to_numpy()
        summary.append(dict(policy=policy,independent_parents=int(g.parent.nunique()),policy_repeats=len(g),
            completed=int(g.completed.sum()),failed=int(g.failed.sum()),started=int(g.started.sum()),
            loss=float(g.loss.mean()),reserved_clock_completions=int(g.reserved_clock_completed.sum()),
            controller_watchdogs=int(g.compute_watchdogs.sum()),selector_watchdogs=int(g.selector_watchdog_triggered.sum()),
            decision_count=len(values),decision_p50_s=float(np.quantile(values,.5)) if len(values) else None,
            decision_p95_s=float(np.quantile(values,.95)) if len(values) else None,
            decision_p99_s=float(np.quantile(values,.99)) if len(values) else None,
            selector_p95_s=float(g.selector_seconds.quantile(.95))))
    study.write(out/'summary.json',summary)
    study.write(out/'verification.json',dict(passed=True,independent_parents=3*per_domain,repeated_policy_rows=len(rows),
        physical_replays=len(checks),all_clock_replays_identical=True,checks=checks,
        actual_robot_hardware=False,repeat_rows_independent=False))
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--main',required=True);p.add_argument('--out',required=True)
    p.add_argument('--per-domain',type=int,default=20);p.add_argument('--repeats',type=int,default=2)
    a=p.parse_args();print(json.dumps(run(a.main,a.out,a.per_domain,a.repeats)))
