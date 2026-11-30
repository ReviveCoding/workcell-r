"""Paired timing-only queue experiments on preserved measured FIFO service traces."""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
import argparse
import csv
import hashlib
import json
import platform
import numpy as np
from .queueing import QueueConfig, simulate_service_trace

ROOT=Path(__file__).resolve().parent
WORKSPACE=ROOT.parents[1]


def sources():
    out=[]
    for scene in ('fr1_xyz','fr2_desk'):
        for repeat in (0,1):
            out.append((f'{scene}_nofault_r{repeat}',scene,0.,
                WORKSPACE/f'workcell_r_v09/real_slam/results/{scene}_fifo_r{repeat}/online.csv'))
    for fault in (500,2000):
        for repeat in (0,1):
            out.append((f'fr2_desk_blackout_{fault}ms_r{repeat}','fr2_desk',fault/1000,
                WORKSPACE/f'workcell_r_v10/real_slam/resource_retry_results/blackout_{fault}ms_fifo_r{repeat}/online.csv'))
    return out


def study(out):
    out=Path(out)
    if (out/'summary.json').exists():raise FileExistsError('Use a fresh output directory')
    out.mkdir(parents=True,exist_ok=True)
    policies=[('sync_fifo',QueueConfig('fifo',overlap_decode=False)),
        ('sync_latest',QueueConfig('latest',overlap_decode=False)),
        ('async_fifo',QueueConfig('fifo')),('async_latest',QueueConfig('latest')),
        ('async_fresh_gap',QueueConfig('fresh_gap'))]
    manifest={'version':'v11-timing-counterfactual-1','input_scope':'preserved measured FIFO service times, every frame observed',
        'policy_parameters':{k:asdict(v) for k,v in policies},'clip_s':20.,
        'native_execution':False,'pose_estimation':False,'tracking_state_replayed_as_prediction':False,
        'cost_assumption':'decode and post-decode service duration for a frame are exogenous and unchanged after scheduling/overlap',
        'limitations':['shared-host contention/decoder overlap may change true costs',
            'tracking state, map resets, accuracy and future service cost depend on skipped frames',
            'fresh timestamps do not prove fresh valid tracking or task-frame readiness'],
        'files':{},'python':platform.python_version(),'numpy':np.__version__}
    prepared=[]
    for name,scene,fault,path in sources():
        manifest['files'][str(path.relative_to(WORKSPACE))]=hashlib.sha256(path.read_bytes()).hexdigest()
        rows=list(csv.DictReader(path.open()));origin=float(rows[0]['rgb_timestamp'])
        rows=[r for r in rows if float(r['rgb_timestamp'])-origin<=20.]
        if [int(r['input_index']) for r in rows]!=list(range(len(rows))):
            raise ValueError('Every service time must be observed, no missing-frame imputation')
        captures=np.array([float(r['rgb_timestamp'])-origin for r in rows])
        releases=np.array([float(r['release_s']) for r in rows])
        decode=np.array([float(r['decode_seconds']) for r in rows])
        service=np.array([float(r['availability_s'])-float(r['start_s'])-float(r['decode_seconds']) for r in rows])
        if (service < -1e-9).any():raise ValueError('Impossible observed service decomposition')
        prepared.append((name,scene,fault,path,rows,captures,releases,decode,np.maximum(service,0)))
    manifest['source_sha256']={str(p.relative_to(WORKSPACE)):hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in (ROOT/'queueing.py',Path(__file__))}
    (out/'protocol.json').write_text(json.dumps(manifest,indent=2)+'\n')
    metrics=[];checks=0
    for name,scene,fault,path,observed,captures,releases,decode,service in prepared:
        for policy,cfg in policies:
            result=simulate_service_trace(captures,releases,decode,service,cfg)
            detail=out/(name+'__'+policy+'.json')
            detail.write_text(json.dumps(result,indent=2)+'\n')
            row={'service_trace':name,'scene':scene,'fault_s':fault,'policy':policy,**result['metrics']}
            if policy=='sync_fifo':
                errors=np.array([r['availability_s']-float(o['availability_s']) for r,o in zip(result['publications'],observed)])
                row['observed_fifo_reconstruction_median_error_s']=float(np.median(errors))
                row['observed_fifo_reconstruction_max_abs_error_s']=float(np.abs(errors).max())
            metrics.append(row)
            checks+=len(result['decode_events'])+2*len(result['publications'])+len(result['drops'])+3
    by_trace={}
    for row in metrics:by_trace.setdefault(row['service_trace'],{})[row['policy']]=row
    paired=[]
    for name,arms in by_trace.items():
        for a,b in [('sync_fifo','async_fifo'),('sync_latest','async_latest'),('async_latest','async_fresh_gap')]:
            paired.append({'service_trace':name,'baseline':a,'candidate':b,
                'fresh_decision_fraction_delta':arms[b]['freshness_decision_fraction']-arms[a]['freshness_decision_fraction'],
                'publication_age_p95_delta_s':arms[b]['publication_age_p95_s']-arms[a]['publication_age_p95_s'],
                'capture_gap_p95_delta_s':arms[b]['capture_gap_p95_s']-arms[a]['capture_gap_p95_s'],
                'processed_frames_delta':arms[b]['processed_frames']-arms[a]['processed_frames']})
    summary={'status':'TIMING_REPLAY_COMPLETE','scope':manifest['input_scope'],
        'independent_scene_count':2,'service_traces':len(prepared),'simulation_runs':len(metrics),
        'checks':checks,'native_runs':0,'native_accuracy_results':None,'new_task_ready_claim':False,
        'summary_by_policy':{},'paired_comparisons':paired,'results':metrics,'limitations':manifest['limitations']}
    for policy,_ in policies:
        r=[x for x in metrics if x['policy']==policy]
        summary['summary_by_policy'][policy]={
            'fresh_decision_numerator':sum(x['freshness_decision_numerator'] for x in r),
            'fresh_decision_denominator':sum(x['freshness_decision_denominator'] for x in r),
            'median_trace_publication_p95_s':float(np.median([x['publication_age_p95_s'] for x in r])),
            'median_trace_capture_gap_p95_s':float(np.median([x['capture_gap_p95_s'] for x in r])),
            'processed_frames':sum(x['processed_frames'] for x in r),
            'queue_high_water_max':max(x['decoded_queue_high_water'] for x in r)}
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    fields=sorted({k for r in metrics for k in r})
    with (out/'metrics.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(metrics)
    return {k:summary[k] for k in ('status','service_traces','simulation_runs','native_runs','checks','summary_by_policy')}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    print(json.dumps(study(a.out),indent=2))
