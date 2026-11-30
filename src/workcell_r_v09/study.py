#!/usr/bin/env python3
"""Frozen paired development, calibration, certification and held-out study.

Main-study decisions charge deterministic compute reservations to the physical
clock. Measured shared-host times do not change this fixed-policy IID study;
actual watchdog-dependent operation is a separately labeled empirical track.
"""
from __future__ import annotations
import os
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
from concurrent.futures import ProcessPoolExecutor,as_completed
from dataclasses import asdict,replace
import json
from pathlib import Path
import platform
import sys
import time
import joblib
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode,ENVIRONMENT_CONFIG,FEATURE_NAMES
from workcell_r_v08.physics import PiecewiseTrajectory,continuous_clearance
from workcell_r_v08.certification import REQUIRED_ASSUMPTIONS
from .controller import ControllerConfig,evaluate_episode
from .selection import fit_selectors,calibrate_cost_envelope,timed_choice
from .certification_v09 import certify_iut_family
from .provenance import ROOT,write_json,digest,plain,verify_v08,source_hashes,check_source_hashes,parent_seed,environment_fingerprint
from .audit_v09 import audit_episode


CONFIG={
 'version':'0.9.0-causal-state-control',
 'runs':[1103,1151,1201],
 'counts':{'train':200,'calibration':120,'selection':200,'certification':2000,
           'test_per_domain':400,'stress':200},
 'known_domains':['nominal','joint_shift'],
 'case_names':['stationary','drift','temporary_intrusion','recovery'],
 'mixture':'each independent parent draws known domain Bernoulli(0.5)',
 'seed_namespace':[20261126,902],
 'selector_reservation_s':.02,
 'controller_reservation_s':.02,
 'loss':{'failed':20.,'deferred':1.,'safe_abort':1.10,'completed':0.,
         'per_distinct_observation':.005,'per_guard_check':.001},
 'loss_support':[0.,21.],
 'cost_support_derivation':'all main policies query reuse; at most 104 physical captures and 64 decisions, failure terminal loss<=20, hence loss<=20.584<21; limits asserted',
 'certificate':{'alpha':.05,'family_delta_all_runs':.05,'min_executions':1},
 'certificate_candidates':['wait_retry','robust_wait_retry','learned_hgb','learned_gp'],
 'selector_arms':['joint_adaptive','wait_slow','wait_retry','robust_wait_retry'],
 'comparator_candidates':['timed_speed','joint_adaptive','wait_slow'],
 'audit_parents_per_test_domain_per_run':3,
 'bootstrap_replicates':2000,
 'scope':'synthetic controlled task plus separately measured real SLAM; no physical robot or mobile deployment claim',
 'main_clock':'fixed reservations charged per decision and initial selection; policies conditional on bounded completion time; measured timing excess has no branch in this IID study',
 'stress_clock':'same reserved-clock physics; observation/motion/actual retreat assumptions intentionally outside exact catalog',
 'selection_scope':'pre-query features choose complete controller configurations; not a demonstrated value-of-new-image query selector',
}
ARM_SPECS={
 'timed_speed':('speed_fixed',{}),
 'joint_fixed':('joint_fixed',{}),
 'joint_independent_map':('joint_adaptive',{'shared_map':False}),
 'joint_adaptive':('joint_adaptive',{}),
 'wait_distance':('joint_wait_distance',{}),
 'wait_forecast':('joint_wait',{}),
 'wait_slow':('joint_wait_slow',{}),
 'wait_retry':('joint_wait_retry',{}),
 'robust_wait_retry':('joint_wait_retry',{'actuator_models':((.04,8.),(.10,8.),(.04,4.),(.10,4.))}),
}
SOURCE_FILES=['study.py','controller.py','state_bounds.py','selection.py','certification_v09.py',
 'diagnostics.py','diagnostic_study.py','observability.py','provenance.py','audit_v09.py']


def make_config(domain,arm,record=False,enforce=False):
    cfg=ControllerConfig(planning_budget_s=CONFIG['controller_reservation_s'],
         enforce_compute_budget=enforce,record_state=record)
    cfg=replace(cfg,**ARM_SPECS[arm][1])
    if domain=='out_of_bounds':
        cfg=replace(cfg,actual_control_delay_s=.10,actual_retreat_amax=4.)
    return cfg


def freeze(out,smoke=False):
    from .diagnostic_study import DIAGNOSTIC_CONFIG
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    cfg=json.loads(json.dumps(CONFIG))
    if smoke:
        cfg['runs']=[9901103]
        cfg['counts']={'train':32,'calibration':16,'selection':16,'certification':24,'test_per_domain':12,'stress':12}
    content={'config':cfg,'arm_specs':plain(ARM_SPECS),'controller_default':asdict(make_config('nominal','joint_adaptive')),
      'environment':ENVIRONMENT_CONFIG,'features':FEATURE_NAMES,'sources':source_hashes(SOURCE_FILES),
      'diagnostic_config':DIAGNOSTIC_CONFIG,
      'old_manifest_sha256':digest(ROOT.parent/'workcell_r_v08/MANIFEST.json'),
      'baseline_archive_sha256':'3ab6bfb4c2754c1536b00ffc3cca43f1ee6356b98f6688b92c32bacf770382fb',
      'smoke':smoke,'registered_unix':time.time(),'python':platform.python_version()}
    p=out/'protocol.json'
    if p.exists():
        previous=json.loads(p.read_text())
        for key in ('config','arm_specs','controller_default','environment','features','sources','diagnostic_config','old_manifest_sha256','smoke'):
            if plain(previous[key])!=plain(content[key]):
                raise RuntimeError('Protocol/source mismatch; create a separate explicitly labeled study')
        return previous
    write_json(p,content)
    return plain(content)


def stage_episodes(run,stage,n,domain):
    rng=np.random.default_rng(np.random.SeedSequence([20261126,902,run,stage,999]))
    domains=np.where(rng.random(n)<.5,'nominal','joint_shift') if domain=='mixture' else np.repeat(domain,n)
    return [generate_episode(parent_seed(run,stage,i),str(domains[i]),with_labels=False) for i in range(n)]


def episode_row(e,r,name,run,stage):
    scalar_keys=['outcome','started','failed','aborted','minimum_margin','first_violation','first_warning',
      'abort_at','applied_at','returned_home_at','task_end','actual_start','guard_checks','observations_used',
      'monitor_checks','trigger_reason','planned_speed','attempts','retries','home_wait_s','deadline',
      'compute_seconds_sum','reserved_compute_seconds','compute_watchdogs','measured_over_budget_events',
      'evaluation_end','post_horizon_constant_velocity_extension','actual_actuator_in_catalog',
      'actual_control_delay_s','actual_retreat_amax','nominal_failed','nominal_first_violation']
    row={k:r.get(k) for k in scalar_keys}
    if r['observations_used']>104 or r['guard_checks']>64:
        raise AssertionError('Registered cost support exceeded')
    terminal=CONFIG['loss'][r['outcome']]
    loss=terminal+.005*r['observations_used']+.001*r['guard_checks']
    if not 0<=loss<=21:
        raise AssertionError('Loss outside registered support')
    row.update(run=run,stage=stage,parent=e.seed,domain=e.domain,case=e.case,policy=name,
       completed=r['outcome']=='completed',query_action=0,query_cost=0.,loss=loss,
       obstacle_path_sha256=environment_fingerprint(e),
       compute_p50_s=float(np.median(r.get('compute_times_s',[0.]))) if r.get('compute_times_s') else 0.,
       compute_p95_s=float(np.quantile(r.get('compute_times_s',[0.]),.95)) if r.get('compute_times_s') else 0.,
       compute_max_s=max(r.get('compute_times_s',[]),default=0.))
    return row


def deferred_result(e):
    robot=PiecewiseTrajectory.stationary(0.,5.,[0,0,.9])
    score=continuous_clearance(robot,e.obstacle,0.,5.,.4)
    if score['failed']:
        raise AssertionError('Registered protected-home model violated')
    return {'outcome':'deferred','started':False,'failed':False,'aborted':False,
      'minimum_margin':score['minimum_margin'],'observations_used':0,'guard_checks':0,
      'monitor_checks':0,'attempts':0,'retries':0,'home_wait_s':0.,'deadline':5.,
      'compute_seconds_sum':0.,'reserved_compute_seconds':0.,'compute_watchdogs':0,
      'measured_over_budget_events':0,'evaluation_end':5.,'post_horizon_constant_velocity_extension':False}


def evaluate_stage(episodes,run,stage,arm_names,model=None,audit_count=0):
    rows=[];audits=[];traces=[];features=[];targets=[];ids=[]
    timing_parent=[];timing_arm=[];timing_at=[];timing_seconds=[]
    for i,e in enumerate(episodes):
        results={};local_rows={}
        selections={}
        if model is not None:
            for method in ('hgb','gp'):
                choice,info=timed_choice(model,e.pre_features,method,
                     budget_s=CONFIG['selector_reservation_s'],enforce_budget=False)
                selections[method]=(choice,info)
        for name in arm_names:
            cfg=make_config(e.domain,name,record=i<audit_count)
            result=evaluate_episode(e,query_index=0,config=cfg,mode=ARM_SPECS[name][0],
                     start_override=float(e.query_starts[0])+CONFIG['selector_reservation_s'])
            results[name]=result
            for event in result['trace']:
                timing_parent.append(e.seed);timing_arm.append(arm_names.index(name))
                timing_at.append(event['at']);timing_seconds.append(event['compute_s'])
            row=episode_row(e,result,name,run,stage)
            row['selected_configuration']=name
            local_rows[name]=row;rows.append(row)
            if i<audit_count:
                audit=audit_episode(e,result,cfg)
                audits.append({'run':run,'stage':stage,'parent':e.seed,'domain':e.domain,'policy':name,**audit})
                robot=result['robot_trajectory']
                traces.append({'run':run,'stage':stage,'parent':e.seed,'domain':e.domain,'policy':name,
                  'config':asdict(cfg),'trace':result['trace'],'compute_times_s':result['compute_times_s'],
                  'robot_knots':robot.knots,'robot_positions':robot.positions,
                  'robot_velocities':robot.velocities,'robot_accelerations':robot.accelerations})
        deferred=episode_row(e,deferred_result(e),'always_defer',run,stage)
        deferred['selected_configuration']='defer';rows.append(deferred)
        if model is not None:
            for method,(choice,info) in selections.items():
                chosen='defer' if choice==len(model.arms) else model.arms[choice]
                source=deferred if chosen=='defer' else local_rows[chosen]
                rows.append({**source,'policy':'learned_'+method,**info})
        features.append(e.pre_features);ids.append(e.seed)
        if all(a in local_rows for a in CONFIG['selector_arms']):
            targets.append([local_rows[a]['loss'] for a in CONFIG['selector_arms']])
    return pd.DataFrame(rows),{'parent':np.array(ids,dtype=np.int64),'pre':np.stack(features),
             'cost':np.asarray(targets,float),'timing_parent':np.asarray(timing_parent,dtype=np.int64),
             'timing_arm':np.asarray(timing_arm,dtype=np.uint8),'timing_at':np.asarray(timing_at,float),
             'timing_seconds':np.asarray(timing_seconds,float),'timing_arm_names':np.asarray(arm_names)},audits,traces


def save_stage(folder,name,frame,data,audits,traces):
    frame.to_csv(folder/(name+'.csv'),index=False)
    np.savez_compressed(folder/(name+'.npz'),**data)
    if audits:write_json(folder/(name+'_audits.json'),audits)
    if traces:write_json(folder/(name+'_traces.json'),traces)


def certify(frame,comparator,delta):
    names=CONFIG['certificate_candidates']
    parent=frame.drop_duplicates('parent').set_index('parent').sort_index()
    def pivot(field,columns):
        return frame.pivot(index='parent',columns='policy',values=field).reindex(index=parent.index,columns=columns).to_numpy()
    groups={'all':np.ones(len(parent),bool)}
    for domain in CONFIG['known_domains']:
        groups[domain]=(parent.domain==domain).to_numpy()
    for idx,case in enumerate(CONFIG['case_names']):
        groups[case]=(parent['case']==idx).to_numpy()
        for domain in CONFIG['known_domains']:
            groups[domain+'__'+case]=((parent.domain==domain)&(parent['case']==idx)).to_numpy()
    return certify_iut_family(pivot('started',names),pivot('failed',names),groups,names,parent.index,
      alpha=CONFIG['certificate']['alpha'],delta=delta,min_executions=1,
      assumptions={k:True for k in REQUIRED_ASSUMPTIONS},
      completed=pivot('completed',names),comparator_completed=pivot('completed',[comparator])[:,0],
      losses=pivot('loss',names),comparator_losses=pivot('loss',[comparator])[:,0],
      loss_bounds=CONFIG['loss_support'],maximum_mean_loss=1.,comparator_name=comparator)


def run_one(out,run):
    out=Path(out);protocol=json.loads((out/'protocol.json').read_text());check_source_hashes(protocol['sources'])
    cfg=protocol['config'];counts=cfg['counts'];folder=out/f'run_{run}';folder.mkdir(exist_ok=True)
    done=folder/'complete.json'
    if done.exists():
        saved=json.loads(done.read_text())
        if saved['protocol_sha256']!=digest(out/'protocol.json'):raise RuntimeError('Completed run protocol mismatch')
        return saved
    if any(folder.iterdir()):raise RuntimeError('Partial run preserved; use an explicitly new output rather than overwrite')
    start=time.time()
    def perform(name,stage,n,domain,arms,model=None,audit=False):
        check_source_hashes(protocol['sources'])
        episodes=stage_episodes(run,stage,n,domain)
        result=evaluate_stage(episodes,run,name,arms,model,
                 audit_count=cfg['audit_parents_per_test_domain_per_run'] if audit else 0)
        save_stage(folder,name,*result)
        print(json.dumps({'run':run,'stage':name,'parents':n,'policy_rows':len(result[0])}),flush=True)
        return result[0],result[1]
    train,td=perform('train',11,counts['train'],'mixture',CONFIG['selector_arms'])
    model=fit_selectors(td['pre'],td['cost'],CONFIG['selector_arms'],run)
    calibration,cd=perform('calibration',12,counts['calibration'],'mixture',CONFIG['selector_arms'])
    envelope=calibrate_cost_envelope(model,cd['pre'],cd['cost'])
    write_json(folder/'cost_calibration.json',envelope)
    joblib.dump(model,folder/'selectors.joblib')
    selection,sd=perform('selection',13,counts['selection'],'mixture',list(ARM_SPECS),model)
    means=selection.groupby('policy').agg(completed=('completed','mean'),loss=('loss','mean'))
    comparator=means.loc[CONFIG['comparator_candidates']].sort_values(['completed','loss'],ascending=[False,True]).index[0]
    ranking=means.loc[CONFIG['certificate_candidates']].sort_values(['loss','completed'],ascending=[True,False]).index.tolist()
    write_json(folder/'model_freeze.json',{'created_unix':time.time(),'model_sha256':digest(folder/'selectors.joblib'),
       'selection_data_sha256':digest(folder/'selection.npz'),'comparator':comparator,'candidate_ranking':ranking,
       'scope':'model, cost envelope, comparator and candidate ranking fixed before certification',
       'model_input':'55 pre-query observed features only','sources':protocol['sources']})
    certificate_frame,_=perform('certification',14,counts['certification'],'mixture',list(ARM_SPECS),model)
    certificate=certify(certificate_frame,comparator,cfg['certificate']['family_delta_all_runs']/len(cfg['runs']))
    certificate['clock_condition']=cfg['main_clock']
    certificate['not_end_to_end_admission']='real compute budget, measured physical actuation, detector and real SLAM joint error assumptions require separate evidence'
    write_json(folder/'certificate.json',certificate)
    accepted=certificate['certified_policy_names']
    selected=next((name for name in ranking if name in accepted),'always_defer')
    write_json(folder/'selection_freeze.json',{'created_unix':time.time(),'selected_policy':selected,
       'certificate_sha256':digest(folder/'certificate.json'),'model_sha256':digest(folder/'selectors.joblib'),
       'comparator':comparator,'candidate_ranking':ranking,'test_generated_yet':False,
       'fallback_scope':'protected-home abstention; not an active-policy conditional-risk certificate'})
    for domain,stage in [('nominal',21),('joint_shift',22),('out_of_bounds',23)]:
        n=counts['stress'] if domain=='out_of_bounds' else counts['test_per_domain']
        perform('test_'+domain,stage,n,domain,list(ARM_SPECS),model,audit=True)
    check_source_hashes(protocol['sources'])
    saved={'run':run,'status':'complete','selected_policy':selected,'comparator':comparator,
       'protocol_sha256':digest(out/'protocol.json'),'elapsed_seconds':time.time()-start,
       'files':{p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()},
       'unique_main_parents':sum(counts[k] for k in ('train','calibration','selection','certification','stress'))+2*counts['test_per_domain']}
    write_json(done,saved)
    return saved


def summarize(out):
    out=Path(out);protocol=json.loads((out/'protocol.json').read_text());check_source_hashes(protocol['sources'])
    frames=[];registered=[]
    for run in protocol['config']['runs']:
        folder=out/f'run_{run}'
        if not (folder/'complete.json').exists():raise RuntimeError('Incomplete registered run')
        selection=json.loads((folder/'selection_freeze.json').read_text())
        for domain in ('nominal','joint_shift','out_of_bounds'):
            f=pd.read_csv(folder/('test_'+domain+'.csv'));frames.append(f)
            registered.append(f[f.policy==selection['selected_policy']].assign(selected_policy=selection['selected_policy']))
    full=pd.concat(frames,ignore_index=True);chosen=pd.concat(registered,ignore_index=True)
    def metrics(frame,keys):
        rows=[]
        for key,g in frame.groupby(keys,sort=False):
            key=key if isinstance(key,tuple) else (key,)
            n=len(g);ex=int(g.started.sum());bad=int(g.failed.sum())
            rows.append({**dict(zip(keys,key)),'n':n,'started':ex,'failed':bad,
             'failure_all':bad/n,'failure_started':bad/ex if ex else None,
             'completed':int(g.completed.sum()),'completion_rate':float(g.completed.mean()),
             'safe_abort':int((g.outcome=='safe_abort').sum()),'deferred':int((g.outcome=='deferred').sum()),
             'loss':float(g.loss.mean()),'observations_used':float(g.observations_used.mean()),
             'retries':float(g.retries.mean()),'home_wait_s':float(g.home_wait_s.mean()),
             'measured_over_budget_events':float(g.measured_over_budget_events.sum()),
             'minimum_margin':float(g.minimum_margin.min())})
        return pd.DataFrame(rows)
    full.to_csv(out/'test_outcomes.csv',index=False)
    chosen.to_csv(out/'registered_policy_outcomes.csv',index=False)
    metrics(full,['domain','policy']).to_csv(out/'pooled_metrics.csv',index=False)
    metrics(full,['run','domain','policy']).to_csv(out/'metrics_by_run.csv',index=False)
    metrics(full,['domain','case','policy']).to_csv(out/'case_metrics.csv',index=False)
    metrics(chosen,['domain','selected_policy']).to_csv(out/'registered_metrics.csv',index=False)
    contrasts=[('joint_fixed','timed_speed'),('joint_adaptive','joint_fixed'),
               ('joint_adaptive','joint_independent_map'),('wait_distance','joint_adaptive'),
               ('wait_forecast','wait_distance'),('wait_slow','wait_forecast'),
               ('wait_retry','wait_slow'),('robust_wait_retry','wait_retry'),
               ('learned_hgb','wait_retry'),('learned_gp','learned_hgb')]
    rng=np.random.default_rng(901261126);rows=[]
    for domain,g in full.groupby('domain'):
        for left,right in contrasts:
            for field in ('completed','failed','loss'):
                pivot=g.pivot(index=['run','parent'],columns='policy',values=field)
                dif=(pivot[left].astype(float)-pivot[right].astype(float))
                # Fixed fitted policies: resample parents within every registered
                # run. This interval does not cover variation over future fits.
                chunks=[v.to_numpy() for _,v in dif.groupby(level='run')]
                draws=[]
                for _ in range(protocol['config']['bootstrap_replicates']):
                    samples=[rng.choice(a,len(a),replace=True).mean() for a in chunks]
                    draws.append(np.mean(samples))
                rows.append({'domain':domain,'left':left,'right':right,'metric':field,
                    'mean_difference':float(dif.mean()),'ci95_low':float(np.quantile(draws,.025)),
                    'ci95_high':float(np.quantile(draws,.975)),
                    'scope':'paired parent bootstrap conditional on the three registered fitted policies; exploratory, no multiple-comparison correction'})
    pd.DataFrame(rows).to_csv(out/'paired_comparisons.csv',index=False)
    write_json(out/'completion.json',{'complete':True,'test_parent_count':int(full.parent.nunique()),
        'test_policy_rows':len(full),'registered_runs':protocol['config']['runs'],
        'policies':sorted(full.policy.unique()),'baseline_preservation':verify_v08()})
    return {'parents':int(full.parent.nunique()),'policy_rows':len(full)}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True)
    parser.add_argument('--workers',type=int,default=2);parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--summarize-only',action='store_true')
    args=parser.parse_args();out=Path(args.out).resolve()
    if args.summarize_only:print(json.dumps(summarize(out)));return
    protocol=freeze(out,args.smoke)
    write_json(out/'baseline_preservation.json',verify_v08())
    if args.workers==1:
        for run in protocol['config']['runs']:print(json.dumps(run_one(out,run)),flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            future=[pool.submit(run_one,str(out),run) for run in protocol['config']['runs']]
            for f in as_completed(future):
                value=f.result();print(json.dumps({'run':value['run'],'status':value['status'],'selected':value['selected_policy']}),flush=True)
    print(json.dumps(summarize(out)),flush=True)


if __name__=='__main__':main()
