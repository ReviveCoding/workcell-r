#!/usr/bin/env python3
"""Registered, paired closed-loop simulation. No hardware safety claim.

The old v0.7 experiment is immutable. This is a new controlled benchmark with
an elevated initial safe state, physical approach/dwell/return and real fallback
motion. Its rates are not a direct percentage improvement over v0.7.
"""
from __future__ import annotations
import os
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import sys
import joblib
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from risk_policy import (fit_risk,predict_risk,fit_query_values,predict_query_values,
                         fit_hazard,predict_cdf,evaluate_hazard)
from certification import certify_policy_family,choose_certified_policy,REQUIRED_ASSUMPTIONS
from runtime import PolicySpec,RuntimeConfig,evaluate_policy
from audit_checks import audit_runtime_result,verify_preserved_baselines
from pose_replay import replay_diagnostics

CONFIG={
 'version':'0.8.0-controlled-runtime',
 'seeds':[809,853,887,929,971],
 'counts':{'train':1800,'probability_calibration':800,'value':600,
           'policy_certification':2400,'test_per_domain':600,'stress':300},
 'test_domains':['nominal','joint_shift'],
 'calibration_domain_sampling':'independent Bernoulli(.5) per episode; not a fixed stratified total',
 'stress_domain':'out_of_bounds',
 'risk_threshold':.05,'query_cost':[0.,.05,.30],
 'failure_cost':20.,'defer_cost':1.,'abort_cost':1.10,
 'processed_observation_cost':.005,'guard_check_cost':.001,
 'monitor_period_s':.1,
 'nominal_command_speed':.8,'backup_speed_capability':1.6,
 'hazard_edges_s':np.linspace(0.,4.5,19).tolist(),
 'hazard_schedule':{'near_window_s':.5,'near_risk_threshold':.05,'fast_s':.05,'slow_s':.2},
 'certificate':{'alpha':.05,'delta':.01,'min_executions':30},
 'certificate_across_runs':{'registered_runs':5,'union_family_error_probability':.05,
                            'scope':'per-run .01 allocated over all policy/group tests; union bound over five registered runs'},
 'bootstrap_replicates':2000,
 'audit_test_parents_per_domain_per_run':8,
 'models':{'max_iter':70,'max_leaf_nodes':15,'learning_rate':.08,
           'min_samples_leaf':35,'l2_regularization':1.,'early_stopping':False},
 'policies':['adaptive_open_risk','adaptive_start_risk','adaptive_warning_risk',
             'adaptive_closed_risk','reinterpret_closed','fresh_closed',
             'adaptive_closed_value','adaptive_closed_hazard','always_defer'],
 'certificate_candidates':['adaptive_open_risk','adaptive_start_risk','adaptive_warning_risk',
                           'adaptive_closed_risk','reinterpret_closed','fresh_closed',
                           'adaptive_closed_value','adaptive_closed_hazard'],
 'certificate_groups':['all','nominal','joint_shift','stationary','drift','temporary_intrusion','recovery']+
                      [d+'__'+c for d in ['nominal','joint_shift'] for c in ['stationary','drift','temporary_intrusion','recovery']],
 'case_names':['stationary','drift','temporary_intrusion','recovery'],
 'scope':'synthetic bounded motion, independently generated translation pose graphs and noisy point observations; physical fallback simulation; no robot, phone or new image SLAM execution',
 'cost_scope':'dimensionless experimental loss; query lump sum plus additional distinct supervision packets and guard checks; excludes measured capture energy, initial model compute and production cost',
 'hazard_scope':'initial nominal-path first-passage forecast schedules checks; intermediate measurements affect the physical guard, not a refitted hazard model',
 'assumptions':'known domains obey declared motion/slab/measurement bounds and backup dynamics; out_of_bounds stress intentionally violates sensor/motion/actuator assumptions and is not certified',
}
SOURCE_FILES=['experiment.py','environment.py','physics.py','runtime.py','risk_policy.py',
              'certification.py','pose_replay.py','audit_checks.py']

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def plain(x):
    if isinstance(x,dict):return {str(k):plain(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [plain(v) for v in x]
    if isinstance(x,np.ndarray):return plain(x.tolist())
    if isinstance(x,(np.integer,np.bool_)):return x.item()
    if isinstance(x,(float,np.floating)):return float(x) if np.isfinite(x) else None
    return x

def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(plain(value),indent=2,ensure_ascii=False,allow_nan=False)+'\n')

def frozen_protocol(out,smoke=False):
    from environment import ENVIRONMENT_CONFIG
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    content={'config':CONFIG,'environment':ENVIRONMENT_CONFIG,'runtime':asdict(config_for('nominal')),
             'sources':{n:digest(ROOT/n) for n in SOURCE_FILES},
             'old_manifest_sha256':digest(ROOT.parent/'workcell_r_v07/MANIFEST.json'),
             'smoke':bool(smoke),'created_unix':time.time()}
    p=out/'protocol.json'
    if p.exists():
        old=json.loads(p.read_text())
        for k in ('config','environment','runtime','sources','old_manifest_sha256','smoke'):
            if old[k]!=content[k]:raise RuntimeError('Frozen protocol/source mismatch; use an explicitly separate study.')
        return old
    write_json(p,content);return content

def check_frozen(out):
    p=json.loads((Path(out)/'protocol.json').read_text())
    for n,h in p['sources'].items():
        if digest(ROOT/n)!=h:raise RuntimeError('Source changed during registered experiment: '+n)

def make_data(n,seed,stage,domain,with_observations=False):
    from environment import generate_episode
    base=seed*100000+stage*10000
    source_rng=np.random.default_rng(np.random.SeedSequence([seed,stage,44011229]))
    domains=np.where(source_rng.random(n)<.5,'nominal','joint_shift') if domain=='mixture' else np.repeat(domain,n)
    episodes=[generate_episode(base+i,str(domains[i]),with_observations=with_observations) for i in range(n)]
    data={
       'episode_seed':np.array([e.seed for e in episodes],np.int64),
       'case':np.array([e.case for e in episodes],np.int8),'domain':np.array(domains),
       'pre':np.stack([e.pre_features for e in episodes]),
       'post':np.stack([e.post_features for e in episodes]),
       'failed':np.stack([e.nominal_failure for e in episodes]),
       'minimum':np.stack([e.nominal_minimum for e in episodes]),
       'hit_time':np.stack([e.nominal_hit_time for e in episodes]),
       'censor_time':np.stack([e.nominal_censor_time for e in episodes]),
       'starts':np.stack([e.query_starts for e in episodes]),
       'dwell':np.array([e.dwell for e in episodes]),
    }
    return episodes,data

def loss_of(result,action):
    q=0. if action==3 else CONFIG['query_cost'][action]
    state={'failed':CONFIG['failure_cost'],'deferred':CONFIG['defer_cost'],
           'safe_abort':CONFIG['abort_cost'],'completed':0.}[result['outcome']]
    return q+state+CONFIG['processed_observation_cost']*result['observations_used']+CONFIG['guard_check_cost']*result['guard_checks']

def config_for(domain):
    if domain=='out_of_bounds':
        return RuntimeConfig(nominal_vmax=CONFIG['nominal_command_speed'],actual_control_delay_s=.10,actual_retreat_amax=4.)
    return RuntimeConfig(nominal_vmax=CONFIG['nominal_command_speed'])

def run_runtime(e,action,spec,allow=True,interval_fn=None):
    a=min(action,2)
    result=evaluate_policy(e.obstacle,e.observations_for_action(a),float(e.query_starts[a]),
                           e.dwell,spec,config_for(e.domain),allow_start=allow and action<3,
                           interval_fn=interval_fn)
    return result

def cadence_callback(cdf,start):
    edges=np.array(CONFIG['hazard_edges_s']);values=np.r_[0.,cdf]
    cfg=CONFIG['hazard_schedule']
    def schedule(now,observation,nominal):
        elapsed=max(0.,now-start)
        current=float(np.interp(elapsed,edges,values))
        later=float(np.interp(elapsed+cfg['near_window_s'],edges,values))
        conditional=max(0.,later-current)/max(1e-8,1.-current)
        return cfg['fast_s'] if conditional>=cfg['near_risk_threshold'] else cfg['slow_s']
    return schedule

def evaluate_family(episodes,data,risk,open_critic,closed_critic,hazard,seed,split,audit=False):
    p=predict_risk(risk,data['post'])
    q=np.array(CONFIG['query_cost'])
    values_open=np.column_stack([predict_query_values(open_critic,data['pre'],lower=q,upper=q+20),np.ones(len(episodes))])
    values_closed=np.column_stack([predict_query_values(closed_critic,data['pre'],lower=q,upper=q+21),np.ones(len(episodes))])
    chosen_open=values_open.argmin(axis=1);chosen_closed=values_closed.argmin(axis=1)
    cdf=predict_cdf(hazard,data['post'].reshape(-1,data['post'].shape[-1])).reshape(len(episodes),3,-1)
    all_rows=[];audit_rows=[];trace_rows=[]
    for i,e in enumerate(episodes):
        a=int(chosen_open[i]);a_closed=int(chosen_closed[i])
        allowed=a<3 and p[i,min(a,2)]<=CONFIG['risk_threshold']
        specs=[
          ('adaptive_open_risk',a,PolicySpec('adaptive_open_risk'),allowed,None),
          ('adaptive_start_risk',a,PolicySpec('adaptive_start_risk',start_guard=True),allowed,None),
          ('adaptive_warning_risk',a,PolicySpec('adaptive_warning_risk',start_guard=True,monitor=True,warning_only=True),allowed,None),
          ('adaptive_closed_risk',a,PolicySpec('adaptive_closed_risk',start_guard=True,monitor=True),allowed,None),
          ('reinterpret_closed',1,PolicySpec('reinterpret_closed',start_guard=True,monitor=True),True,None),
          ('fresh_closed',2,PolicySpec('fresh_closed',start_guard=True,monitor=True),True,None),
          ('adaptive_closed_value',a_closed,PolicySpec('adaptive_closed_value',start_guard=True,monitor=True),a_closed<3,None),
          ('adaptive_closed_hazard',a_closed,PolicySpec('adaptive_closed_hazard',start_guard=True,monitor=True),a_closed<3,
             cadence_callback(cdf[i,min(a_closed,2)],float(e.query_starts[min(a_closed,2)]))),
          ('always_defer',3,PolicySpec('always_defer'),False,None),
        ]
        cache={}
        for name,act,spec,allow,schedule in specs:
            key=(act,spec.start_guard,spec.monitor,spec.warning_only,bool(allow),schedule is not None)
            if key in cache:result={**cache[key],'policy':name}
            else:
                result=run_runtime(e,act,spec,allow,schedule);cache[key]=result
            row={'seed':seed,'split':split,'parent':int(e.seed),'domain':e.domain,'case':int(e.case),
                 'policy':name,'action':act,'predicted_risk':None if act==3 else float(p[i,act]),
                 'outcome':result['outcome'],'started':result['started'],'failed':result['failed'],
                 'aborted':result['aborted'],'minimum_margin':result['minimum_margin'],
                 'first_violation':result['first_violation'],'first_warning':result['first_warning'],
                 'warning_lead_s':result['warning_lead_s'],'guard_checks':result['guard_checks'],
                 'monitor_checks':result['monitor_checks'],'observations_used':result['observations_used'],
                 'abort_at':result['abort_at'],'applied_at':result['applied_at'],
                 'returned_home_at':result['returned_home_at'],'task_end':result['task_end'],
                 'nominal_failed':result['nominal_failed'],'trigger_reason':result['trigger_reason'],
                 'query_cost':0. if act==3 else CONFIG['query_cost'][act],
                 'loss':loss_of(result,act)}
            all_rows.append(row)
            if audit and i<CONFIG['audit_test_parents_per_domain_per_run']:
                chk=audit_runtime_result(result,e.obstacle,e.observations_for_action(min(act,2)),config_for(e.domain))
                audit_rows.append({'seed':seed,'split':split,'parent':int(e.seed),'policy':name,**chk})
                trace_rows.append({'seed':seed,'split':split,'parent':int(e.seed),'policy':name,
                                   'trace':result['trace'],'distinct_used_capture_ids':result['distinct_used_capture_ids'],
                                   'robot_knots':result['robot_trajectory'].knots,
                                   'robot_positions':result['robot_trajectory'].positions,
                                   'robot_velocities':result['robot_trajectory'].velocities,
                                   'robot_accelerations':result['robot_trajectory'].accelerations})
    extras={'probability':p,'value_open':values_open,'value_closed':values_closed,
            'selected_open':chosen_open,'selected_closed':chosen_closed,'hazard_cdf':cdf}
    return pd.DataFrame(all_rows),extras,audit_rows,trace_rows

def summarize(frame):
    output=[]
    for keys,g in frame.groupby(['seed','split','domain','policy'],sort=False):
        started=g.started.astype(bool);failed=g.failed.astype(bool)
        row=dict(zip(['seed','split','domain','policy'],keys));n=len(g);ex=int(started.sum())
        row.update(n=n,n_started=ex,n_failed=int(failed.sum()),n_failed_started=int((failed&started).sum()),
                   failure_all=float(failed.mean()),failure_started=float((failed&started).sum()/ex) if ex else None,
                   completed=float((g.outcome=='completed').mean()),safe_abort=float((g.outcome=='safe_abort').mean()),
                   deferred=float((g.outcome=='deferred').mean()),loss=float(g.loss.mean()),
                   observations_used=float(g.observations_used.mean()),guard_checks=float(g.guard_checks.mean()),
                   query_cost=float(g.query_cost.mean()),fresh_rate=float((g.action==2).mean()),
                   minimum_margin=float(g.minimum_margin.min()))
        output.append(row)
    return pd.DataFrame(output)

def certificate_from_frame(frame):
    names=CONFIG['certificate_candidates']
    parent=frame.drop_duplicates('parent').set_index('parent').sort_index()
    ex=frame.pivot(index='parent',columns='policy',values='started').reindex(index=parent.index,columns=names).to_numpy(bool)
    failed=frame.pivot(index='parent',columns='policy',values='failed').reindex(index=parent.index,columns=names).to_numpy(bool)
    groups={'all':np.ones(len(parent),bool)}
    groups.update({s:(parent.domain.to_numpy()==s) for s in ['nominal','joint_shift']})
    groups.update({s:(parent['case'].to_numpy()==i) for i,s in enumerate(CONFIG['case_names'])})
    groups.update({d+'__'+s:((parent.domain.to_numpy()==d)&(parent['case'].to_numpy()==i))
                   for d in ['nominal','joint_shift'] for i,s in enumerate(CONFIG['case_names'])})
    result=certify_policy_family(ex,failed,groups,names,parent.index.to_numpy(),
                  **CONFIG['certificate'],assumptions={key:True for key in REQUIRED_ASSUMPTIONS})
    utility=(-frame.groupby('policy').loss.mean()).to_dict()
    result['selected_policy']=choose_certified_policy(result,utility)
    result['utility_negative_loss']=utility
    result['sampling_explanation']='Each parent independently draws its domain, path, map edge noise and sensor noise from the fixed known-source mixture; query arms share one parent and count once per policy.'
    return result

def save_data(path,data,extra=None):np.savez_compressed(path,**data,**(extra or {}))

def stage_note(seed,stage,started):
    print(json.dumps({'seed':seed,'stage':stage,'elapsed_s':round(time.perf_counter()-started,2)}),flush=True)

def run_seed(seed,out,smoke=False):
    out=Path(out);dest=out/f'run_{seed}'
    if (dest/'complete.json').exists():
        check_frozen(out)
        return {'seed':seed,'status':'already_complete'}
    if dest.exists() and any(dest.iterdir()):raise RuntimeError('Incomplete run must be inspected; refusing silent overwrite: '+str(dest))
    dest.mkdir(parents=True,exist_ok=True);check_frozen(out)
    begin=time.perf_counter();counts=dict(CONFIG['counts'])
    if smoke:counts={k:(40 if k not in ('train','test_per_domain','stress') else (120 if k=='train' else 12)) for k in counts}
    _,train=make_data(counts['train'],seed,0,'nominal')
    _,cal=make_data(counts['probability_calibration'],seed,1,'mixture')
    stage_note(seed,'risk_data_ready',begin)
    risk=fit_risk(train['post'],train['failed'],cal['post'],cal['failed'],seed,CONFIG['models'],
                  train_ids=train['episode_seed'],calibration_ids=cal['episode_seed'])
    hazard=fit_hazard(train['post'].reshape(-1,train['post'].shape[-1]),train['hit_time'].ravel(),
                      train['censor_time'].ravel(),CONFIG['hazard_edges_s'],seed,CONFIG['models'])
    save_data(dest/'train.npz',train);save_data(dest/'probability_calibration.npz',cal)
    value_episodes,value=make_data(counts['value'],seed,2,'mixture',True)
    p=predict_risk(risk,value['post']);ex=p<=CONFIG['risk_threshold']
    q=np.array(CONFIG['query_cost'])
    open_cost=q[None,:]+CONFIG['failure_cost']*ex*value['failed']+CONFIG['defer_cost']*(~ex)
    closed_cost=np.empty_like(open_cost);value_rows=[]
    for i,e in enumerate(value_episodes):
        for a in range(3):
            result=run_runtime(e,a,PolicySpec('value_counterfactual',start_guard=True,monitor=True))
            closed_cost[i,a]=loss_of(result,a)
            value_rows.append({'parent':e.seed,'action':a,'outcome':result['outcome'],
                               'started':result['started'],'failed':result['failed'],
                               'observations_used':result['observations_used'],
                               'guard_checks':result['guard_checks'],'loss':closed_cost[i,a]})
    open_critic=fit_query_values(value['pre'],open_cost,seed,CONFIG['models'])
    closed_critic=fit_query_values(value['pre'],closed_cost,seed+1,CONFIG['models'])
    save_data(dest/'value.npz',value,{'probability':p,'open_cost':open_cost,'closed_cost':closed_cost})
    pd.DataFrame(value_rows).to_csv(dest/'value_outcomes.csv',index=False)
    joblib.dump({'risk':risk,'hazard':hazard,'open_critic':open_critic,'closed_critic':closed_critic},dest/'models.joblib')
    del value_episodes
    stage_note(seed,'models_frozen',begin)
    model_hash=digest(dest/'models.joblib');write_json(dest/'model_freeze.json',{'sha256':model_hash,'before_policy_certification':True})
    cert_episodes,cert_data=make_data(counts['policy_certification'],seed,3,'mixture',True)
    cert_frame,extra,_,_=evaluate_family(cert_episodes,cert_data,risk,open_critic,closed_critic,hazard,seed,'policy_certification')
    cert_frame.to_csv(dest/'policy_certification_outcomes.csv',index=False)
    save_data(dest/'policy_certification.npz',cert_data,extra)
    certificate=certificate_from_frame(cert_frame);write_json(dest/'policy_certificate.json',certificate)
    certificate_hash=digest(dest/'policy_certificate.json')
    write_json(dest/'selection_freeze.json',{'certificate_sha256':certificate_hash,
                   'selected_policy':certificate['selected_policy'],'before_any_test_generation':True})
    del cert_episodes
    stage_note(seed,'policy_certification_frozen',begin)
    summaries=[summarize(cert_frame)];all_audits=[];all_traces=[];hazard_metrics=[];environment_audits=[]
    for j,domain in enumerate(['nominal','joint_shift','out_of_bounds']):
        check_frozen(out)
        assert digest(dest/'models.joblib')==model_hash
        assert digest(dest/'policy_certificate.json')==certificate_hash
        n=counts['stress'] if domain=='out_of_bounds' else counts['test_per_domain']
        episodes,data=make_data(n,seed,5+j,domain,True)
        frame,extra,audits,traces=evaluate_family(episodes,data,risk,open_critic,closed_critic,hazard,seed,domain,True)
        frame.to_csv(dest/f'outcomes_{domain}.csv',index=False);save_data(dest/f'test_{domain}.npz',data,extra)
        summaries.append(summarize(frame));all_audits.extend(audits);all_traces.extend(traces)
        hm=evaluate_hazard(hazard,data['post'].reshape(-1,data['post'].shape[-1]),data['hit_time'].ravel(),data['censor_time'].ravel())
        hazard_metrics.append({'domain':domain,**hm})
        environment_audits.append({'domain':domain,'parents':[{'seed':e.seed,'map':e.map_diagnostics,
                         'sensor':e.sensor_diagnostics,'motion':e.motion_diagnostics} for e in episodes]})
        del episodes
        stage_note(seed,'test_'+domain+'_complete',begin)
    pd.concat(summaries,ignore_index=True).to_csv(dest/'summary.csv',index=False)
    write_json(dest/'independent_runtime_audit.json',all_audits)
    write_json(dest/'audited_traces.json',all_traces)
    write_json(dest/'hazard_metrics.json',hazard_metrics)
    write_json(dest/'environment_audits.json',environment_audits)
    check_frozen(out);assert digest(dest/'models.joblib')==model_hash
    write_json(dest/'complete.json',{'seed':seed,'elapsed_s':time.perf_counter()-begin,
                  'model_sha256':model_hash,'selected_policy':certificate['selected_policy'],
                  'counts':counts,'source_frozen':True,'audit_count':len(all_audits)})
    stage_note(seed,'complete',begin)
    return {'seed':seed,'status':'complete','elapsed_s':time.perf_counter()-begin}

def aggregate(out):
    out=Path(out);frames=[];summaries=[];cert=[]
    for p in sorted(out.glob('run_*/complete.json')):
        d=p.parent;summaries.append(pd.read_csv(d/'summary.csv'))
        cert.append({'seed':json.loads(p.read_text())['seed'],**json.loads((d/'policy_certificate.json').read_text())})
        for domain in ['nominal','joint_shift','out_of_bounds']:
            frames.append(pd.read_csv(d/f'outcomes_{domain}.csv'))
    if not frames:return
    summary=pd.concat(summaries,ignore_index=True);summary.to_csv(out/'metrics_by_run.csv',index=False)
    raw=pd.concat(frames,ignore_index=True);pooled=raw.copy();pooled['seed']=0
    summarize(pooled).to_csv(out/'pooled_metrics.csv',index=False)
    slices=[]
    for (dom,pol,case),g in raw.groupby(['domain','policy','case']):
        ex=g.started.astype(bool);bad=g.failed.astype(bool)
        slices.append({'domain':dom,'policy':pol,'case':CONFIG['case_names'][int(case)],'n':len(g),
          'n_started':int(ex.sum()),'n_failed':int(bad.sum()),'n_failed_started':int((bad&ex).sum()),
          'failure_started':float((bad&ex).sum()/ex.sum()) if ex.any() else None,
          'completed':float((g.outcome=='completed').mean()),'safe_abort':float((g.outcome=='safe_abort').mean()),
          'deferred':float((g.outcome=='deferred').mean()),'loss':float(g.loss.mean())})
    pd.DataFrame(slices).to_csv(out/'case_metrics.csv',index=False)
    selected_rows=[]
    for c in cert:
        selected=c['selected_policy']
        if selected is not None:
            g=raw[(raw.seed==c['seed'])&(raw.policy==selected)].copy()
            g['selected_candidate']=selected;g['policy']='registered_selection';selected_rows.append(g)
    if selected_rows:
        selected_frame=pd.concat(selected_rows,ignore_index=True)
        selected_frame.to_csv(out/'registered_selection_outcomes.csv',index=False)
        summarize(selected_frame).to_csv(out/'registered_selection_by_run.csv',index=False)
        selected_frame['seed']=0;summarize(selected_frame).to_csv(out/'registered_selection_pooled.csv',index=False)
    pairs=[('adaptive_closed_risk','adaptive_open_risk'),('adaptive_warning_risk','adaptive_start_risk'),
           ('adaptive_closed_value','reinterpret_closed'),('adaptive_closed_value','fresh_closed'),
           ('adaptive_closed_hazard','adaptive_closed_value')]
    rng=np.random.default_rng(440991);comparisons=[]
    for domain in ['nominal','joint_shift','out_of_bounds']:
        d=raw[raw.domain==domain]
        for left,right in pairs:
            for metric in ['loss','completed','failed','observations_used']:
                values=[]
                for seed,g in d.groupby('seed'):
                    if metric=='completed':g=g.assign(completed=(g.outcome=='completed').astype(float))
                    w=g.pivot(index='parent',columns='policy',values=metric)
                    values.append(w[left].astype(float).to_numpy()-w[right].astype(float).to_numpy())
                estimate=float(np.mean(np.concatenate(values)));boot=[]
                for _ in range(CONFIG['bootstrap_replicates']):
                    chosen=rng.integers(0,len(values),len(values));means=[]
                    for k in chosen:
                        a=values[k];means.append(float(a[rng.integers(0,len(a),len(a))].mean()))
                    boot.append(np.mean(means))
                lo,hi=np.quantile(boot,[.025,.975])
                comparisons.append({'domain':domain,'left':left,'right':right,'metric':metric,
                                    'difference':estimate,'ci95_low':lo,'ci95_high':hi,
                                    'method':'paired parent bootstrap within resampled independent model runs; exploratory intervals without multiplicity adjustment'})
    pd.DataFrame(comparisons).to_csv(out/'paired_comparisons.csv',index=False)
    write_json(out/'certificates_summary.json',[{'seed':c['seed'],'certified':c['certified_policy_names'],'selected':c['selected_policy']} for c in cert])
    write_json(out/'preservation_audit.json',verify_preserved_baselines(ROOT.parent))
    write_json(out/'real_vo_causal_adapter.json',replay_diagnostics(ROOT.parent/'workcell_r_v07/results/rgbd_v07/estimated_trajectory.npz',ROOT.parent/'workcell_r_v07/results/rgbd_v07/tracking_log.csv'))
    check_frozen(out)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,default=ROOT/'results/locked_v08')
    ap.add_argument('--smoke',action='store_true');ap.add_argument('--workers',type=int,default=2)
    ap.add_argument('--aggregate-only',action='store_true');args=ap.parse_args()
    if args.aggregate_only:aggregate(args.output);return
    frozen_protocol(args.output,args.smoke)
    seeds=[509] if args.smoke else CONFIG['seeds']
    if args.workers==1:
        for seed in seeds:run_seed(seed,args.output,args.smoke)
    else:
        with ProcessPoolExecutor(max_workers=min(args.workers,len(seeds))) as pool:
            jobs=[pool.submit(run_seed,seed,args.output,args.smoke) for seed in seeds]
            for f in as_completed(jobs):print(json.dumps(f.result()),flush=True)
    aggregate(args.output)

if __name__=='__main__':main()
