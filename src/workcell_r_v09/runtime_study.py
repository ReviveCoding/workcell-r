"""Measured shared-host watchdog replay of a preselected held-out subset.

The first stored parents of each domain in the first registered run are chosen
before reading outcomes. No IID population certificate is issued for host
timing. Every physical rollout is replayed with its recorded decision times.
"""
from __future__ import annotations
import os
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import platform
import time
import joblib
import numpy as np
import pandas as pd

from workcell_r_v08.environment import generate_episode
from .study import CONFIG,ARM_SPECS,make_config,episode_row,deferred_result
from .controller import evaluate_episode
from .selection import timed_choice
from .audit_v09 import audit_episode
from .provenance import ROOT,digest,plain,write_json,check_source_hashes,environment_fingerprint


RUNTIME_CONFIG={
    'version':'0.9-measured-watchdog-study-1',
    'arms':['joint_adaptive','wait_retry','robust_wait_retry','learned_hgb','learned_gp'],
    'domains':['nominal','joint_shift','out_of_bounds'],
    'default_parents_per_domain':40,
    'selection':'first stored test NPZ parent IDs, in original order, from the first registered run; chosen before reading outcome CSVs',
    'order':'deterministic cyclic arm rotation by selected-parent ordinal, with immediate replay after each physical rollout',
    'clock':'measured selector and controller overruns trigger modeled deadline watchdog; fixed reservations still charged',
    'inference_scope':'shared-host descriptive timing and paired observed outcomes; no IID timing or population risk certificate',
    'replay_scope':'same frozen input/configuration and recorded controller elapsed times; independent scoring and exact physical-trajectory comparison',
}


def _same_trajectory(first,second):
    fields=('knots','positions','velocities','accelerations')
    return all(np.array_equal(getattr(first,k),getattr(second,k)) for k in fields)


def _replay_physical(episode,result,config,mode,start):
    replay=evaluate_episode(episode,query_index=0,config=config,mode=mode,
             start_override=start,compute_times_override=result['compute_times_s'])
    fields=('outcome','started','failed','aborted','abort_at','applied_at','returned_home_at',
            'task_end','actual_start','guard_checks','observations_used','attempts','retries',
            'home_wait_s','compute_watchdogs','minimum_margin','first_violation')
    differences=[k for k in fields if result.get(k)!=replay.get(k)]
    same=_same_trajectory(result['robot_trajectory'],replay['robot_trajectory'])
    if differences or not same:
        raise AssertionError('Recorded-time physical replay mismatch: '+repr(differences))
    for tr in result['trace']:
        if any('utility-forecast' in key for key in tr['used_capture_ids']):
            raise AssertionError('Utility forecast reached actual state')
    return {'passed':True,'exact_trajectory':same,'compared_scalar_fields':list(fields),
            'replayed_decisions':len(result['compute_times_s'])}


def _summary(rows):
    frame=pd.DataFrame(rows);records=[]
    for (domain,policy),g in frame.groupby(['domain','policy'],sort=False):
        n=len(g);started=int(g.started.sum());failed=int(g.failed.sum())
        records.append({'domain':domain,'policy':policy,'parents':n,'started':started,'failed':failed,
          'failure_all':failed/n,'failure_started':failed/started if started else None,
          'completed':int(g.completed.sum()),'completion_rate':float(g.completed.mean()),
          'loss':float(g.loss.mean()),'conditional_completed':int(g.conditional_completed.sum()),
          'conditional_failed':int(g.conditional_failed.sum()),
          'conditional_loss':float(g.conditional_loss.mean()),
          'completion_difference':float(g.completed.mean()-g.conditional_completed.mean()),
          'failure_difference':float(g.failed.mean()-g.conditional_failed.mean()),
          'loss_difference':float((g.loss-g.conditional_loss).mean()),
          'new_failures':int((g.failed & ~g.conditional_failed).sum()),
          'prevented_failures':int((~g.failed & g.conditional_failed).sum()),
          'lost_completions':int((~g.completed & g.conditional_completed).sum()),
          'gained_completions':int((g.completed & ~g.conditional_completed).sum()),
          'selector_watchdogs':int(g.selector_watchdog_triggered.sum()),
          'controller_watchdogs':int(g.compute_watchdogs.sum()),
          'measured_selector_p50_s':float(g.measured_selector_seconds.median()),
          'measured_selector_p95_s':float(g.measured_selector_seconds.quantile(.95)),
          'measured_selector_max_s':float(g.measured_selector_seconds.max()),
          'maximum_controller_decision_s':float(g.compute_max_s.max()),
          'scope':RUNTIME_CONFIG['inference_scope']})
    return records


def run(main_out,out,per_domain=40):
    main_out=Path(main_out).resolve();out=Path(out).resolve()
    if per_domain<1:raise ValueError('Positive parent count required')
    main_protocol=json.loads((main_out/'protocol.json').read_text())
    check_source_hashes(main_protocol['sources'])
    completion=json.loads((main_out/'completion.json').read_text())
    if not completion.get('complete'):raise RuntimeError('Main study is not complete')
    run_id=int(main_protocol['config']['runs'][0]);folder=main_out/f'run_{run_id}'
    for key in ('selector_reservation_s','controller_reservation_s'):
        if CONFIG[key]!=main_protocol['config'][key]:raise RuntimeError('Runtime reservation differs from frozen main protocol')
    model_path=folder/'selectors.joblib'
    model_freeze=json.loads((folder/'model_freeze.json').read_text())
    if digest(model_path)!=model_freeze['model_sha256']:raise RuntimeError('Frozen selector model mismatch')

    # Select identities from the independent input arrays before opening the
    # outcome tables. CSV results cannot affect which parents are evaluated.
    selected={};npz_hashes={};csv_hashes={}
    for domain in RUNTIME_CONFIG['domains']:
        path=folder/('test_'+domain+'.npz')
        with np.load(path) as data:ids=np.asarray(data['parent'],dtype=np.int64)
        if len(ids)<per_domain:raise ValueError('Requested more parents than stored in '+domain)
        selected[domain]=[int(x) for x in ids[:per_domain]]
        npz_hashes[domain]=digest(path)
        csv_hashes[domain]=digest(folder/('test_'+domain+'.csv'))
    protocol={'config':RUNTIME_CONFIG,'main_protocol_sha256':digest(main_out/'protocol.json'),
        'run':run_id,'parents_per_domain':per_domain,'selected_parent_ids':selected,
        'input_npz_sha256':npz_hashes,'counterpart_csv_sha256':csv_hashes,
        'model_sha256':digest(model_path),'source_sha256':digest(ROOT/'runtime_study.py'),
        'selector_reservation_s':CONFIG['selector_reservation_s'],
        'controller_reservation_s':CONFIG['controller_reservation_s'],
        'registered_unix':time.time(),'python':platform.python_version(),
        'no_population_certificate':True}
    if out.exists() and any(out.iterdir()):
        if (out/'completion.json').exists():
            done=json.loads((out/'completion.json').read_text())
            old=json.loads((out/'protocol.json').read_text())
            for k in protocol:
                if k not in ('registered_unix','python') and plain(protocol[k])!=old[k]:
                    raise RuntimeError('Completed runtime protocol differs: '+k)
            for name,h in done['files'].items():
                if digest(out/name)!=h:raise RuntimeError('Completed runtime output changed')
            return done
        raise RuntimeError('Partial runtime output preserved; use explicitly new output')
    out.mkdir(parents=True,exist_ok=True);write_json(out/'protocol.json',protocol)
    model=joblib.load(model_path);rows=[];replay_checks=[];decision_times=[];selector_times=[]
    total_physical=0;total_replays=0;begin=time.time()
    with gzip.open(out/'runtime_traces.jsonl.gz','wt',encoding='utf-8') as trace_file:
        ordinal=0
        for domain in RUNTIME_CONFIG['domains']:
            counterpart=pd.read_csv(folder/('test_'+domain+'.csv'),dtype={'parent':'int64'})
            counterpart=counterpart.set_index(['parent','policy'],verify_integrity=True)
            for parent in selected[domain]:
                e=generate_episode(parent,domain,with_labels=False)
                start=float(e.query_starts[0])+CONFIG['selector_reservation_s']
                order=RUNTIME_CONFIG['arms'];shift=ordinal%len(order)
                order=order[shift:]+order[:shift]
                for position,name in enumerate(order):
                    base=counterpart.loc[(parent,name)]
                    if str(base.obstacle_path_sha256)!=environment_fingerprint(e):
                        raise AssertionError('Runtime parent differs from frozen counterpart environment')
                    if name.startswith('learned_'):
                        method=name.removeprefix('learned_')
                        choice,info=timed_choice(model,e.pre_features,method,
                            budget_s=CONFIG['selector_reservation_s'],enforce_budget=True)
                        chosen='defer' if choice==len(model.arms) else model.arms[choice]
                    else:
                        method=None;chosen=name
                        info={'measured_selector_seconds':0.,'selector_budget_seconds':CONFIG['selector_reservation_s'],
                              'selector_overrun':False,'selector_watchdog_triggered':False,
                              'selected_configuration':chosen}
                    selector_times.append(info['measured_selector_seconds'])
                    config=None;replay=None;audit=None
                    if chosen=='defer':
                        result=deferred_result(e)
                    else:
                        config=make_config(domain,chosen,record=True,enforce=True)
                        mode=ARM_SPECS[chosen][0]
                        result=evaluate_episode(e,query_index=0,config=config,mode=mode,start_override=start)
                        total_physical+=1
                        replay=_replay_physical(e,result,config,mode,start)
                        total_replays+=1
                        audit=audit_episode(e,result,config)
                        decision_times.extend(result['compute_times_s'])
                    if method is not None:
                        # Replay the selector decision using its recorded timing,
                        # without letting this diagnostic's new host time branch.
                        predicted=int(model.predict(e.pre_features,method=method)[method+'_action'][0])
                        expected=len(model.arms) if info['measured_selector_seconds']>CONFIG['selector_reservation_s'] else predicted
                        if expected!=choice:raise AssertionError('Recorded selector deadline replay mismatch')
                    row=episode_row(e,result,name,run_id,'measured_watchdog')
                    row.update(info,selected_configuration=chosen,
                        conditional_outcome=str(base.outcome),conditional_completed=bool(base.completed),
                        conditional_failed=bool(base.failed),conditional_started=bool(base.started),
                        conditional_loss=float(base.loss),
                        conditional_selected_configuration=str(base.selected_configuration),
                        physical_rollout=chosen!='defer',physical_replay_passed=replay is not None,
                        selector_replay_passed=True,execution_order_within_parent=position,
                        selector_elapsed_source='measured' if method is not None else 'fixed_arm_reserved_only')
                    rows.append(row)
                    trace={'run':run_id,'parent':parent,'domain':domain,'policy':name,
                        'selected_configuration':chosen,'config':None if config is None else asdict(config),
                        'selector':info,'conditional_counterpart':base.to_dict(),'row':row,
                        'trace':result.get('trace',[]),'compute_times_s':result.get('compute_times_s',[]),
                        'replay':replay,'audit':audit}
                    if chosen!='defer':
                        robot=result['robot_trajectory']
                        trace.update(robot_knots=robot.knots,robot_positions=robot.positions,
                                     robot_velocities=robot.velocities,robot_accelerations=robot.accelerations)
                        replay_checks.append({'parent':parent,'domain':domain,'policy':name,**replay})
                    trace_file.write(json.dumps(plain(trace),ensure_ascii=False,allow_nan=False)+'\n')
                ordinal+=1
            print(json.dumps({'runtime_domain':domain,'parents':len(selected[domain]),'rows':len(rows)}),flush=True)
    frame=pd.DataFrame(rows);frame.to_csv(out/'runtime_outcomes.csv',index=False)
    summary=_summary(rows);pd.DataFrame(summary).to_csv(out/'paired_summary.csv',index=False)
    write_json(out/'replay_checks.json',{'all_physical_replays_passed':total_replays==total_physical,
        'physical_rollouts':total_physical,'physical_replays':total_replays,'checks':replay_checks})
    def quantiles(values):
        return {'n':len(values),'p50':float(np.quantile(values,.5)) if values else None,
                'p95':float(np.quantile(values,.95)) if values else None,'max':max(values,default=None)}
    write_json(out/'timing_summary.json',{'controller_decision_seconds':quantiles(decision_times),
        'selector_seconds_including_fixed_reserved_arms':quantiles(selector_times),
        'controller_watchdogs':int(frame.compute_watchdogs.sum()),
        'selector_watchdogs':int(frame.selector_watchdog_triggered.sum()),
        'inference_scope':RUNTIME_CONFIG['inference_scope'],'summary':summary})
    check_source_hashes(main_protocol['sources'])
    if digest(ROOT/'runtime_study.py')!=protocol['source_sha256']:
        raise RuntimeError('Runtime source changed after its own protocol freeze')
    done={'complete':True,'unique_parents':sum(map(len,selected.values())),'policy_rows':len(rows),
        'physical_rollouts':total_physical,'all_physical_replays_passed':total_replays==total_physical,
        'no_population_certificate':True,'elapsed_s':time.time()-begin,
        'files':{p.name:digest(p) for p in sorted(out.iterdir()) if p.is_file()}}
    write_json(out/'completion.json',done)
    return done


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--main-out',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--per-domain',type=int,default=RUNTIME_CONFIG['default_parents_per_domain'])
    args=parser.parse_args()
    print(json.dumps(run(args.main_out,args.out,args.per_domain)),flush=True)


if __name__=='__main__':main()
