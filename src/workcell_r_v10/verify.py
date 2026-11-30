"""Read-only numerical audit of a completed frozen v0.10 study.

No controller is rolled out. Inputs may be regenerated from stored parent seeds
for causal and geometric checks. Certificate and selector numerical recomputations
reuse their implementations and are explicitly not independent mathematical proofs.
"""
from __future__ import annotations
import os
for _thread_var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_thread_var,'1')
import argparse
import copy
import gzip
import hashlib
import json
import math
from pathlib import Path
import time
import traceback
import joblib
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v08.audit_checks import independent_clearance
from workcell_r_v09.controller import _extend_linear
from .selection import freeze_selection, calibrate_selected_cost, coverage_report
from .study import certificate, observations, plain

ROOT=Path(__file__).resolve().parent
STAGES=('train','selection','calibration','certification','test_nominal','test_joint_shift','test_out_of_bounds')
BOOL_FIELDS=('started','failed','aborted','completed')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text())


def frame(path):
    d=pd.read_csv(path,dtype={'parent':'int64'})
    for name in BOOL_FIELDS:
        if name not in d:continue
        if not d[name].isin([True,False,0,1,'True','False','true','false']).all():
            raise ValueError('Nonbinary '+name+' in '+str(path))
        d[name]=d[name].map(lambda x:x is True or x==1 or x in ('True','true'))
    return d


def compare_frames(audit, first, second, label):
    """CSV serialization can round the last binary digit; identities stay exact."""
    audit.require(list(first.columns)==list(second.columns) and len(first)==len(second),label+' layout')
    for name in first.columns:
        x,y=first[name],second[name]
        if pd.api.types.is_float_dtype(x.dtype) and pd.api.types.is_float_dtype(y.dtype):
            audit.numeric(x.to_numpy(),y.to_numpy(),label+'/'+name)
        else:
            audit.require(np.array_equal(x.fillna('__NA__').to_numpy(),y.fillna('__NA__').to_numpy()),label+'/'+name)


class Audit:
    def __init__(self):
        self.checks=0;self.maximum_absolute_difference=0.;self.phases=[]
        self.selector_actions=0;self.trajectories=0;self.causal_events=0;self.cached_inputs={}
        self.support_checks=0
    def require(self,condition,label,units=1):
        self.checks+=int(units)
        if not bool(condition):raise AssertionError(label)
    def numeric(self,a,b,label,atol=1e-10):
        a=np.asarray(a,float);b=np.asarray(b,float)
        self.require(a.shape==b.shape,label+' shape')
        finite=np.isfinite(a)&np.isfinite(b)
        if finite.any():self.maximum_absolute_difference=max(self.maximum_absolute_difference,float(np.max(np.abs(a[finite]-b[finite]))))
        self.require(np.allclose(a,b,rtol=0,atol=atol,equal_nan=True),label,units=max(1,a.size))
    def same(self,a,b,label):
        if isinstance(a,dict):
            self.require(isinstance(b,dict) and set(a)==set(b),label+' keys')
            for k in a:self.same(a[k],b[k],label+'.'+k)
        elif isinstance(a,list):
            self.require(isinstance(b,list) and len(a)==len(b),label+' length')
            for i,(x,y) in enumerate(zip(a,b)):self.same(x,y,label+'['+str(i)+']')
        elif isinstance(a,(float,int)) and not isinstance(a,bool) and isinstance(b,(float,int)) and not isinstance(b,bool):
            self.numeric(a,b,label)
        else:self.require(a==b,label)
    def episode(self,parent,domain):
        key=(int(parent),str(domain))
        if key not in self.cached_inputs:
            self.cached_inputs[key]=generate_episode(key[0],key[1],with_labels=False)
        return self.cached_inputs[key]


def check_retained(a, path, raw, protocol):
    lookup=raw.set_index(['parent','policy'])
    found=set();counts={}
    with gzip.open(path,'rt') as f:
        for line in f:
            if not line.strip():continue
            record=json.loads(line);key=(int(record['parent']),record['policy'])
            a.require(key not in found,'Duplicate retained trajectory '+str(key));found.add(key)
            a.require(key in lookup.index,'Retained trajectory has no scalar row')
            row=lookup.loc[key];cfg=record['config'];e=a.episode(record['parent'],record['domain'])
            a.require(int(e.case)==int(record['case']),'Regenerated case mismatch')
            robot=PiecewiseTrajectory(record['robot_knots'],record['robot_positions'],record['robot_velocities'],record['robot_accelerations'])
            end=float(row['evaluation_end']);truth=_extend_linear(e.obstacle,end)
            exact=independent_clearance(robot,truth,0.,end,float(cfg['radius']))
            a.numeric(exact['minimum_margin'],record['minimum_margin'],'Retained independent clearance',1e-8)
            a.numeric(exact['minimum_margin'],row['minimum_margin'],'CSV independent clearance',1e-8)
            a.require(exact['failed']==bool(row['failed']),'Independent failure flag')
            recorded_first=record['first_violation']
            a.require((recorded_first is None)==(exact['first_violation'] is None),'First violation presence')
            if recorded_first is not None:
                a.numeric(exact['first_violation'],recorded_first,'Independent first entry',1e-7)
                a.numeric(exact['first_violation'],row['first_violation'],'CSV first entry',1e-7)
            if bool(row['completed']):
                at=float(row['task_end']);p,v,_=robot.state(at)
                a.require(at<=float(cfg['task_deadline'])+1e-10,'Completed after deadline')
                a.numeric(p,[0,0,cfg['home_z']],'Completed home position',1e-8)
                a.numeric(v,[0,0,0],'Completed home velocity',1e-8)
            bank=observations(e,record['policy']);by_id={}
            for obs in bank:by_id.setdefault(obs.capture_id,[]).append(obs)
            # This is an evaluation of the declared synthetic wide support,
            # not inference available to the controller and not real-sensor calibration.
            if record['policy']=='schedule_wide':
                inflation=float(protocol['config']['sensor_inflation_wide'])
                a.numeric(inflation,np.sqrt(3.)*(.025+.01),'Uniform wide inflation')
                raw_bank=e.observations_for_action(0)
                for obs,base in zip(bank,raw_bank):
                    a.numeric(obs.error_radius-base.error_radius,inflation,'Wide radius applied to every packet')
                    err=float(np.linalg.norm(obs.position-e.obstacle.position(obs.captured_at)))
                    a.require(err<=obs.error_radius+1e-9,'Wide declared sensor support failed')
                    a.support_checks+=1
                ts=np.r_[e.obstacle.knots,np.nextafter(e.obstacle.knots[1:],e.obstacle.knots[:-1])]
                _,vv,aa=e.obstacle.state(ts)
                a.require(np.linalg.norm(vv,axis=1).max()<=cfg['obstacle_speed_bound']+1e-8,'Wide speed support')
                a.require(np.linalg.norm(aa,axis=1).max()<=cfg['obstacle_acceleration_bound']+1e-8,'Wide acceleration support')
                a.require(np.abs(e.obstacle.positions[:,2]).max()<=cfg['obstacle_z_bound']+1e-8,'Wide slab support')
            used=set()
            for event in record['trace']:
                now=float(event['at']);budget=float(cfg['planning_budget_s'])
                a.numeric(event['released_at'],now+budget,'Reserved release')
                a.require(event['compute_s']>=0,'Nonnegative compute duration')
                for cid in event['used_capture_ids']:
                    a.require('utility' not in cid,'Utility-only evidence entered actual state')
                    candidates=[o for o in by_id.get(cid,[]) if o.available_at<=now+1e-12]
                    a.require(bool(candidates),'Unavailable capture in decision')
                    a.require(all(o.captured_at<=now+1e-12 for o in candidates),'Future capture')
                    used.add(cid)
                if event.get('capture_id') is not None:
                    a.require(event['available_at']<=now+1e-12,'Latest publication from future')
                    a.require(event['captured_at']<=now+1e-12,'Latest capture from future')
                for packet in event.get('state_packets',[]):
                    candidates=[o for o in by_id.get(packet['capture_id'],[]) if
                        abs(o.available_at-packet['available_at'])<1e-10 and abs(o.captured_at-packet['captured_at'])<1e-10]
                    a.require(bool(candidates),'Saved state packet absent from regenerated bank')
                    o=candidates[-1]
                    a.numeric(o.position,packet['position'],'Saved packet position')
                    a.numeric(o.error_radius,packet['error_radius'],'Saved packet radius')
                if cfg.get('max_capture_age_s') is not None and event.get('allowed',False):
                    a.require(event['captured_at'] is not None and now-event['captured_at']<=cfg['max_capture_age_s']+1e-12,'Approved stale state')
                a.causal_events+=1
            a.require(len(record['trace'])==int(row['guard_checks']),'Retained decision count')
            a.require(len(used)==int(row['observations_used']),'Retained distinct observations')
            a.numeric([t['compute_s'] for t in record['trace']],record['compute_times_s'],'Saved compute arrays')
            if record['policy'].startswith('schedule') or record['policy']=='speed_adaptive':
                attempts=record.get('attempt_records',[])
                a.require(len(attempts)==int(row['attempts']),'Attempt record count')
                a.require(int(row['actual_reapproaches'])==max(0,len(attempts)-1),'Actual reapproaches')
                for j,entry in enumerate(attempts):
                    a.require(entry['attempt_index']==j+1,'Attempt numbering')
                    if entry['abort_command_at'] is not None:
                        a.numeric(entry['abort_applied_at']-entry['abort_command_at'],cfg['actual_control_delay_s'],'Actual abort delay')
                aborted=[v for v in attempts if v['abort_command_at'] is not None]
                if aborted:
                    a.require(row['first_abort_reason']==aborted[0]['end_reason'],'First abort reason')
                    a.numeric(row['first_abort_at'],aborted[0]['abort_command_at'],'First abort command')
            a.trajectories+=1;counts[record['policy']]=counts.get(record['policy'],0)+1
    base=raw[raw.policy=='legacy_wait_retry'].set_index('parent')
    physical=raw[raw.policy.isin(protocol['arm_specs'])]
    for row in physical.itertuples(index=False):
        must=bool(row.failed) or (bool(row.completed)!=bool(base.loc[row.parent,'completed']))
        if must:a.require((int(row.parent),row.policy) in found,'Mandatory failure/disagreement trace missing')
    return {'retained':len(found),'by_policy':counts}


def verify(out):
    out=Path(out).resolve();a=Audit();began=time.time();protocol=read(out/'protocol.json')
    a.require((out/'completion.json').is_file(),'Study is not complete')
    for rel,expected in protocol['sources'].items():
        a.require(sha(ROOT.parent/rel)==expected,'Frozen source digest '+rel)
    a.require(sha(ROOT/'baseline_preservation.json')==protocol['baseline_preservation_sha256'],'Baseline identity receipt')
    baseline=read(ROOT/'baseline_preservation.json')
    for rel,expected in baseline['baseline_files'].items():
        a.require(sha(ROOT.parent/rel)==expected,'Original baseline modified '+rel)
    a.phases.append({'phase':'source_and_baseline_integrity','passed':True})
    old_ids=set()
    for p in (ROOT.parent/'workcell_r_v09/results/locked_v09').glob('run_*/*.npz'):
        with np.load(p) as f:
            if 'parent' in f:old_ids.update(map(int,f['parent']))
    all_ids=set();test_frames=[];run_reports=[]
    for run in protocol['config']['runs']:
        folder=out/f'run_{run}';done=read(folder/'complete.json')
        a.require(done['complete'] is True,'Incomplete run')
        a.require(done['protocol_sha256']==sha(out/'protocol.json'),'Run protocol digest')
        for name,expected in done['files'].items():a.require(sha(folder/name)==expected,'Saved result digest '+name)
        model=joblib.load(folder/'selectors.joblib');mf=read(folder/'model_freeze.json')
        for key,name in [('model_sha256','selectors.joblib'),('selection_sha256','selection_freeze.json'),('calibration_sha256','selected_cost_calibration.json')]:
            a.require(sha(folder/name)==mf[key],'Model freeze '+key)
        data_by_stage={};frame_by_stage={};stage_reports=[]
        for stage in STAGES:
            d=frame(folder/(stage+'.csv'))
            with np.load(folder/(stage+'.npz')) as saved:z={k:saved[k].copy() for k in saved.files}
            ids=list(map(int,z['parent']));ss=set(ids)
            a.require(len(ss)==len(ids),'Duplicate stage parent IDs')
            a.require(not ss&all_ids,'Parents reused across stages/runs')
            a.require(not ss&old_ids,'Parent overlap with v09')
            all_ids.update(ss)
            a.require(set(map(int,d.parent))==ss,'CSV/NPZ parent identities')
            a.require(not d[['parent','policy']].duplicated().any(),'Duplicate parent-policy row')
            a.require(d.groupby('parent').size().nunique()==1,'Unequal policy rows per parent')
            expected_arms=list(protocol['arm_specs']) if stage.startswith('test_') else protocol['config']['selector_arms']
            expected_policies=set(expected_arms)|{'always_defer'}
            if stage in ('calibration','certification') or stage.startswith('test_'):expected_policies|={'learned_hgb','learned_gp'}
            a.require(set(d.policy)==expected_policies,'Policy family mismatch')
            term=d.outcome.map(protocol['config']['loss'])
            a.require(term.notna().all(),'Unknown terminal outcome')
            costs=term+.005*d.observations_used+.001*d.guard_checks
            a.numeric(costs,d.loss,'Loss recomputation')
            a.numeric(term,d.terminal_loss,'Terminal loss')
            a.numeric(.005*d.observations_used,d.observation_loss,'Observation proxy loss')
            a.numeric(.001*d.guard_checks,d.guard_loss,'Guard proxy loss')
            a.require(d.observations_used.between(0,104).all(),'Capture cost support')
            a.require(d.guard_checks.between(0,64).all(),'Decision cost support')
            a.require(d.loss.between(0,21).all(),'Loss support')
            a.require((d.completed==(d.outcome=='completed')).all(),'Completion label')
            a.require((d.failed==(d.outcome=='failed')).all(),'Failure label')
            a.require((~d.completed|d.started).all() and not (d.completed&d.failed).any(),'Completion consistency')
            a.require((d.actual_reapproaches==np.maximum(0,d.attempts-1)).all(),'Reapproach scalar')
            a.numeric(d.retry_search_entries,d.retries,'Retry search semantics')
            ix=d.set_index(['parent','policy'])
            for field,target in [('loss','cost'),('completed','completed')]:
                target_csv=d.pivot(index='parent',columns='policy',values=field).reindex(index=ids,columns=model.arms).to_numpy()
                a.numeric(target_csv,z[target],'Counterfactual '+field)
            if 'learned_gp' in set(d.policy):
                pred=model.predict(z['pre'])
                for method in ('hgb','gp'):
                    chosen=d[d.policy=='learned_'+method].set_index('parent').reindex(ids)
                    names=np.r_[np.asarray(model.arms,str),['defer']][pred[method+'_action']]
                    a.require(np.array_equal(chosen.selected_configuration.to_numpy(),names),'Recomputed selector action '+method,units=len(ids))
                    for parent,choice in zip(ids,names):
                        source=ix.loc[(parent,'always_defer' if choice=='defer' else choice)]
                        target=ix.loc[(parent,'learned_'+method)]
                        for key in ('outcome','started','completed','failed','attempts','guard_checks','observations_used'):
                            a.require(source[key]==target[key],'Selected physical result '+key)
                        a.numeric(source.loss,target.loss,'Selected cost')
                    a.selector_actions+=len(ids)
            # Every saved base decision links to a parent and its unlearned arm.
            names=np.asarray(z['timing_arm_names']).astype(str)
            a.require(set(names)==set(expected_arms),'Timing arm family')
            a.require(set(map(int,z['timing_parent'])).issubset(ss),'Timing parent lineage')
            a.require(np.isfinite(z['timing_seconds']).all() and (z['timing_seconds']>=0).all(),'Timing finite')
            td=pd.DataFrame({'parent':z['timing_parent'],'policy':names[z['timing_arm'].astype(int)],'seconds':z['timing_seconds']})
            sums=td.groupby(['parent','policy']).seconds.agg(['size','sum'])
            base=d[d.policy.isin(expected_arms)].set_index(['parent','policy'])
            sums=sums.reindex(base.index).fillna(0)
            a.numeric(sums['size'],base.guard_checks,'Raw timing counts')
            a.numeric(sums['sum'],base.compute_seconds_sum,'Raw timing sum',1e-8)
            retained=None
            if stage.startswith('test_'):
                retained=check_retained(a,folder/(stage+'_traces.jsonl.gz'),d,protocol)
                test_frames.append(d)
            data_by_stage[stage]=z;frame_by_stage[stage]=d
            stage_reports.append({'stage':stage,'parents':len(ids),'rows':len(d),'retained':retained})
        a.require(set(model.train_parent_ids)==set(map(str,data_by_stage['train']['parent'])),'Model train identities')
        a.require(set(model.selection_parent_ids)==set(map(str,data_by_stage['selection']['parent'])),'Model selection identities')
        # Recompute the finite utility-family choice, explicitly reusing its code.
        temp=copy.deepcopy(model);temp.selection_report=None;temp.selected_calibrations={};temp.frozen_weights={};temp.selection_parent_ids=()
        se=data_by_stage['selection'];sf=frame_by_stage['selection']
        ref=sf[sf.policy==protocol['config']['comparator']].set_index('parent').reindex(se['parent']).completed.to_numpy(bool)
        expected=freeze_selection(temp,se['pre'],se['cost'],se['completed'],ref,parent_ids=se['parent'],
            completion_floor=protocol['config']['service_goal']['completion_floor'],
            noninferiority_margin=protocol['config']['service_goal']['completion_noninferiority_margin'])
        a.same(plain(expected),read(folder/'selection_freeze.json'),'Selection freeze recomputation')
        cal=data_by_stage['calibration'];savedcal=read(folder/'selected_cost_calibration.json')
        for method in ('hgb','gp'):
            recal=calibrate_selected_cost(temp,cal['pre'],cal['cost'],method,coverage=.9,parent_ids=cal['parent'])
            a.same(plain(recal),savedcal[method],'Selected cost calibration '+method)
        delta=protocol['config']['family_delta_all_runs']/len(protocol['config']['runs'])
        a.same(plain(certificate(frame_by_stage['certification'],delta)),read(folder/'certificate.json'),'Both certificate numerical replays')
        for stage in ('test_nominal','test_joint_shift','test_out_of_bounds'):
            z=data_by_stage[stage];d=frame_by_stage[stage];saved=read(folder/(stage+'_coverage.json'))
            for method in ('hgb','gp'):
                active=d[d.policy=='learned_'+method].set_index('parent').reindex(z['parent']).started.to_numpy(bool)
                actual=coverage_report(model,z['pre'],z['cost'],method,started=active)
                a.same(plain(actual),saved[method],'Coverage report '+method)
        combined=pd.concat([frame_by_stage[s] for s in STAGES if s.startswith('test_')],ignore_index=True)
        saved=frame(folder/'test_outcomes.csv')
        compare_frames(a,combined,saved,'Run combined test rows')
        run_reports.append({'run':run,'stages':stage_reports,'passed':True})
        # Limit regenerated scene storage to one fitted run.
        a.cached_inputs.clear()
    full=pd.concat(test_frames,ignore_index=True);stored=frame(out/'test_outcomes.csv')
    compare_frames(a,full,stored,'Pooled row integrity')
    pooled=pd.read_csv(out/'pooled_metrics.csv').set_index(['domain','policy'])
    for domain in ('nominal','joint_shift','out_of_bounds','known'):
        piece=full[full.domain.isin(['nominal','joint_shift'])] if domain=='known' else full[full.domain==domain]
        for policy,g in piece.groupby('policy'):
            expected={'requests':len(g),'started':int(g.started.sum()),'completed':int(g.completed.sum()),'failed':int(g.failed.sum()),
                'completion_rate':g.completed.mean(),'failure_started':g.failed.sum()/g.started.sum() if g.started.sum() else np.nan,
                'loss':g.loss.mean(),'terminal_loss':g.terminal_loss.mean(),'observation_loss':g.observation_loss.mean(),
                'guard_loss':g.guard_loss.mean(),'mean_observations':g.observations_used.mean(),'mean_checks':g.guard_checks.mean(),
                'actual_reapproaches':int(g.actual_reapproaches.sum())}
            for key,value in expected.items():a.numeric(value,pooled.loc[(domain,policy),key],'Pooled '+domain+'/'+policy+'/'+key)
    comp=read(out/'completion.json')
    a.require(comp['test_parents']==full.parent.nunique(),'Completion unique parent count')
    a.require(comp['test_policy_rows']==len(full),'Completion policy rows')
    a.phases.append({'phase':'parent_lineage_rows_models_certificates_traces_and_pooled_metrics','passed':True})
    return {'status':'PASS','checks':a.checks,'maximum_absolute_difference':a.maximum_absolute_difference,
        'unique_main_parents':len(all_ids),'v09_reference_parents':len(old_ids),
        'recomputed_selector_actions':a.selector_actions,'retained_trajectories_independently_rescored':a.trajectories,
        'causal_trace_events':a.causal_events,'wide_sensor_support_observations':a.support_checks,
        'elapsed_seconds':time.time()-began,'protocol_sha256':sha(out/'protocol.json'),
        'verifier_sha256':sha(Path(__file__)),'phases':a.phases,'runs':run_reports,
        'limits':['No new policy or SLAM rollout was run.',
          'Selector, selection-freeze, calibration, and certificate checks reuse their routines and are numerical recomputations, not independent proofs.',
          'Retained motion geometry is rescored using the separate polynomial-root evaluator.',
          'Generated scenes and synthetic support are not real detector, robot, phone, or future deployment evidence.',
          'Only retained trajectories have complete geometric replay in this verifier; the main runner audits every test physical trajectory.',
          'Statistical assumptions remain declared applicability conditions; audit PASS is not policy certification.']}


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--report')
    args=p.parse_args();destination=Path(args.report) if args.report else Path(args.out)/'verification.json'
    try:result=verify(args.out)
    except Exception as exc:
        result={'status':'FAIL','exception_type':type(exc).__name__,'error':str(exc),'traceback':traceback.format_exc(),
                'verifier_sha256':sha(Path(__file__))}
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(plain(result),indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    print(json.dumps({k:result[k] for k in ('status','checks','error','elapsed_seconds','recomputed_selector_actions','retained_trajectories_independently_rescored') if k in result},ensure_ascii=False))
    if result['status']!='PASS':raise SystemExit(1)

if __name__=='__main__':main()
