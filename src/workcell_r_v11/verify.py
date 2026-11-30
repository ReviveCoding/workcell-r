"""Read-only audit of a frozen v11 study with separately rebuilt geometry.

This verifier never changes a fitted policy, calibration, study result, or
baseline. Polynomial trajectory scoring is an independent implementation.
Certificate replay deliberately reuses the registered statistical formulas
and is labelled as reproducibility, not an independent statistical proof.
"""
from __future__ import annotations
import os
for _name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(_name,'1')
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import time
import joblib
import numpy as np
import pandas as pd

from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v08.audit_checks import independent_clearance
from workcell_r_v10.selection import coverage_report
from .selection import METHODS, paired_coverage_report
from .study import parent_seed, episode_items, make_config, observations, certificate

ROOT=Path(__file__).resolve().parent
LOADED_VERIFIER_SHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
STAGES=(('train',21,'train','mixture'),('selection',22,'selection','mixture'),
    ('calibration',23,'calibration','mixture'),('certification',24,'certification','mixture'),
    ('test_nominal',25,'test_per_domain','nominal'),('test_joint_shift',26,'test_per_domain','joint_shift'),
    ('test_out_of_bounds',27,'stress','out_of_bounds'))


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def plain(value):
    if isinstance(value,dict):return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [plain(v) for v in value]
    if isinstance(value,np.ndarray):return plain(value.tolist())
    if isinstance(value,(np.integer,np.bool_)):return value.item()
    if isinstance(value,(float,np.floating)):return float(value) if np.isfinite(value) else None
    if isinstance(value,Path):return str(value)
    return value


class Audit:
    def __init__(self):
        self.checks=Counter();self.failures=[];self.maxima={}

    def check(self,condition,group,detail,units=None):
        values=np.asarray(condition,bool)
        self.checks[group]+=int(values.size if units is None else units)
        if not bool(values.all()):
            self.failures.append({'group':group,'detail':str(detail),'failed_units':int((~values).sum())})
        return bool(values.all())

    def numeric(self,actual,expected,group,detail,tol=1e-10):
        aa=np.asarray(actual,dtype=float);bb=np.asarray(expected,dtype=float)
        if aa.shape!=bb.shape:
            return self.check(False,group,str(detail)+' shape mismatch')
        same_missing=np.isnan(aa)&np.isnan(bb)
        finite=np.isfinite(aa)&np.isfinite(bb)
        diff=np.where(finite,np.abs(aa-bb),0.)
        equal_inf=(np.isinf(aa)&np.isinf(bb)&(np.sign(aa)==np.sign(bb)))
        self.maxima[group]=max(self.maxima.get(group,0.),float(diff.max(initial=0.)))
        return self.check(same_missing|equal_inf|(finite&(diff<=tol)),group,detail)

    def nested(self,actual,expected,group,path='',tol=1e-10):
        if isinstance(expected,dict):
            if not self.check(isinstance(actual,dict) and set(actual)==set(expected),group,path+' keys'):return
            for k,v in expected.items():self.nested(actual[k],v,group,path+'/'+str(k),tol)
        elif isinstance(expected,(list,tuple)):
            if not self.check(isinstance(actual,(list,tuple)) and len(actual)==len(expected),group,path+' length'):return
            for i,v in enumerate(expected):self.nested(actual[i],v,group,path+'/'+str(i),tol)
        elif isinstance(expected,(float,np.floating)):
            self.numeric(actual,expected,group,path,tol)
        else:self.check(actual==expected,group,path)

    def merge(self,other):
        self.checks.update(other['checks_by_group']);self.failures.extend(other['failures'])
        for k,v in other['max_absolute_differences'].items():self.maxima[k]=max(self.maxima.get(k,0.),v)

    def report(self):
        return {'status':'PASS' if not self.failures else 'FAIL','checks':sum(self.checks.values()),
            'checks_by_group':dict(self.checks),'failures':self.failures,
            'max_absolute_differences':self.maxima}


def _frame(path):
    return pd.read_csv(path,dtype={'parent':'int64'})


def _data(path):
    with np.load(path,allow_pickle=False) as d:return {k:d[k].copy() for k in d.files}


def _model_calibration(audit,paired,absolute,data,saved):
    parents=tuple(map(str,data['parent']));x=data['pre'];y=data['cost'];k=y.shape[1];row=np.arange(len(x))
    for method in METHODS:
        pred=paired.predict(x,method);active=pred['action']<k
        actual=np.column_stack((y,np.ones(len(x))))[row,pred['action']]
        residual=actual-pred['cost'][row,pred['action']]
        chosen=residual[active];info=saved[method];coverage=info['coverage']
        rank=int(np.ceil((len(chosen)+1)*coverage))
        q=float(np.sort(chosen)[rank-1]) if rank<=len(chosen) else 21.
        mr=int(np.ceil((len(x)+1)*coverage));mq=float(np.sort(residual)[mr-1]) if mr<=len(x) else 21.
        audit.check(tuple(info['parent_ids'])==parents,'calibration_identity',method)
        audit.check(info['n_nondefer']==int(active.sum()),'calibration_count',method)
        audit.check(info['finite_sample_rank']==rank,'calibration_rank',method)
        audit.check(info['vacuous']==(rank>len(chosen)),'calibration_vacuous',method)
        audit.numeric(info['additive_quantile'],q,'calibration_quantile',method)
        audit.numeric(info['marginal_quantile'],mq,'calibration_quantile',method+' marginal')
        audit.check(info['fingerprint']==paired.policy_fingerprint(method),'calibration_fingerprint',method)
        audit.check(info['policy_changed'] is False,'calibration_no_policy_change',method)
        audit.nested(plain(paired.calibrations[method]),info,'saved_model_calibration',method)
    for method in ('hgb','gp'):
        pred=absolute.predict(x,method=method);action=pred[method+'_action'];active=action<k
        idx=np.flatnonzero(active);mu=pred[method+'_mean']
        scale=np.maximum(pred['gp_std'],.05) if method=='gp' else np.ones_like(mu)
        score=(y[idx,action[active]]-mu[idx,action[active]])/scale[idx,action[active]]
        info=saved[method];rank=int(np.ceil((len(score)+1)*info['coverage_target']))
        q=float(np.sort(score)[rank-1]) if rank<=len(score) else None
        audit.check(tuple(info['parent_ids'])==parents,'calibration_identity',method)
        audit.check(info['n_selected_configurations']==len(idx),'calibration_count',method)
        audit.check(info['rank']==rank,'calibration_rank',method)
        audit.check(info['vacuous']==(q is None),'calibration_vacuous',method)
        if q is None:audit.check(info['q'] is None,'calibration_quantile',method)
        else:audit.numeric(info['q'],q,'calibration_quantile',method)
        audit.check(info['policy_fingerprint']==absolute.policy_fingerprint(method),'calibration_fingerprint',method)
        audit.check(info['used_to_change_policy'] is False,'calibration_no_policy_change',method)
        audit.nested(plain(absolute.selected_calibrations[method]),info,'saved_model_calibration',method)


def _stage_rows(audit,frame,data,protocol,run,name,stage_id,count,domain,paired,absolute):
    core=list(protocol['config']['core_arms']);is_test=name.startswith('test_')
    physical=list(protocol['specs']) if is_test else core
    has_selection=name not in ('train','selection')
    selected=['selected_'+m for m in METHODS]+['absolute_hgb','absolute_gp'] if has_selection else []
    policies=physical+['always_defer']+selected
    parents=data['parent'];n=len(parents)
    audit.check(n==count,'stage_parent_count',f'{run}/{name}')
    audit.check(len(set(map(int,parents)))==n,'stage_parent_unique',f'{run}/{name}')
    audit.check(not frame.duplicated(['parent','policy']).any(),'row_unique',f'{run}/{name}')
    audit.check(len(frame)==n*len(policies),'stage_row_count',f'{run}/{name}')
    audit.check(set(frame.policy)==set(policies),'policy_catalog',f'{run}/{name}')
    audit.check(set(frame.parent)==set(parents),'row_parent_identity',f'{run}/{name}')
    audit.check((frame.run==run).all()&(frame.stage==name).all(),'row_stage_identity',f'{run}/{name}')
    counts=frame.groupby('parent').size().reindex(parents).to_numpy()
    audit.check(counts==len(policies),'parent_policy_count',f'{run}/{name}')
    expected=np.array([parent_seed(run,stage_id,i,protocol['config']['seed_namespace']) for i in range(n)],np.int64)
    audit.check(parents==expected,'registered_seed_identity',f'{run}/{name}')
    truth_features=[];domains=[];cases=[];path_digests=[]
    for e in episode_items(run,stage_id,n,domain,protocol['config']['seed_namespace']):
        truth_features.append(e.pre_features);domains.append(e.domain);cases.append(e.case)
        h=hashlib.sha256()
        for v in (e.obstacle.knots,e.obstacle.positions,e.obstacle.velocities,e.obstacle.accelerations):h.update(v.tobytes())
        path_digests.append(h.hexdigest())
    audit.numeric(data['pre'],np.asarray(truth_features),'causal_feature_reconstruction',f'{run}/{name}')
    identity=frame.drop_duplicates('parent').set_index('parent').reindex(parents)
    audit.check(identity.domain.to_numpy()==np.array(domains),'generated_domain_identity',f'{run}/{name}')
    audit.check(identity['case'].to_numpy()==np.array(cases),'generated_case_identity',f'{run}/{name}')
    audit.check(identity.obstacle_path_sha256.to_numpy()==np.array(path_digests),'truth_path_fingerprint',f'{run}/{name}')
    audit.check(frame.outcome.isin(['completed','deferred','safe_abort','failed']).to_numpy(),'valid_outcomes',f'{run}/{name}')
    audit.check(frame.completed.to_numpy()==(frame.outcome=='completed').to_numpy(),'completion_label',f'{run}/{name}')
    audit.check(frame.failed.to_numpy()==(frame.outcome=='failed').to_numpy(),'failure_label',f'{run}/{name}')
    audit.check(frame.started.to_numpy()==(frame.outcome!='deferred').to_numpy(),'start_label',f'{run}/{name}')
    for field,cap in (('observations_used',104),('guard_checks',64)):
        values=frame[field].to_numpy(float)
        audit.check(np.isfinite(values)&(values>=0)&(values<=cap)&(values==np.floor(values)),
            'loss_count_support',f'{run}/{name}/{field}')
    terminal=frame.outcome.map(dict(completed=0.,deferred=1.,safe_abort=1.1,failed=20.)).to_numpy()
    observation=.005*frame.observations_used.to_numpy();guard=.001*frame.guard_checks.to_numpy()
    audit.numeric(frame.terminal_loss,terminal,'loss_arithmetic',f'{run}/{name}/terminal')
    audit.numeric(frame.observation_loss,observation,'loss_arithmetic',f'{run}/{name}/observations')
    audit.numeric(frame.guard_loss,guard,'loss_arithmetic',f'{run}/{name}/guards')
    audit.numeric(frame.loss,terminal+observation+guard,'loss_arithmetic',f'{run}/{name}/total')
    audit.check((frame.loss>=0)&(frame.loss<=21),'loss_support',f'{run}/{name}')
    for field,array in (('loss','cost'),('completed','completed'),('outcome','outcome'),
                         ('observations_used','observations'),('guard_checks','guards')):
        table=frame.pivot(index='parent',columns='policy',values=field).reindex(index=parents,columns=core).to_numpy()
        if field=='outcome':audit.check(table==data[array],'npz_csv_consistency',f'{run}/{name}/{field}')
        else:audit.numeric(table,data[array],'npz_csv_consistency',f'{run}/{name}/{field}')
    audit.check(list(data['timing_arms'])==physical,'timing_arm_catalog',f'{run}/{name}')
    timing=pd.DataFrame({'parent':data['timing_parent'],'arm':data['timing_arm'],'at':data['timing_at'],
        'seconds':data['timing_seconds'],'stage':data['timing_stage']})
    audit.check(np.isin(timing.parent,parents),'timing_parent_identity',f'{run}/{name}')
    audit.check(np.isfinite(timing.seconds)&(timing.seconds>=0),'timing_values',f'{run}/{name}')
    grouped=timing.groupby(['parent','arm'],sort=False)
    timing_stats=grouped.seconds.agg(['count','sum','max'])
    table=frame.set_index(['parent','policy'])
    for j,arm in enumerate(physical):
        ix=pd.MultiIndex.from_arrays([parents,np.full(n,j)])
        stats=timing_stats.reindex(ix,fill_value=0.)
        actual=table.reindex(pd.MultiIndex.from_arrays([parents,np.full(n,arm)]))
        audit.numeric(actual.guard_checks.to_numpy(),stats['count'].to_numpy(),'timing_guard_count',f'{run}/{name}/{arm}')
        audit.numeric(actual.compute_seconds_sum.to_numpy(),stats['sum'].to_numpy(),'timing_sum',f'{run}/{name}/{arm}')
        audit.numeric(actual.reserved_compute_seconds.to_numpy(),.02*stats['count'].to_numpy(),'reserved_clock',f'{run}/{name}/{arm}')
    if has_selection:
        for method in METHODS:
            pred=paired.predict(data['pre'],method);action=pred['action'];policy='selected_'+method
            selected_name=np.array([*core,'defer'],object)[action]
            rows=frame[frame.policy==policy].set_index('parent').reindex(parents)
            audit.check(rows.selected_configuration.to_numpy()==selected_name,'selected_actions_recomputed',f'{run}/{name}/{policy}')
            audit.check(rows.selector_override.to_numpy()==pred['override'],'selector_override_label',f'{run}/{name}/{policy}')
        for method in ('hgb','gp'):
            pred=absolute.predict(data['pre'],method=method);action=pred[method+'_action'];policy='absolute_'+method
            selected_name=np.array([*core,'defer'],object)[action]
            rows=frame[frame.policy==policy].set_index('parent').reindex(parents)
            audit.check(rows.selected_configuration.to_numpy()==selected_name,'selected_actions_recomputed',f'{run}/{name}/{policy}')
        semantic_fields=['outcome','started','failed','completed','loss','minimum_margin','first_violation',
            'observations_used','guard_checks','attempts','actual_reapproaches','task_end','actual_start']
        for policy in selected:
            rows=frame[frame.policy==policy].set_index('parent').reindex(parents)
            chosen=np.where(rows.selected_configuration=='defer','always_defer',rows.selected_configuration)
            reference=table.reindex(pd.MultiIndex.from_arrays([parents,chosen]))
            for field in semantic_fields:
                x=rows[field].to_numpy();y=reference[field].to_numpy()
                if field=='outcome':audit.check(x==y,'selected_outcome_consistency',f'{run}/{name}/{policy}/{field}')
                else:audit.numeric(x,y,'selected_outcome_consistency',f'{run}/{name}/{policy}/{field}')


def _extend_independent(trajectory,end):
    if trajectory.knots[-1]>=end-1e-12:return trajectory
    dt=end-trajectory.knots[-1]
    p=trajectory.positions[-1]+dt*trajectory.velocities[-1]
    return PiecewiseTrajectory(np.r_[trajectory.knots,end],np.vstack((trajectory.positions,p)),
        np.vstack((trajectory.velocities,trajectory.velocities[-1])),np.vstack((trajectory.accelerations,[0.,0.,0.])))


def _dwell_check(robot,task_end,home,dwell):
    # Find the last physical departure from a stopped protected-home position.
    departures=[]
    for i,t in enumerate(robot.knots[:-1]):
        if t>=task_end:break
        if (np.linalg.norm(robot.positions[i]-[0,0,home])<1e-8
                and np.linalg.norm(robot.velocities[i])<1e-8 and robot.accelerations[i,2]<-1e-8):
            departures.append(float(t))
    if not departures:return False,0.,None
    start=max(departures);longest=0.;current=0.;previous_end=None
    for i,(left,right) in enumerate(zip(robot.knots[:-1],robot.knots[1:])):
        lo=max(left,start);hi=min(right,task_end)
        if hi<=lo:continue
        p,v,a=robot.state(float((lo+hi)/2))
        at_work=np.linalg.norm(p)<1e-8 and np.linalg.norm(v)<1e-8 and np.linalg.norm(a)<1e-8
        if at_work:
            current=(current if previous_end is not None and abs(lo-previous_end)<1e-10 else 0.)+(hi-lo)
            longest=max(longest,current);previous_end=hi
        else:current=0.;previous_end=None
    return longest>=dwell-1e-8,float(longest),start


def _audit_mechanical_completion(audit,robot,attempt,config,dwell,key,*,episode_outcome,independent_failed):
    """A completed attempt is mechanical; any earlier collision still wins.

    Verify its actual full dwell and stopped home return. The whole-episode
    result remains failed whenever the independently rescored full path failed.
    """
    start=float(attempt['started_at']);end=float(attempt['planned_end_at'])
    chronology=(np.isfinite([start,end]).all() and robot.knots[0]<=start<end<=robot.knots[-1]+1e-10)
    audit.check(chronology,'mechanical_completion_chronology',key)
    if not chronology:return
    audit.check(end<=config['task_deadline']+1e-10,'mechanical_completion_deadline',key)
    position,velocity,_=robot.state(end)
    audit.numeric(position,np.array([0.,0.,config['home_z']]),'mechanical_completion_home',key,1e-8)
    audit.numeric(velocity,np.zeros(3),'mechanical_completion_stopped',key,1e-8)
    valid,length,last=_dwell_check(robot,end,config['home_z'],dwell)
    audit.check(valid,'mechanical_completion_full_dwell',f'{key} observed={length} required={dwell}')
    audit.numeric(np.nan if last is None else last,start,'mechanical_completion_departure_identity',key,1e-8)
    expected='failed' if independent_failed else 'completed'
    audit.check(episode_outcome==expected,'mechanical_completion_episode_priority',
        f'{key} mechanical completion with independently failed={independent_failed}')


def _verify_trajectory_stage(args):
    main,run,name=args;main=Path(main);folder=main/f'run_{run}'
    audit=Audit();frame=_frame(folder/(name+'.csv'));table=frame.set_index(['parent','policy'])
    parents_order=list(dict.fromkeys(frame.parent));ordinal={p:i for i,p in enumerate(parents_order)}
    expected=set((int(r.parent),str(r.policy)) for r in frame.itertuples() if r.policy in json.loads((main/'protocol.json').read_text())['specs'])
    seen=set();cache={};segments=0;completed=0
    with gzip.open(folder/(name+'_trajectories.jsonl.gz'),'rt') as f:
        for line in f:
            rec=json.loads(line);key=(int(rec['parent']),rec['policy'])
            audit.check(key not in seen,'trajectory_unique',key);seen.add(key)
            if not audit.check(key in expected,'trajectory_expected',key):continue
            row=table.loc[key]
            if key[0] not in cache:cache[key[0]]=generate_episode(key[0],rec['domain'],with_labels=False)
            e=cache[key[0]]
            audit.check(rec['domain']==row.domain and rec['case']==int(row['case']),'trajectory_identity',key)
            cfg=plain(asdict(make_config(e.domain,key[1],record=ordinal[key[0]]<2)))
            audit.nested(rec['config'],cfg,'trajectory_frozen_config',str(key))
            robot=PiecewiseTrajectory(rec['robot_knots'],rec['robot_positions'],rec['robot_velocities'],rec['robot_accelerations'])
            end=float(row.evaluation_end);truth=_extend_independent(e.obstacle,end)
            audit.numeric(robot.knots[-1],end,'trajectory_horizon',key)
            score=independent_clearance(robot,truth,0.,end,cfg['radius'])
            segments+=score['continuous_segments']
            audit.numeric(score['minimum_margin'],float(row.minimum_margin),'independent_continuous_margin',key,1e-8)
            audit.numeric(score['minimum_margin'],rec['minimum_margin'],'retained_geometry_margin',key,1e-8)
            audit.check(score['failed']==bool(row.failed),'independent_continuous_failure',key)
            left=np.nan if score['first_violation'] is None else score['first_violation']
            audit.numeric(left,row.first_violation,'independent_first_violation',key,1e-7)
            audit.numeric(left,np.nan if rec['first_violation'] is None else rec['first_violation'],'retained_first_violation',key,1e-7)
            audit.numeric(len(rec['compute_times_s']),row.guard_checks,'retained_compute_count',key)
            audit.numeric(sum(rec['compute_times_s']),row.compute_seconds_sum,'retained_compute_sum',key)
            if row.completed:
                completed+=1;end_task=float(row.task_end)
                audit.check(end_task<=cfg['task_deadline']+1e-10,'completion_deadline',key)
                position,velocity,_=robot.state(end_task)
                audit.numeric(position,np.array([0.,0.,cfg['home_z']]),'completion_home_position',key,1e-8)
                audit.numeric(velocity,np.zeros(3),'completion_stopped',key,1e-8)
                valid,length,last=_dwell_check(robot,end_task,cfg['home_z'],e.dwell)
                audit.check(valid,'completion_full_contiguous_dwell',f'{key} observed={length} required={e.dwell} last_departure={last}')
            audit.check(not (bool(row.completed) and score['failed']),
                'episode_completion_excludes_collision',key)
            if rec['attempt_records']:
                for attempt in rec['attempt_records']:
                    if attempt.get('end_reason')=='completed':
                        _audit_mechanical_completion(audit,robot,attempt,cfg,e.dwell,key,
                            episode_outcome=row.outcome,independent_failed=score['failed'])
    audit.check(seen==expected,'trajectory_retention_complete',f'{run}/{name}')
    trace_seen=set();trace_events=0
    with gzip.open(folder/(name+'_traces.jsonl.gz'),'rt') as f:
        for line in f:
            rec=json.loads(line);key=(int(rec['parent']),rec['policy'])
            audit.check(key in expected and key not in trace_seen,'trace_unique_identity',key);trace_seen.add(key)
            e=cache[key[0]];row=table.loc[key];bank=observations(e,key[1]);by_id={}
            for o in bank:by_id.setdefault(o.capture_id,[]).append(o)
            used=set()
            for trace in rec['trace']:
                trace_events+=1
                audit.numeric(trace['released_at']-trace['at'],.02,'trace_reserved_clock',key)
                for cid in trace['used_capture_ids']:
                    used.add(cid)
                    audit.check('utility' not in cid and cid in by_id,'trace_actual_evidence',key)
                    audit.check(cid in by_id and any(o.available_at<=trace['at']+1e-12 for o in by_id[cid]),'trace_causality',f'{key}/{cid}')
                if trace['capture_id'] is not None:
                    arrived=[o for o in bank if o.available_at<=trace['at']+1e-12]
                    latest=max(arrived,key=lambda o:(o.captured_at,o.available_at,o.capture_id))
                    audit.check(trace['capture_id']==latest.capture_id,'trace_latest_capture',key)
                    audit.numeric(trace['captured_at'],latest.captured_at,'trace_capture_time',key)
                for packet in trace.get('state_packets',[]):
                    candidates=[o for o in by_id.get(packet['capture_id'],[]) if abs(o.available_at-packet['available_at'])<1e-10]
                    audit.check(bool(candidates),'trace_packet_provenance',key)
                    if candidates:
                        audit.numeric(packet['position'],candidates[-1].position,'trace_packet_position',key)
                        audit.numeric(packet['error_radius'],candidates[-1].error_radius,'trace_packet_radius',key)
            audit.numeric(len(rec['trace']),row.guard_checks,'trace_guard_count',key)
            audit.numeric(len(used),row.observations_used,'trace_observation_count',key)
    result=audit.report();result.update(run=run,stage=name,trajectories=len(seen),
        continuous_segments=segments,completed_trajectories=completed,retained_traces=len(trace_seen),trace_events=trace_events)
    return result


def _risk_count_diagnostic(frame,protocol,run,label):
    cfg=protocol['config'];level=cfg['family_delta']/(len(cfg['runs'])*len(cfg['certification_candidates']))
    minimum=int(np.ceil(np.log(level)/np.log(1.-cfg['risk_limit'])))
    parents=frame.drop_duplicates('parent');cells=[]
    for d in cfg['known_domains']:
        for case,name in enumerate(cfg['case_names']):
            part=frame[(frame.domain==d)&(frame['case']==case)]
            cells.append({'domain':d,'case':name,'parents':int(part.parent.nunique()),
                'executions':{policy:int(part[part.policy==policy].started.sum()) for policy in cfg['certification_candidates']}})
    return {'run':run,'sample':label,'parents':len(parents),'policy_test_level':level,
        'zero_failure_minimum_executions_per_cell':minimum,'disjoint_domain_case_cells':len(cells),
        'minimum_parents_even_if_every_policy_starts':minimum*len(cells),
        'structurally_insufficient_even_if_every_policy_starts':len(parents)<minimum*len(cells),
        'all_parent_cells_meet_zero_failure_minimum':all(c['parents']>=minimum for c in cells),
        'policy_all_cells_have_minimum_executions':{
            p:all(c['executions'][p]>=minimum for c in cells) for p in cfg['certification_candidates']},
        'cells':cells,
        'interpretation':'necessary count condition only; failures need more data, and risk/service/cost acceptance remains separate. Insufficient samples do not show an algorithm is unsafe.'}


def _verify_extension(audit,main,extension,protocol,all_ids,previous):
    extension=Path(extension).resolve();p=json.loads((extension/'protocol.json').read_text())
    audit.check(p['main_protocol_sha256']==sha(main/'protocol.json'),'extension_main_protocol','protocol')
    audit.check(p['source_sha256']==sha(ROOT/'certification_extension.py'),'extension_frozen_source','source')
    audit.check(p['runs']==protocol['config']['runs'],'extension_run_identity','protocol')
    audit.check(p['namespace']==protocol['config']['seed_namespace'],'extension_namespace_identity','protocol')
    audit.check(p['release_endpoint']=='combined1600only','extension_single_release_endpoint','protocol')
    audit.check(p['registered_before_any_saved_certification_or_final_test_outcomes'] is True
        and p['adaptation_to_observed_results'] is False,'extension_preregistration_declaration','protocol')
    audit.check(p['registered_unix']>=protocol['registered_unix'],'extension_registration_chronology','main registration')
    diagnostics=[];new_count=0;timings=[]
    for run in p['runs']:
        original=main/f'run_{run}';folder=extension/f'run_{run}'
        # These are observed filesystem chronology checks, not a cryptographic
        # timestamp attestation. The registration guard itself is frozen code.
        observed={n:(original/n).stat().st_mtime for n in ('certificate.json','test_outcomes.csv')}
        for name,mtime in observed.items():audit.check(p['registered_unix']<mtime,'extension_registration_chronology',f'{run}/{name}')
        timings.append({'run':run,'registered_unix':p['registered_unix'],'observed_result_mtimes':observed})
        freeze=json.loads((original/'model_freeze.json').read_text())
        for kind in ('paired','absolute'):
            audit.check(sha(original/(kind+'.joblib'))==freeze[kind+'_sha256'],'extension_frozen_model',f'{run}/{kind}')
        paired=joblib.load(original/'paired.joblib');absolute=joblib.load(original/'absolute.joblib')
        receipt=json.loads((folder/'extra_certification_receipt.json').read_text())
        audit.check(receipt['parents']==p['additional_parents_per_run'],'extension_parent_count',run)
        for name,digest in receipt['files'].items():audit.check(sha(folder/name)==digest,'extension_stage_file_hash',f'{run}/{name}')
        extra=_frame(folder/'extra_certification.csv');data=_data(folder/'extra_certification.npz')
        ids=set(map(int,data['parent']));audit.check(not ids&all_ids,'extension_main_parent_disjoint',run)
        audit.check(not ids&previous,'extension_prior_parent_disjoint',run)
        all_ids.update(ids);new_count+=len(ids)
        _stage_rows(audit,extra,data,protocol,run,'extra_certification',p['stage_id'],p['additional_parents_per_run'],
                    'mixture',paired,absolute)
        old=_frame(original/'certification.csv');joined=pd.concat((old,extra),ignore_index=True)
        combined=_frame(folder/'combined_certification.csv')
        audit.check(len(combined)==len(joined) and list(combined.columns)==list(joined.columns),'extension_combined_shape',run)
        audit.check(combined.parent.nunique()==p['combined_parents_per_run'],'extension_combined_parents',run)
        for column in joined.columns:
            if pd.api.types.is_numeric_dtype(joined[column]):
                audit.numeric(combined[column],joined[column],'extension_combined_rows',f'{run}/{column}')
            else:
                left,right=combined[column],joined[column]
                audit.check((left==right)|(left.isna()&right.isna()),'extension_combined_rows',f'{run}/{column}')
        stored=json.loads((folder/'combined_certificate.json').read_text())
        audit.nested(stored,plain(certificate(combined,protocol)),'extension_certificate_formula_replay',str(run))
        complete=json.loads((folder/'completion.json').read_text())
        audit.check(complete['complete'] is True and complete['combined1600_is_release_endpoint'] is True
            and complete['original800_is_diagnostic'] is True,'extension_run_complete',run)
        audit.check(complete['combined_csv_sha256']==sha(folder/'combined_certification.csv'),'extension_combined_hash',run)
        audit.check(complete['certified_policy_names']==stored['certified_policy_names'],'extension_certificate_names',run)
        diagnostics.append(_risk_count_diagnostic(combined,protocol,run,'combined_release_endpoint'))
    complete=json.loads((extension/'completion.json').read_text())
    audit.check(complete['complete'] is True and complete['independent_new_parents']==new_count,'extension_complete','pooled')
    return {'path':str(extension),'protocol_sha256':sha(extension/'protocol.json'),'new_independent_parents':new_count,
        'risk_count_diagnostics':diagnostics,'registration_chronology':timings,
        'chronology_scope':'frozen preregistration guard plus recorded current filesystem timing; not independently signed timestamps',
        'release_endpoint':p['release_endpoint']}


def verify(main,out,workers=3,extension=None):
    main=Path(main).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    if out==main or main in out.parents:
        raise ValueError('Keep verification outputs outside the frozen study directory')
    begin=time.time();audit=Audit();protocol=json.loads((main/'protocol.json').read_text())
    baseline=json.loads((ROOT/'baseline_preservation.json').read_text())
    for name,digest in baseline.items():
        p=ROOT.parent/name;audit.check(p.is_file() and sha(p)==digest,'baseline_file_hash',name)
    audit.check(sha(ROOT/'baseline_preservation.json')==protocol['baseline_manifest_sha256'],'baseline_manifest_hash','protocol')
    for name,digest in protocol['sources'].items():
        current=ROOT.parent/name;snapshot=main/'source_snapshot'/name
        audit.check(current.is_file() and sha(current)==digest,'frozen_current_source',name)
        audit.check(snapshot.is_file() and sha(snapshot)==digest,'frozen_source_snapshot',name)
    previous=set();previous_files=[]
    for version in ('workcell_r_v09','workcell_r_v10'):
        for path in sorted((ROOT.parent/version).rglob('*.npz')):
            with np.load(path,allow_pickle=False) as data:
                if 'parent' in data.files:
                    previous.update(map(int,data['parent'].ravel()));previous_files.append(str(path.relative_to(ROOT.parent)))
    all_ids=set();stage_ids={};trajectory_tasks=[];stage_reports=[];risk_counts=[]
    for run in protocol['config']['runs']:
        folder=main/f'run_{run}';complete=json.loads((folder/'complete.json').read_text())
        audit.check(complete['complete'] is True,'run_complete',run)
        audit.check(complete['protocol_sha256']==sha(main/'protocol.json'),'run_protocol_hash',run)
        for name,digest in complete['files'].items():audit.check(sha(folder/name)==digest,'run_file_hash',f'{run}/{name}')
        model_freeze=json.loads((folder/'model_freeze.json').read_text())
        for kind in ('paired','absolute'):
            audit.check(sha(folder/(kind+'.joblib'))==model_freeze[kind+'_sha256'],'model_file_hash',f'{run}/{kind}')
        paired=joblib.load(folder/'paired.joblib');absolute=joblib.load(folder/'absolute.joblib')
        for method in METHODS:
            audit.check(paired.policy_fingerprint(method)==model_freeze['policy_fingerprints']['selected_'+method],
                'prediction_fingerprint',f'{run}/{method}')
        for method in ('hgb','gp'):
            audit.check(absolute.policy_fingerprint(method)==model_freeze['policy_fingerprints']['absolute_'+method],
                'prediction_fingerprint',f'{run}/{method}')
        saved_cal=json.loads((folder/'calibration.json').read_text())
        test_frames=[]
        for name,stage_id,key,domain in STAGES:
            count=protocol['config']['counts'][key];receipt=json.loads((folder/(name+'_receipt.json')).read_text())
            audit.check(receipt['parents']==count and receipt['run']==run and receipt['stage']==name,'stage_receipt_identity',f'{run}/{name}')
            for file,digest in receipt['files'].items():audit.check(sha(folder/file)==digest,'stage_file_hash',f'{run}/{name}/{file}')
            frame=_frame(folder/(name+'.csv'));data=_data(folder/(name+'.npz'))
            ids=set(map(int,data['parent']));audit.check(not ids&all_ids,'new_stage_parent_disjoint',f'{run}/{name}')
            audit.check(not ids&previous,'prior_version_parent_disjoint',f'{run}/{name}')
            all_ids.update(ids);stage_ids[f'{run}/{name}']=sorted(ids)
            _stage_rows(audit,frame,data,protocol,run,name,stage_id,count,domain,paired,absolute)
            if name=='train':
                for model in (paired,absolute):audit.check(tuple(model.train_parent_ids)==tuple(map(str,data['parent'])),'fit_parent_identity',run)
            if name=='selection':
                for model in (paired,absolute):audit.check(tuple(model.selection_parent_ids)==tuple(map(str,data['parent'])),'selection_parent_identity',run)
            if name=='calibration':_model_calibration(audit,paired,absolute,data,saved_cal)
            if name=='certification':
                stored=json.loads((folder/'certificate.json').read_text());replayed=plain(certificate(frame,protocol))
                audit.nested(stored,replayed,'certificate_formula_replay',str(run))
                audit.check(stored['physical_robot_safety_certification'] is False,'certificate_scope',run)
                risk_counts.append(_risk_count_diagnostic(frame,protocol,run,'original_main_diagnostic' if extension else 'original_main'))
            if name.startswith('test_'):
                test_frames.append(frame);trajectory_tasks.append((str(main),run,name))
                cov={m:paired_coverage_report(paired,data['pre'],data['cost'],m) for m in METHODS}
                cov.update({m:coverage_report(absolute,data['pre'],data['cost'],m) for m in ('hgb','gp')})
                audit.nested(json.loads((folder/(name+'_coverage.json')).read_text()),plain(cov),'test_coverage_replay',f'{run}/{name}')
            stage_reports.append({'run':run,'stage':name,'parents':len(ids),'rows':len(frame)})
        combined=pd.concat(test_frames,ignore_index=True)
        saved=_frame(folder/'test_outcomes.csv')
        audit.check(saved[['parent','policy']].equals(combined[['parent','policy']]),'run_test_aggregation_identity',run)
        audit.numeric(saved.loss,combined.loss,'run_test_aggregation_loss',run)
    (out/'tabular_verification.json').write_text(json.dumps(plain(audit.report()),indent=2)+'\n')
    print(json.dumps({'phase':'tabular_verified','checks':sum(audit.checks.values()),'failures':len(audit.failures)}),flush=True)
    geometry=[]
    with ProcessPoolExecutor(max_workers=max(1,min(workers,len(trajectory_tasks)))) as pool:
        pending=[pool.submit(_verify_trajectory_stage,t) for t in trajectory_tasks]
        for future in as_completed(pending):
            item=future.result();geometry.append(item);audit.merge(item)
            (out/f"geometry_{item['run']}_{item['stage']}.json").write_text(json.dumps(plain(item),indent=2)+'\n')
            print(json.dumps({'phase':'geometry_verified','run':item['run'],'stage':item['stage'],
                'trajectories':item['trajectories'],'failures':len(item['failures'])}),flush=True)
    complete=json.loads((main/'completion.json').read_text())
    audit.check(complete['complete'] is True,'study_complete','main')
    audit.check(complete['protocol_sha256']==sha(main/'protocol.json'),'study_protocol_hash','main')
    for name,digest in complete['files'].items():audit.check(sha(main/name)==digest,'summary_file_hash',name)
    pooled=pd.concat([_frame(main/f'run_{run}'/'test_outcomes.csv') for run in protocol['config']['runs']],ignore_index=True)
    saved=_frame(main/'test_outcomes.csv')
    audit.check(saved[['run','parent','policy']].equals(pooled[['run','parent','policy']]),'pooled_identity','main')
    audit.numeric(saved.loss,pooled.loss,'pooled_loss','main')
    pooled['population']=np.where(pooled.domain=='out_of_bounds','stress','known')
    metrics=pd.read_csv(main/'pooled_metrics.csv').set_index(['population','policy'])
    for key,frame in pooled.groupby(['population','policy']):
        m=metrics.loc[key]
        for field,expected in (('parents',len(frame)),('started',frame.started.sum()),('completed',frame.completed.sum()),
                ('failed',frame.failed.sum()),('mean_loss',frame.loss.mean()),('aborts',(frame.outcome=='safe_abort').sum()),
                ('mean_guards',frame.guard_checks.mean()),('actual_reapproaches',frame.actual_reapproaches.sum())):
            audit.numeric(m[field],expected,'pooled_metric_arithmetic',f'{key}/{field}')
    main_parents=len(all_ids)
    extension_report=None if extension is None else _verify_extension(audit,main,extension,protocol,all_ids,previous)
    current_verifier_sha256=sha(__file__)
    audit.check(current_verifier_sha256==LOADED_VERIFIER_SHA256,'verifier_source_unchanged_during_audit',__file__)
    result=audit.report();result.update(main=str(main),protocol_sha256=sha(main/'protocol.json'),
        verifier_sha256=LOADED_VERIFIER_SHA256,verifier_current_file_sha256=current_verifier_sha256,
        baseline_files=len(baseline),frozen_source_files=len(protocol['sources']),
        independent_parent_count=len(all_ids),main_independent_parent_count=main_parents,
        prior_unique_parent_count=len(previous),prior_npz_files=len(previous_files),
        stages=stage_reports,selected_policy_actions_recomputed=audit.checks['selected_actions_recomputed'],
        trajectories_recomputed=sum(g['trajectories'] for g in geometry),
        continuous_segments_recomputed=sum(g['continuous_segments'] for g in geometry),
        completed_trajectories_checked=sum(g['completed_trajectories'] for g in geometry),
        trace_events_checked=sum(g['trace_events'] for g in geometry),elapsed_seconds=time.time()-begin,
        evidence_scope='read-only synthetic result audit, independent polynomial geometry, recorded-model replay; no hardware execution',
        certificate_scope='same registered statistical formula replay; not independently implemented statistics',
        original_certificate_count_diagnostics=risk_counts,certification_extension=extension_report,
        numeric_scope='tolerance-based numerical cross-check, not a formal interval proof',
        policy_clock_scope=protocol['config']['clock'])
    (out/'verification.json').write_text(json.dumps(plain(result),indent=2)+'\n')
    (out/'independent_parent_ids.json').write_text(json.dumps(stage_ids,indent=2)+'\n')
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--main',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--workers',type=int,default=3);parser.add_argument('--extension');args=parser.parse_args()
    result=verify(args.main,args.out,args.workers,args.extension)
    print(json.dumps({k:result[k] for k in ('status','checks','independent_parent_count','trajectories_recomputed','elapsed_seconds')},indent=2))
    raise SystemExit(0 if result['status']=='PASS' else 1)


if __name__=='__main__':main()
